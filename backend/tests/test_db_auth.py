# SPDX-License-Identifier: GPL-3.0-only
from collections.abc import AsyncIterator
from functools import partial

import pytest

from reifeos import passwords
from reifeos.db import Database, auth, users
from reifeos.db.users import Role, User

HASH = "$argon2id$v=19$m=19456,t=2,p=1$a"
ANNA = User(1, "Anna", Role.ADMIN, 10, None)
BERND = User(2, "Bernd", Role.VIEWER, 20, None)


@pytest.fixture
async def two(db: Database) -> AsyncIterator[Database]:
    """The database with two users."""
    for user in (ANNA, BERND):
        await db.write(
            partial(users.add, name=user.name, role=user.role, hashed=HASH, ts=user.created_at)
        )
    yield db


async def test_sessions(two: Database) -> None:
    a, b, c, d = (passwords.token_hash(t) for t in ("a", "b", "c", "d"))
    await two.write(partial(auth.add_session, token_hash=a, user_id=1, client="Firefox", ts=100))
    await two.write(partial(auth.add_session, token_hash=b, user_id=2, ts=200))
    session = await two.read(partial(auth.get_session, token_hash=a))
    assert session == auth.Session(a, 100, 100, "Firefox", ANNA)
    await two.write(partial(auth.touch_session, token_hash=a, ts=300))
    session = await two.read(partial(auth.get_session, token_hash=a))
    assert session is not None
    assert session.last_used_at == 300
    assert await two.read(partial(auth.get_session, token_hash=c)) is None

    assert await two.write(partial(auth.delete_session, token_hash=b))
    assert not await two.write(partial(auth.delete_session, token_hash=b))
    await two.write(partial(auth.add_session, token_hash=b, user_id=1, ts=400))
    await two.write(partial(auth.add_session, token_hash=c, user_id=1, ts=400))
    await two.write(partial(auth.add_session, token_hash=d, user_id=2, ts=400))
    assert await two.write(partial(auth.delete_sessions, user_id=1, keep=c)) == 2
    assert await two.read(auth.count_sessions) == 2  # c, and the other user's
    assert await two.write(partial(auth.delete_sessions, user_id=1)) == 1
    assert await two.read(partial(auth.get_session, token_hash=d)) == auth.Session(
        d, 400, 400, "", BERND
    )


async def test_prune_removes_idle_and_the_oldest_sessions_of_the_user(two: Database) -> None:
    for number, ts in enumerate((100, 500, 600, 700, 800)):
        token_hash = passwords.token_hash(str(number))
        await two.write(partial(auth.add_session, token_hash=token_hash, user_id=1, ts=ts))
    for number, ts in enumerate((150, 510)):
        token_hash = passwords.token_hash(f"b{number}")
        await two.write(partial(auth.add_session, token_hash=token_hash, user_id=2, ts=ts))
    # 100 and 150 are idle for longer than 300 s; of the user's rest only the newest two stay
    removed = await two.write(
        partial(auth.prune_sessions, user_id=1, idle_s=300, keep_newest=2, ts=800)
    )
    assert removed == 4
    for token in ("3", "4", "b1"):
        token_hash = passwords.token_hash(token)
        assert await two.read(partial(auth.get_session, token_hash=token_hash)) is not None
