# SPDX-License-Identifier: GPL-3.0-only
"""The users of the web interface and their roles (0.6.0).

A role includes everything of the ones below it: a viewer only watches, a user also
operates the cabinet, an admin also manages the system, the hardware and the users. What
that means for each endpoint is in :mod:`reifeos.api.permissions`.

There is always at least one admin: :func:`change` and :func:`delete` refuse to take the
role from the last one (:class:`LastAdminError`), so nobody can lock everyone out.
"""

import sqlite3
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from reifeos.db._common import now

FIRST_NAME = "admin"
"""The user of the first start, and of the one password there was before 0.6.0."""
MAX_NAME = 32
MAX_USERS = 50


class Role(StrEnum):
    VIEWER = "viewer"
    USER = "user"
    ADMIN = "admin"

    @property
    def label(self) -> str:
        """As the interface calls it: Viewer, User, Admin."""
        return self.value.capitalize()

    def includes(self, needed: "Role") -> bool:
        """Whether this role may do what ``needed`` may do."""
        order = list(Role)
        return order.index(self) >= order.index(needed)


@dataclass(frozen=True, slots=True)
class User:
    id: int
    name: str
    role: Role
    created_at: int
    last_login_at: int | None


class LastAdminError(Exception):
    """The change would leave ReifeOS without an admin."""


class NameTakenError(Exception):
    """Another user has this name already."""


_COLUMNS = "id, name, role, created_at, last_login_at"


def name_problem(name: str) -> str | None:
    """What is wrong with a user name, in German, or ``None`` if it is fine."""
    if not name.strip():
        return "Der Benutzername darf nicht leer sein."
    if name != name.strip():
        return "Der Benutzername darf nicht mit einem Leerzeichen beginnen oder enden."
    if len(name) > MAX_NAME:
        return f"Der Benutzername darf höchstens {MAX_NAME} Zeichen haben."
    if not name.isprintable():
        return "Der Benutzername darf nur druckbare Zeichen enthalten."
    return None


def name_key(name: str) -> str:
    """One form for names that are the same to people: "Anna", "anna " and "ANNA"."""
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name).strip().casefold())


def _user(row: sqlite3.Row) -> User:
    return User(row["id"], row["name"], Role(row["role"]), row["created_at"], row["last_login_at"])


def count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT count(*) FROM users").fetchone()[0])


def all_users(conn: sqlite3.Connection) -> list[User]:
    """Everyone, by name."""
    rows = conn.execute(f"SELECT {_COLUMNS} FROM users ORDER BY name_key").fetchall()
    return [_user(row) for row in rows]


def get(conn: sqlite3.Connection, user_id: int) -> User | None:
    row = conn.execute(f"SELECT {_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
    return None if row is None else _user(row)


def find(conn: sqlite3.Connection, name: str) -> User | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM users WHERE name_key = ?", (name_key(name),)
    ).fetchone()
    return None if row is None else _user(row)


def password_hash(conn: sqlite3.Connection, user_id: int) -> str | None:
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    return None if row is None else str(row["password_hash"])


def add(
    conn: sqlite3.Connection, name: str, role: Role, hashed: str, ts: int | None = None
) -> User:
    timestamp = now() if ts is None else ts
    if find(conn, name) is not None:
        raise NameTakenError(name)
    cursor = conn.execute(
        "INSERT INTO users (name, name_key, role, password_hash, created_at, changed_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (name, name_key(name), role.value, hashed, timestamp, timestamp),
    )
    assert cursor.lastrowid is not None
    return User(cursor.lastrowid, name, role, timestamp, None)


def add_first(conn: sqlite3.Connection, hashed: str, ts: int | None = None) -> User | None:
    """The first user, an admin; ``None`` if there is a user already."""
    if count(conn) > 0:
        return None
    return add(conn, FIRST_NAME, Role.ADMIN, hashed, ts=ts)


def change(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    name: str | None = None,
    role: Role | None = None,
) -> User | None:
    """Rename a user or give them another role; ``None`` if there is no such user."""
    user = get(conn, user_id)
    if user is None:
        return None
    if name is not None and name != user.name:
        other = find(conn, name)
        if other is not None and other.id != user_id:
            raise NameTakenError(name)
        conn.execute(
            "UPDATE users SET name = ?, name_key = ? WHERE id = ?",
            (name, name_key(name), user_id),
        )
    if role is not None and role is not user.role:
        _keep_an_admin(conn, user)
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (role.value, user_id))
    return get(conn, user_id)


def delete(conn: sqlite3.Connection, user_id: int) -> User | None:
    """Remove a user and end their sessions; returns who it was."""
    user = get(conn, user_id)
    if user is not None:
        _keep_an_admin(conn, user)
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    return user


def _keep_an_admin(conn: sqlite3.Connection, user: User) -> None:
    """Before ``user`` stops being an admin."""
    if user.role is not Role.ADMIN:
        return
    others = conn.execute(
        "SELECT count(*) FROM users WHERE role = ? AND id <> ?", (Role.ADMIN.value, user.id)
    ).fetchone()[0]
    if others == 0:
        raise LastAdminError(user.name)


def set_password(
    conn: sqlite3.Connection, user_id: int, hashed: str, ts: int | None = None
) -> bool:
    """Store a new password hash; ``False`` if there is no such user."""
    cursor = conn.execute(
        "UPDATE users SET password_hash = ?, changed_at = ? WHERE id = ?",
        (hashed, now() if ts is None else ts, user_id),
    )
    return cursor.rowcount > 0


def rehash(conn: sqlite3.Connection, user_id: int, old: str, new: str) -> bool:
    """Replace the hash of the same password with one of stronger parameters.

    Only if ``old`` is still stored, so a password changed in the meantime stays.
    """
    cursor = conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
        (new, user_id, old),
    )
    return cursor.rowcount > 0


def logged_in(conn: sqlite3.Connection, user_id: int, ts: int | None = None) -> None:
    """Note the time of a login."""
    conn.execute(
        "UPDATE users SET last_login_at = ? WHERE id = ?", (now() if ts is None else ts, user_id)
    )
