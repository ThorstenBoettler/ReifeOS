# SPDX-License-Identifier: GPL-3.0-only
"""Databases and backups of two moments of the same Pi, for the tests of putting back one."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from reifeos.backup import FORMAT, make_snapshot, write_archive
from reifeos.db import auth, history, settings, timelapses, users
from reifeos.db.database import connect
from reifeos.db.history import Measurement
from reifeos.db.migrate import migrate, schema_version
from reifeos.db.timelapses import Picture
from reifeos.db.users import Role

MADE_AT = 1_798_200_000
CREDENTIALS = json.dumps(
    {"format": 1, "channels": {}, "backup": {"user": "reifeos", "password": "von-damals"}}
)
CONFIG = '[hardware]\nbackend = "simulator"\nscales = 1\n'


def open_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    migrate(conn)
    return conn


def fill(conn: sqlite3.Connection, name: str, ts: int = MADE_AT - 60) -> None:
    """A user called ``name`` who is logged in, a setting and a measurement."""
    user = users.add(conn, name, Role.ADMIN, "$argon2id$test", ts)
    auth.add_session(conn, name[0].lower() * 64, user.id, "Firefox", ts)
    settings.save(conn, {"whose": name}, ts)
    history.add_measurement(conn, Measurement(ts=ts, temperature=12.0))


def add_timelapse(
    conn: sqlite3.Connection, name: str, pictures: int, run_id: int | None = None
) -> int:
    number = timelapses.start(conn, name, run_id, MADE_AT)
    for index in range(pictures):
        timelapses.add_picture(conn, number, Picture(index + 1, MADE_AT + index, 1000))
    return number


def make_database(path: Path, name: str) -> Path:
    conn = open_database(path)
    fill(conn, name)
    conn.close()
    return path


def make_backup(
    target: Path,
    database: Path,
    *,
    config: str | None = CONFIG,
    credentials: str | None = CREDENTIALS,
    **changes: Any,
) -> Path:
    """A backup file of ``database`` as :class:`reifeos.backup.Backup` packs it."""
    work = target.parent / "packing"
    work.mkdir(parents=True, exist_ok=True)
    snapshot = work / "snapshot.sqlite3"
    schema = make_snapshot(database, snapshot)
    members = [("reifeos.sqlite3", snapshot)]
    for name, text in (("reifeos.toml", config), ("credentials.json", credentials)):
        if text is not None:
            (work / name).write_text(text, encoding="utf-8")
            members.append((name, work / name))
    manifest = {
        "format": FORMAT,
        "reifeos": "0.11.0",
        "schema": schema,
        "host": "schrank",
        "created_at": MADE_AT,
        "files": [name for name, _ in members],
        **changes,
    }
    write_archive(target, members, manifest)
    return target


def whose(database: Path) -> object:
    """Whose database it is, and that it is in order."""
    conn = connect(database)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert schema_version(conn) > 0
        return settings.get(conn, "whose")
    finally:
        conn.close()
