# SPDX-License-Identifier: GPL-3.0-only
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from reifeos.db.database import connect
from reifeos.db.migrate import Migration, MigrationError, load_migrations, migrate, schema_version

TABLES = {
    "settings",
    "programs",
    "program_phases",
    "calibrations",
    "measurements",
    "relay_changes",
    "events",
    "program_runs",
    "users",
    "sessions",
    "timelapses",
    "timelapse_pictures",
    "languages",
}


def tables(conn: sqlite3.Connection) -> dict[str, bool]:
    """Table name -> STRICT flag, without SQLite's internal tables."""
    rows = conn.execute("PRAGMA table_list").fetchall()
    return {
        row["name"]: bool(row["strict"])
        for row in rows
        if row["schema"] == "main" and not row["name"].startswith("sqlite_")
    }


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "m.sqlite3")
    yield connection
    connection.close()


def test_migrations_are_numbered_without_gaps() -> None:
    migrations = load_migrations()
    assert [m.version for m in migrations] == list(range(1, len(migrations) + 1))
    assert migrations[0].name == "initial"


def test_empty_database_is_created_by_migration(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) == 0
    applied = migrate(conn)
    assert applied == [m.version for m in load_migrations()]
    assert schema_version(conn) == len(load_migrations())
    assert tables(conn) == dict.fromkeys(TABLES, True)  # every table is STRICT


def test_migrate_twice_does_nothing(conn: sqlite3.Connection) -> None:
    migrate(conn)
    assert migrate(conn) == []


def test_newer_schema_is_refused(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA user_version = 999")
    with pytest.raises(MigrationError, match="Schema-Version 999"):
        migrate(conn)


def test_failing_migration_leaves_database_unchanged(conn: sqlite3.Connection) -> None:
    migrations = [
        Migration(1, "first", "CREATE TABLE a (x INTEGER) STRICT;"),
        Migration(
            2, "broken", "CREATE TABLE b (x INTEGER) STRICT; INSERT INTO missing VALUES (1);"
        ),
    ]
    with pytest.raises(MigrationError, match="0002_broken"):
        migrate(conn, migrations)
    assert schema_version(conn) == 1
    assert set(tables(conn)) == {"a"}
    assert not conn.in_transaction
