# SPDX-License-Identifier: GPL-3.0-only
"""The users in the database, and the way there from the one password before 0.6.0."""

import sqlite3
from functools import partial
from pathlib import Path

import pytest

from reifeos import passwords
from reifeos.db import Database, auth, users
from reifeos.db.database import connect
from reifeos.db.migrate import load_migrations, migrate
from reifeos.db.users import LastAdminError, NameTakenError, Role, User

HASH_A = "$argon2id$v=19$m=19456,t=2,p=1$a"
HASH_B = "$argon2id$v=19$m=19456,t=2,p=1$b"


def test_roles_include_the_ones_below() -> None:
    assert [role.label for role in Role] == ["Viewer", "User", "Admin"]
    for role, allowed in {
        Role.VIEWER: {Role.VIEWER},
        Role.USER: {Role.VIEWER, Role.USER},
        Role.ADMIN: set(Role),
    }.items():
        assert {needed for needed in Role if role.includes(needed)} == allowed


# --- the update from 0.5.0 ------------------------------------------------------------------


def before_users(path: Path) -> sqlite3.Connection:
    """A database as 0.5.0 left it (schema 7)."""
    conn = connect(path)
    migrate(conn, load_migrations()[:7])
    return conn


def test_the_password_becomes_the_admin_who_stays_logged_in(tmp_path: Path) -> None:
    hashed = passwords.hash_password("Schinken123")
    tokens = [passwords.token_hash(token) for token in ("pc", "handy")]
    conn = before_users(tmp_path / "alt.sqlite3")
    try:
        conn.execute("INSERT INTO credentials VALUES (1, ?, 100)", (hashed,))
        for ts, token in enumerate(tokens, start=200):
            conn.execute("INSERT INTO sessions VALUES (?, ?, ?, 'Firefox')", (token, ts, ts + 50))
        migrate(conn)
        admin = User(1, "admin", Role.ADMIN, 100, 201)
        assert users.all_users(conn) == [admin]
        stored = users.password_hash(conn, 1)
        assert stored is not None
        assert passwords.verify(stored, "Schinken123")
        assert auth.get_session(conn, tokens[0]) == auth.Session(
            tokens[0], 200, 250, "Firefox", admin
        )
        assert auth.count_sessions(conn) == 2
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_without_a_password_there_is_no_user_yet(tmp_path: Path) -> None:
    conn = before_users(tmp_path / "neu.sqlite3")
    try:
        migrate(conn)
        assert users.count(conn) == 0
        assert auth.count_sessions(conn) == 0
    finally:
        conn.close()


# --- the users ------------------------------------------------------------------------------


async def test_the_first_user_is_an_admin_and_added_only_once(db: Database) -> None:
    first = await db.write(partial(users.add_first, hashed=HASH_A, ts=10))
    assert first == User(1, "admin", Role.ADMIN, 10, None)
    assert await db.write(partial(users.add_first, hashed=HASH_B, ts=20)) is None
    assert await db.read(partial(users.password_hash, user_id=1)) == HASH_A


async def test_names_are_the_same_to_people(db: Database) -> None:
    jürgen = await db.write(partial(users.add, name="Jürgen", role=Role.USER, hashed=HASH_A))
    for name in ("Jürgen", "jürgen", "JÜRGEN", " Jürgen ", "Ju\u0308rgen"):
        found = await db.read(partial(users.find, name=name))
        assert found == jürgen
        with pytest.raises(NameTakenError):
            await db.write(partial(users.add, name=name, role=Role.USER, hashed=HASH_A))
    assert await db.read(partial(users.find, name="Jurgen")) is None


@pytest.mark.parametrize(
    ("name", "problem"),
    [
        ("Anna", None),
        ("Anna-Lena Müller", None),
        ("x" * 32, None),
        ("x" * 33, "höchstens 32"),
        ("", "nicht leer"),
        ("   ", "nicht leer"),
        (" Anna", "Leerzeichen"),
        ("An\nna", "druckbare"),
        ("An\u200bna", "druckbare"),
    ],
)
def test_name_rules(name: str, problem: str | None) -> None:
    found = users.name_problem(name)
    if problem is None:
        assert found is None
    else:
        assert found is not None
        assert problem in found


async def test_change_a_user(db: Database) -> None:
    await db.write(partial(users.add_first, hashed=HASH_A))
    anna = await db.write(partial(users.add, name="anna", role=Role.VIEWER, hashed=HASH_A))
    changed = await db.write(partial(users.change, user_id=anna.id, name="Anna", role=Role.USER))
    assert changed is not None
    assert (changed.name, changed.role) == ("Anna", Role.USER)
    with pytest.raises(NameTakenError):
        await db.write(partial(users.change, user_id=anna.id, name="ADMIN"))
    assert await db.write(partial(users.change, user_id=99, name="Niemand")) is None


async def test_there_is_always_an_admin(db: Database) -> None:
    await db.write(partial(users.add_first, hashed=HASH_A))
    anna = await db.write(partial(users.add, name="Anna", role=Role.USER, hashed=HASH_A))
    with pytest.raises(LastAdminError):
        await db.write(partial(users.change, user_id=1, name="Chef", role=Role.USER))
    with pytest.raises(LastAdminError):
        await db.write(partial(users.delete, user_id=1))
    first = await db.read(partial(users.get, user_id=1))
    assert first is not None
    assert (first.name, first.role) == ("admin", Role.ADMIN)  # the new name is undone too

    await db.write(partial(users.change, user_id=anna.id, role=Role.ADMIN))
    assert await db.write(partial(users.delete, user_id=1)) == first
    assert [user.name for user in await db.read(users.all_users)] == ["Anna"]


async def test_a_deleted_user_has_no_sessions(db: Database) -> None:
    await db.write(partial(users.add_first, hashed=HASH_A))
    anna = await db.write(partial(users.add, name="Anna", role=Role.USER, hashed=HASH_A))
    for token, user_id in (("a", 1), ("b", anna.id)):
        token_hash = passwords.token_hash(token)
        await db.write(partial(auth.add_session, token_hash=token_hash, user_id=user_id))
    await db.write(partial(users.delete, user_id=anna.id))
    assert await db.read(partial(auth.get_session, token_hash=passwords.token_hash("b"))) is None
    assert await db.read(auth.count_sessions) == 1


async def test_passwords(db: Database) -> None:
    await db.write(partial(users.add_first, hashed=HASH_A))
    read = partial(users.password_hash, user_id=1)
    assert await db.write(partial(users.set_password, user_id=1, hashed=HASH_B))
    assert not await db.write(partial(users.set_password, user_id=2, hashed=HASH_B))
    assert await db.read(read) == HASH_B
    # only while the old one is still stored
    rehash = partial(users.rehash, user_id=1, new="$argon2id$c")
    assert not await db.write(partial(rehash, old=HASH_A))
    assert await db.write(partial(rehash, old=HASH_B))
    assert await db.read(read) == "$argon2id$c"
    with pytest.raises(sqlite3.IntegrityError):
        await db.write(partial(users.set_password, user_id=1, hashed="geheim123"))
