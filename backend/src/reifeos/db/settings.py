# SPDX-License-Identifier: GPL-3.0-only
"""Key/value settings with JSON values.

Which keys exist and what they mean is defined by the code that uses them (from phase 2
on); this module only stores them. :func:`save` writes any number of keys and is meant
to run inside one :meth:`~reifeos.db.Database.write` call, so either all of them are
saved or none.
"""

import sqlite3
from collections.abc import Mapping

from reifeos.db._common import JsonValue, from_json, now, to_json


def save(conn: sqlite3.Connection, values: Mapping[str, JsonValue], ts: int | None = None) -> None:
    """Insert or update the given keys."""
    timestamp = now() if ts is None else ts
    conn.executemany(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT (key) DO UPDATE "
        "SET value = excluded.value, updated_at = excluded.updated_at",
        [(key, to_json(value), timestamp) for key, value in values.items()],
    )


def get(conn: sqlite3.Connection, key: str, default: JsonValue = None) -> JsonValue:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return default if row is None else from_json(row["value"])


def get_all(conn: sqlite3.Connection) -> dict[str, JsonValue]:
    rows = conn.execute("SELECT key, value FROM settings ORDER BY key")
    return {row["key"]: from_json(row["value"]) for row in rows}


def delete(conn: sqlite3.Connection, key: str) -> bool:
    """Remove a key; returns whether it existed."""
    return conn.execute("DELETE FROM settings WHERE key = ?", (key,)).rowcount > 0
