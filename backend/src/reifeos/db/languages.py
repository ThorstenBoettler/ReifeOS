# SPDX-License-Identifier: GPL-3.0-only
"""The uploaded languages (0.21.0); what is in one: :mod:`reifeos.languages`."""

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from reifeos.db._common import from_json, now, to_json


@dataclass(frozen=True, slots=True)
class StoredLanguage:
    code: str
    name: str
    texts: dict[str, str]
    """Translations by the id of the text."""
    changed_at: int


def _language(row: sqlite3.Row) -> StoredLanguage:
    texts = from_json(row["texts"])
    assert isinstance(texts, dict)
    return StoredLanguage(
        row["code"],
        row["name"],
        {key: value for key, value in texts.items() if isinstance(value, str)},
        row["changed_at"],
    )


def get_all(conn: sqlite3.Connection) -> list[StoredLanguage]:
    return [_language(row) for row in conn.execute("SELECT * FROM languages ORDER BY code")]


def get(conn: sqlite3.Connection, code: str) -> StoredLanguage | None:
    row = conn.execute("SELECT * FROM languages WHERE code = ?", (code,)).fetchone()
    return None if row is None else _language(row)


def save(
    conn: sqlite3.Connection,
    code: str,
    name: str,
    texts: Mapping[str, str],
    ts: int | None = None,
) -> None:
    """Add a language, or replace the one with this code."""
    conn.execute(
        "INSERT INTO languages (code, name, texts, changed_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (code) DO UPDATE SET name = excluded.name, texts = excluded.texts, "
        "changed_at = excluded.changed_at",
        (code, name, to_json(dict(texts)), now() if ts is None else ts),
    )


def delete(conn: sqlite3.Connection, code: str) -> bool:
    """Remove a language; returns whether it existed."""
    return conn.execute("DELETE FROM languages WHERE code = ?", (code,)).rowcount > 0
