# SPDX-License-Identifier: GPL-3.0-only
"""The demo mode (0.22.0): its own data, and nothing of it in those of the real cabinet."""

import asyncio
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pytest

from reifeos import demo
from reifeos.config import CoreSettings, HardwareSettings, Settings, SimulatorSettings
from reifeos.control import settings as control
from reifeos.db import Database, history, program_runs, programs, settings, timelapses, users
from reifeos.db.database import connect
from reifeos.db.migrate import load_migrations, migrate, schema_version
from reifeos.db.programs import Phase
from reifeos.service import run
from test_service import _api_on_the_loopback as _api_on_the_loopback

HASH = "$argon2id$v=19$m=19456,t=2,p=1$c2FsdHNhbHQ$aGFzaA"


def configured(data_dir: Path, *, demo_on: bool, **simulator: object) -> Settings:
    return Settings(
        data_dir=data_dir,
        hardware=HardwareSettings.model_validate({"demo": demo_on, "scales": 1}),
        simulator=SimulatorSettings.model_validate(simulator),
        core=CoreSettings(measure_interval_s=0.02, store_interval_s=0.05),
    )


def fill(conn: sqlite3.Connection) -> None:
    """Something in every table there is."""
    settings.save(conn, {"climate": {"mode": 1}, "weight_goals": {"1": {}}, "running": True})
    program = programs.create(conn, "Salami", [Phase(duration_hours=24, temperature=12.0)])
    stored = programs.get(conn, program)
    assert stored is not None
    program_runs.start(conn, stored)
    history.add_measurement(conn, history.Measurement(ts=1000, temperature=12.0))
    history.add_relay_change(conn, "cooling", True, "", ts=1000)
    history.add_event(conn, "service_started", "info", "ReifeOS 0.21.0 gestartet.")
    conn.execute(
        "INSERT INTO users (id, name, name_key, role, password_hash, created_at, changed_at) "
        "VALUES (1, 'admin', 'admin', 'admin', ?, 1, 1)",
        (HASH,),
    )
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, last_used_at) VALUES (?, 1, 1, 1)",
        ("a" * 64,),
    )
    conn.execute("INSERT INTO languages VALUES ('fr', 'Français', '{}', 1)")
    conn.execute("INSERT INTO calibrations VALUES ('scale_1', '{}', 1)")
    lapse = timelapses.start(conn, "Salami", None)
    conn.execute("INSERT INTO timelapse_pictures VALUES (?, 1, 1, 100)", (lapse,))


def rows(path: Path) -> dict[str, int]:
    with closing(connect(path, read_only=True)) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite%'"
        ).fetchall()
        return {
            name: conn.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for (name,) in tables
        }


def schema(path: Path) -> set[tuple[str, str, str]]:
    with closing(connect(path, read_only=True)) as conn:
        found = conn.execute("SELECT type, name, sql FROM sqlite_schema").fetchall()
    return {tuple(row) for row in found if not row["name"].startswith("sqlite_")}


def test_a_demo_begins_with_everything_but_the_history(tmp_path: Path) -> None:
    real, on = configured(tmp_path, demo_on=False), configured(tmp_path, demo_on=True)
    assert on.database_path == tmp_path / "demo" / "reifeos.sqlite3"
    with closing(connect(real.database_path)) as conn:
        migrate(conn)
        fill(conn)
        version = schema_version(conn)
    before = rows(real.database_path)
    assert all(before.values()), before  # otherwise a new table is missing in fill()

    assert demo.prepare(on)
    copy = rows(on.database_path)
    assert {name for name, count in copy.items() if not count} == demo.HISTORY
    assert schema(on.database_path) == schema(real.database_path)
    with closing(connect(on.database_path)) as conn:
        assert schema_version(conn) == version
        assert set(settings.get_all(conn)) == {"climate", "running"}
        settings.save(conn, {"climate": {"mode": 2}})
    assert rows(real.database_path) == before

    # after a restart it goes on where it was
    assert not demo.prepare(on)
    assert not demo.clear(on)
    with closing(connect(on.database_path)) as conn:
        assert settings.get(conn, "climate") == {"mode": 2}


def test_a_demo_of_a_new_cabinet_has_something_to_control(tmp_path: Path) -> None:
    """Without any settings the demo would only show that they are missing."""
    with closing(connect(tmp_path / "reifeos.sqlite3")) as conn:
        migrate(conn)
        demo.set_up(conn)
        setup = control.load(conn)
        assert setup.climate == control.ClimateSettings()
        assert not setup.problem
        # those there are stay
        settings.save(conn, {"climate": {"mode": 1, "setpoint_temperature": 12.5}})
        demo.set_up(conn)
        assert settings.get(conn, "climate") == {"mode": 1, "setpoint_temperature": 12.5}


def test_the_data_of_a_demo_go_with_it(tmp_path: Path) -> None:
    real, on = configured(tmp_path, demo_on=False), configured(tmp_path, demo_on=True)
    assert not demo.prepare(real)
    assert not demo.clear(real)
    with closing(connect(real.database_path)) as conn:
        migrate(conn)
    demo.prepare(on)
    assert demo.clear(real)
    assert not (tmp_path / "demo").exists()
    assert real.database_path.exists()
    assert not demo.clear(real)


def test_an_older_database_comes_up_to_date_in_the_demo(tmp_path: Path) -> None:
    on = configured(tmp_path, demo_on=True)
    with closing(connect(tmp_path / "reifeos.sqlite3")) as conn:
        migrate(conn, load_migrations()[:7])
    demo.prepare(on)
    with closing(connect(on.database_path)) as conn:
        assert schema_version(conn) == 7
        migrate(conn)
        assert users.count(conn) == 0


async def run_until(settings_: Settings, done: Callable[[], bool]) -> None:
    stop = asyncio.Event()
    service = asyncio.create_task(run(settings_, stop))
    async with asyncio.timeout(10):
        while not done():  # noqa: ASYNC110 - waiting for the service under test
            await asyncio.sleep(0.02)
    stop.set()
    await asyncio.wait_for(service, timeout=5)


async def test_nothing_of_the_demo_gets_into_the_real_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from reifeos.hardware import gpio

    def no_gpio(**_: object) -> None:
        raise AssertionError("the demo mode must leave the real relays alone")

    monkeypatch.setattr(gpio, "open_gpio_relays", no_gpio)
    real = configured(tmp_path, demo_on=False)
    on = configured(tmp_path, demo_on=True, gpio_relays=True)
    async with Database(real.database_path) as db:
        await db.write(lambda conn: history.add_event(conn, "test", "info", "vorher"))

    def measured() -> bool:
        return on.database_path.exists() and rows(on.database_path).get("measurements", 0) > 1

    await run_until(on, measured)
    async with Database(on.database_path) as db:
        events = await db.read(lambda conn: history.events(conn, limit=100))
        setup = await db.read(control.load)
    assert demo.BEGINS in {event.message for event in events}
    assert setup.climate == control.ClimateSettings()
    untouched = rows(real.database_path)
    assert (untouched["measurements"], untouched["relay_changes"], untouched["events"]) == (0, 0, 1)

    # and without it everything is as before, but for the event that says so
    await run_until(real, lambda: rows(real.database_path)["measurements"] > 0)
    assert not (tmp_path / "demo").exists()
    async with Database(real.database_path) as db:
        events = await db.read(lambda conn: history.events(conn, limit=100))
    assert "vorher" in {event.message for event in events}
    assert [event.message for event in events if event.kind == demo.EVENT] == [demo.ENDED]


async def test_a_demo_that_cannot_end_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real hardware does not start: the helper switches back, the data are still there."""
    on = configured(tmp_path, demo_on=True)
    async with Database(on.database_path):
        pass

    def broken(*_: object) -> None:
        raise OSError("Kein GPIO-Controller")

    monkeypatch.setattr("reifeos.service.create_hardware", broken)
    with pytest.raises(OSError, match="GPIO"):
        await run(configured(tmp_path, demo_on=False))
    assert on.database_path.exists()
