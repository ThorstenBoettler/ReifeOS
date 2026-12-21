# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from reifeos.db import Database, DatabaseClosedError, MigrationError, history, programs, settings
from reifeos.db.migrate import load_migrations
from reifeos.db.programs import Phase


async def test_open_creates_migrated_database_in_wal_mode(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "reifeos.sqlite3"
    async with Database(path) as db:
        assert db.is_open
        assert path.is_file()
        mode = await db.read(lambda c: c.execute("PRAGMA journal_mode").fetchone()[0])
        version = await db.read(lambda c: c.execute("PRAGMA user_version").fetchone()[0])
        fk = await db.write(lambda c: c.execute("PRAGMA foreign_keys").fetchone()[0])
    assert (mode, version, fk) == ("wal", len(load_migrations()), 1)
    assert not db.is_open


async def test_write_is_committed_and_visible_to_readers(db: Database) -> None:
    await db.write(lambda c: settings.save(c, {"a": 1, "b": {"c": [1, 2]}}))
    assert await db.read(settings.get_all) == {"a": 1, "b": {"c": [1, 2]}}


async def test_aborted_program_save_leaves_no_half_state(db: Database) -> None:
    """Fertig-wenn of step 1.3: a failed save must not leave half a program behind."""
    original = [Phase(48, temperature=20.0, humidity=90.0), Phase(72, temperature=14.0)]
    program_id = await db.write(lambda c: programs.create(c, "Salami", original, ts=1))

    broken = [
        Phase(24, temperature=18.0),
        Phase(24, temperature=16.0),
        Phase(24, humidity=150.0),  # violates the CHECK constraint
    ]
    with pytest.raises(sqlite3.IntegrityError):
        await db.write(lambda c: programs.update(c, program_id, "Salami neu", broken, ts=2))

    stored = await db.read(lambda c: programs.get(c, program_id))
    assert stored is not None
    assert stored.name == "Salami"
    assert stored.phases == tuple(original)
    assert stored.updated_at == 1


async def test_aborted_settings_save_leaves_no_half_state(db: Database) -> None:
    await db.write(lambda c: settings.save(c, {"temperature": 14.0, "humidity": 80.0}))
    with pytest.raises(ValueError, match="JSON compliant"):
        await db.write(lambda c: settings.save(c, {"temperature": 12.0, "humidity": float("nan")}))
    assert await db.read(settings.get_all) == {"temperature": 14.0, "humidity": 80.0}


async def test_any_exception_rolls_back_the_whole_write(db: Database) -> None:
    class BoomError(Exception):
        pass

    def half_then_fail(conn: sqlite3.Connection) -> None:
        settings.save(conn, {"first": 1})
        history.add_event(conn, "test", "info")
        raise BoomError

    with pytest.raises(BoomError):
        await db.write(half_then_fail)
    assert await db.read(settings.get_all) == {}
    assert await db.read(history.events) == []
    # the connection is usable again afterwards
    await db.write(lambda c: settings.save(c, {"after": True}))
    assert await db.read(settings.get_all) == {"after": True}


async def test_concurrent_writes_are_serialized(db: Database) -> None:
    def add(n: int) -> Callable[[sqlite3.Connection], int]:
        return lambda conn: history.add_event(conn, f"e{n}", "info")

    ids = await asyncio.gather(*(db.write(add(n)) for n in range(50)))
    assert len(set(ids)) == 50
    assert len(await db.read(lambda c: history.events(c, limit=100))) == 50


async def test_reads_see_a_snapshot_and_do_not_block_writes(db: Database) -> None:
    started, release = threading.Event(), threading.Event()

    def count(conn: sqlite3.Connection) -> int:
        result: int = conn.execute("SELECT count(*) FROM events").fetchone()[0]
        return result

    def long_read(conn: sqlite3.Connection) -> tuple[int, int]:
        before = count(conn)
        started.set()
        release.wait(5)
        return before, count(conn)

    reader = asyncio.create_task(db.read(long_read))
    assert await asyncio.to_thread(started.wait, 5)
    await asyncio.wait_for(db.write(lambda c: history.add_event(c, "x", "info")), timeout=2)
    release.set()
    assert await reader == (0, 0)
    assert await db.read(count) == 1


async def test_read_connection_is_read_only(db: Database) -> None:
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        await db.read(lambda c: settings.save(c, {"x": 1}))


async def test_closed_database_refuses_access(tmp_path: Path) -> None:
    db = Database(tmp_path / "x.sqlite3")
    with pytest.raises(DatabaseClosedError):
        await db.write(lambda c: None)
    with pytest.raises(DatabaseClosedError):
        await db.read(lambda c: None)


async def test_newer_schema_prevents_opening(tmp_path: Path) -> None:
    path = tmp_path / "future.sqlite3"
    with sqlite3.connect(path) as raw:
        raw.execute("PRAGMA user_version = 999")
    raw.close()
    db = Database(path)
    with pytest.raises(MigrationError):
        await db.open()
    assert not db.is_open
