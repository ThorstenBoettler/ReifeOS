# SPDX-License-Identifier: GPL-3.0-only
"""The login sessions of the API (step 3.1), each of one user (0.6.0).

Sessions are stored by the SHA-256 of their token (see :mod:`reifeos.passwords`), never by
the token itself. A session is read together with its user, so a new role counts from the
next request on, and it is gone with its user.
"""

import sqlite3
from dataclasses import dataclass

from reifeos.db._common import now
from reifeos.db.users import Role, User


@dataclass(frozen=True, slots=True)
class Session:
    token_hash: str
    created_at: int
    last_used_at: int
    client: str
    """The browser's user agent, to tell sessions apart."""
    user: User


def add_session(
    conn: sqlite3.Connection,
    token_hash: str,
    user_id: int,
    client: str = "",
    ts: int | None = None,
) -> None:
    timestamp = now() if ts is None else ts
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, last_used_at, client) "
        "VALUES (?, ?, ?, ?, ?)",
        (token_hash, user_id, timestamp, timestamp, client),
    )


def get_session(conn: sqlite3.Connection, token_hash: str) -> Session | None:
    row = conn.execute(
        "SELECT s.token_hash, s.created_at, s.last_used_at, s.client, u.id AS user_id, u.name, "
        "u.role, u.created_at AS user_created_at, u.last_login_at "
        "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (token_hash,),
    ).fetchone()
    if row is None:
        return None
    user = User(
        row["user_id"],
        row["name"],
        Role(row["role"]),
        row["user_created_at"],
        row["last_login_at"],
    )
    return Session(row["token_hash"], row["created_at"], row["last_used_at"], row["client"], user)


def touch_session(conn: sqlite3.Connection, token_hash: str, ts: int | None = None) -> None:
    conn.execute(
        "UPDATE sessions SET last_used_at = ? WHERE token_hash = ?",
        (now() if ts is None else ts, token_hash),
    )


def delete_session(conn: sqlite3.Connection, token_hash: str) -> bool:
    return conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,)).rowcount > 0


def delete_sessions(conn: sqlite3.Connection, user_id: int, *, keep: str | None = None) -> int:
    """End every session of a user, except the one with the hash ``keep``; returns how
    many ended."""
    cursor = conn.execute(
        "DELETE FROM sessions WHERE user_id = ? AND token_hash IS NOT ?", (user_id, keep)
    )
    return cursor.rowcount


def count_sessions(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT count(*) FROM sessions").fetchone()[0])


def prune_sessions(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    idle_s: int,
    keep_newest: int,
    ts: int | None = None,
) -> int:
    """Remove everyone's sessions unused for longer than ``idle_s``, and of this user all
    but the ``keep_newest`` most recently used ones; returns how many were removed."""
    timestamp = now() if ts is None else ts
    removed = conn.execute(
        "DELETE FROM sessions WHERE last_used_at < ?", (timestamp - idle_s,)
    ).rowcount
    removed += conn.execute(
        "DELETE FROM sessions WHERE user_id = ? AND token_hash NOT IN "
        "(SELECT token_hash FROM sessions WHERE user_id = ? "
        "ORDER BY last_used_at DESC, created_at DESC LIMIT ?)",
        (user_id, user_id, max(keep_newest, 0)),
    ).rowcount
    return removed
