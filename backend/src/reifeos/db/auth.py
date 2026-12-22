# SPDX-License-Identifier: GPL-3.0-only
"""The password hash and the login sessions of the API (step 3.1).

There is one password and no user names. Sessions are stored by the SHA-256 of their
token (see :mod:`reifeos.passwords`), never by the token itself.
"""

import sqlite3
from dataclasses import dataclass

from reifeos.db._common import now


@dataclass(frozen=True, slots=True)
class Session:
    token_hash: str
    created_at: int
    last_used_at: int
    client: str
    """The browser's user agent, to tell sessions apart."""


def password_hash(conn: sqlite3.Connection) -> str | None:
    """The stored Argon2 hash, ``None`` while no password is set."""
    row = conn.execute("SELECT password_hash FROM credentials WHERE id = 1").fetchone()
    return None if row is None else str(row["password_hash"])


def set_first_password(conn: sqlite3.Connection, hashed: str, ts: int | None = None) -> bool:
    """Store the hash only if no password is set yet; returns whether it was stored."""
    cursor = conn.execute(
        "INSERT INTO credentials (id, password_hash, changed_at) VALUES (1, ?, ?) "
        "ON CONFLICT (id) DO NOTHING",
        (hashed, now() if ts is None else ts),
    )
    return cursor.rowcount > 0


def set_password(conn: sqlite3.Connection, hashed: str, ts: int | None = None) -> None:
    """Store a new password hash, replacing any old one."""
    conn.execute(
        "INSERT INTO credentials (id, password_hash, changed_at) VALUES (1, ?, ?) "
        "ON CONFLICT (id) DO UPDATE "
        "SET password_hash = excluded.password_hash, changed_at = excluded.changed_at",
        (hashed, now() if ts is None else ts),
    )


def rehash(conn: sqlite3.Connection, old: str, new: str) -> bool:
    """Replace the hash of the same password with one of stronger parameters.

    Only if ``old`` is still stored, so a password changed in the meantime stays.
    """
    cursor = conn.execute(
        "UPDATE credentials SET password_hash = ? WHERE id = 1 AND password_hash = ?", (new, old)
    )
    return cursor.rowcount > 0


def add_session(
    conn: sqlite3.Connection, token_hash: str, client: str = "", ts: int | None = None
) -> None:
    timestamp = now() if ts is None else ts
    conn.execute(
        "INSERT INTO sessions (token_hash, created_at, last_used_at, client) VALUES (?, ?, ?, ?)",
        (token_hash, timestamp, timestamp, client),
    )


def get_session(conn: sqlite3.Connection, token_hash: str) -> Session | None:
    row = conn.execute(
        "SELECT token_hash, created_at, last_used_at, client FROM sessions WHERE token_hash = ?",
        (token_hash,),
    ).fetchone()
    if row is None:
        return None
    return Session(row["token_hash"], row["created_at"], row["last_used_at"], row["client"])


def touch_session(conn: sqlite3.Connection, token_hash: str, ts: int | None = None) -> None:
    conn.execute(
        "UPDATE sessions SET last_used_at = ? WHERE token_hash = ?",
        (now() if ts is None else ts, token_hash),
    )


def delete_session(conn: sqlite3.Connection, token_hash: str) -> bool:
    return conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,)).rowcount > 0


def delete_sessions(conn: sqlite3.Connection, *, keep: str | None = None) -> int:
    """End every session, except the one with the hash ``keep``; returns how many ended."""
    cursor = conn.execute("DELETE FROM sessions WHERE token_hash IS NOT ?", (keep,))
    return cursor.rowcount


def count_sessions(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT count(*) FROM sessions").fetchone()[0])


def prune_sessions(
    conn: sqlite3.Connection, *, idle_s: int, keep_newest: int, ts: int | None = None
) -> int:
    """Remove sessions unused for longer than ``idle_s`` and all but the ``keep_newest``
    most recently used ones; returns how many were removed."""
    timestamp = now() if ts is None else ts
    removed = conn.execute(
        "DELETE FROM sessions WHERE last_used_at < ?", (timestamp - idle_s,)
    ).rowcount
    removed += conn.execute(
        "DELETE FROM sessions WHERE token_hash NOT IN "
        "(SELECT token_hash FROM sessions ORDER BY last_used_at DESC, created_at DESC LIMIT ?)",
        (max(keep_newest, 0),),
    ).rowcount
    return removed
