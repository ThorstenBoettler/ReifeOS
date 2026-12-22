# SPDX-License-Identifier: GPL-3.0-only
import sqlite3
from functools import partial

import pytest

from reifeos import passwords
from reifeos.db import Database, auth

HASH_A = "$argon2id$v=19$m=19456,t=2,p=1$a"
HASH_B = "$argon2id$v=19$m=19456,t=2,p=1$b"


async def test_the_first_password_is_stored_only_once(db: Database) -> None:
    assert await db.read(auth.password_hash) is None
    assert await db.write(partial(auth.set_first_password, hashed=HASH_A, ts=10))
    assert not await db.write(partial(auth.set_first_password, hashed=HASH_B, ts=20))
    assert await db.read(auth.password_hash) == HASH_A


async def test_set_password_replaces_and_rehash_only_the_same(db: Database) -> None:
    await db.write(partial(auth.set_password, hashed=HASH_A))
    await db.write(partial(auth.set_password, hashed=HASH_B))
    assert await db.read(auth.password_hash) == HASH_B
    assert not await db.write(partial(auth.rehash, old=HASH_A, new="$argon2id$c"))
    assert await db.write(partial(auth.rehash, old=HASH_B, new="$argon2id$c"))
    assert await db.read(auth.password_hash) == "$argon2id$c"


async def test_only_argon2_hashes_can_be_stored(db: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        await db.write(partial(auth.set_password, hashed="geheim123"))


async def test_sessions(db: Database) -> None:
    a, b, c = (passwords.token_hash(t) for t in ("a", "b", "c"))
    await db.write(partial(auth.add_session, token_hash=a, client="Firefox", ts=100))
    await db.write(partial(auth.add_session, token_hash=b, ts=200))
    session = await db.read(partial(auth.get_session, token_hash=a))
    assert session == auth.Session(a, 100, 100, "Firefox")
    await db.write(partial(auth.touch_session, token_hash=a, ts=300))
    session = await db.read(partial(auth.get_session, token_hash=a))
    assert session is not None
    assert session.last_used_at == 300
    assert await db.read(partial(auth.get_session, token_hash=c)) is None

    assert await db.write(partial(auth.delete_session, token_hash=b))
    assert not await db.write(partial(auth.delete_session, token_hash=b))
    await db.write(partial(auth.add_session, token_hash=b, ts=400))
    await db.write(partial(auth.add_session, token_hash=c, ts=400))
    assert await db.write(partial(auth.delete_sessions, keep=c)) == 2
    assert await db.read(auth.count_sessions) == 1
    assert await db.write(auth.delete_sessions) == 1


async def test_prune_removes_idle_and_the_oldest_sessions(db: Database) -> None:
    for number, ts in enumerate((100, 500, 600, 700, 800)):
        await db.write(
            partial(auth.add_session, token_hash=passwords.token_hash(str(number)), ts=ts)
        )
    # 100 is idle for longer than 300 s, and of the rest only the newest two stay
    removed = await db.write(partial(auth.prune_sessions, idle_s=300, keep_newest=2, ts=800))
    assert removed == 3
    remaining = [passwords.token_hash("3"), passwords.token_hash("4")]
    for token_hash in remaining:
        assert await db.read(partial(auth.get_session, token_hash=token_hash)) is not None
