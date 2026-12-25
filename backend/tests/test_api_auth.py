# SPDX-License-Identifier: GPL-3.0-only
"""Step 3.1: every endpoint needs a login, and the login itself."""

import socket
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import partial

import httpx
import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts

from reifeos import passwords
from reifeos.api import ApiContext, LoginThrottle, create_app
from reifeos.api.app import OPENAPI_URL
from reifeos.api.auth import COOKIE, MAX_SESSIONS, NOT_LOGGED_IN, PUBLIC_PATHS, TOUCH_INTERVAL_S
from reifeos.config import ApiSettings
from reifeos.core.events import EventLog
from reifeos.db import Database, auth, history, users
from reifeos.db.users import Role, User

START = 1_800_000_000.0
PASSWORD = "Schinken123"
DAY = 86400
LOGGED_OUT = {"password_set": True, "name_needed": False, "logged_in": False, "user": None}


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> float:
        return self.now


@dataclass
class Api:
    app: FastAPI
    context: ApiContext
    clock: Clock
    client: httpx.AsyncClient

    def browser(self, address: str = "127.0.0.1") -> httpx.AsyncClient:
        """Another browser, from ``address``, with cookies of its own."""
        transport = httpx.ASGITransport(app=self.app, client=(address, 50000))
        return httpx.AsyncClient(transport=transport, base_url="http://reifeos.test")

    async def setup(self) -> None:
        response = await self.client.post("/api/auth/setup", json={"password": PASSWORD})
        assert response.status_code == 204, response.text

    async def password_hash(self) -> str | None:
        """Of the first user, the admin."""
        return await self.context.db.read(partial(users.password_hash, user_id=1))

    async def events(self, kind: str) -> list[history.Event]:
        events = await self.context.db.read(history.events)
        return [event for event in events if event.kind == kind]


@pytest.fixture
async def api(db: Database) -> AsyncIterator[Api]:
    clock = Clock()
    context = ApiContext(
        db=db,
        settings=ApiSettings(),
        events=EventLog(db),
        version="1.2.3",
        hardware="simulator",
        started_at=int(START) - 60,
        clock=clock,
    )
    app = create_app(context)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://reifeos.test") as client:
        yield Api(app, context, clock, client)


def endpoints(app: FastAPI) -> set[tuple[str, str]]:
    """Every endpoint of the app, also those in included routers."""
    found = set()
    for route in iter_route_contexts(app.routes):
        if isinstance(route.original_route, APIRoute):
            assert route.path is not None
            found |= {(method, route.path) for method in route.methods or ()}
    return found


async def assert_not_logged_in(client: httpx.AsyncClient, method: str, path: str) -> httpx.Response:
    response = await client.request(method, path)
    assert response.status_code == 401, (method, path, response.text)
    assert response.json()["detail"] == NOT_LOGGED_IN
    return response


async def test_without_login_every_endpoint_answers_not_logged_in(api: Api) -> None:
    """The "Fertig, wenn" of step 3.1, for every endpoint there is and will be."""
    protected = endpoints(api.app) - PUBLIC_PATHS
    assert endpoints(api.app) >= PUBLIC_PATHS
    assert ("GET", "/api/system") in protected
    assert ("PUT", "/api/auth/password") in protected

    # before the password is set, without a cookie, with a made-up one
    for method, path in sorted(protected):
        await assert_not_logged_in(api.client, method, path)
        response = await api.client.request(
            method, path, headers={"cookie": f"{COOKIE}=ausgedacht"}
        )
        assert response.status_code == 401
        assert response.json()["detail"] == NOT_LOGGED_IN
        assert f'{COOKIE}=""' in response.headers["set-cookie"]  # the browser drops it

    # after the setup, in another browser
    await api.setup()
    async with api.browser() as other:
        for method, path in sorted(protected):
            await assert_not_logged_in(other, method, path)

    # with a session that has run out
    api.clock.now += 30 * DAY + 1
    for method, path in sorted(protected):
        await assert_not_logged_in(api.client, method, path)


async def test_other_routes_are_only_the_documentation(api: Api) -> None:
    others = {
        route.path
        for route in iter_route_contexts(api.app.routes)
        if not isinstance(route.original_route, APIRoute)
    }
    # the WebSocket checks the login itself: tests/test_api_live.py; the files of the web
    # interface are public like any login page, and never answer under /api: test_api_web.py
    assert others == {"/api/openapi.json", "/api/docs", "/api/live", "/{path:path}"}


async def test_the_openapi_page_lists_every_endpoint(api: Api) -> None:
    response = await api.client.get("/api/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    listed = {(method.upper(), path) for path, item in schema["paths"].items() for method in item}
    assert listed == endpoints(api.app)
    assert schema["info"]["version"] == "1.2.3"
    assert schema["components"]["securitySchemes"]["APIKeyCookie"] == {
        "type": "apiKey",
        "in": "cookie",
        "name": COOKIE,
        "description": "Sitzung: Das Cookie setzt `POST /api/auth/login` (oder `/setup`).",
    }
    protected = endpoints(api.app) - PUBLIC_PATHS
    for method, path in protected:
        assert schema["paths"][path][method.lower()]["security"] == [{"APIKeyCookie": []}]

    page = await api.client.get("/api/docs")
    assert page.status_code == 200
    assert f'url: "{OPENAPI_URL}"' in page.text


async def test_the_description_of_the_api_leads_back_into_the_app(api: Api) -> None:
    page = (await api.client.get("/api/docs")).text
    back = page.index('href="/settings/system"')
    # before anything from the internet, which may be missing (hotspot in the cellar)
    assert back < page.index("https://")


async def test_setup_sets_the_first_password_and_logs_in(api: Api) -> None:
    assert (await api.client.get("/api/auth")).json() == {
        "password_set": False,
        "name_needed": False,
        "logged_in": False,
        "user": None,
    }
    response = await api.client.post("/api/auth/login", json={"password": PASSWORD})
    assert response.status_code == 409
    assert "noch kein Passwort" in response.json()["detail"]

    short = await api.client.post("/api/auth/setup", json={"password": "kurz"})
    assert short.status_code == 422
    assert short.json()["detail"] == "Das Passwort braucht mindestens 8 Zeichen."

    response = await api.client.post(
        "/api/auth/setup", json={"password": PASSWORD}, headers={"user-agent": "Testbrowser"}
    )
    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    for attribute in ("HttpOnly", "Max-Age=2592000", "Path=/", "SameSite=strict"):
        assert attribute in cookie
    assert "Secure" not in cookie  # plain http in the home network
    assert (await api.client.get("/api/auth")).json() == {
        "password_set": True,
        "name_needed": False,
        "logged_in": True,
        "user": {"id": 1, "name": "admin", "role": "admin"},
    }
    system = await api.client.get("/api/system")
    assert system.json() == {
        "version": "1.2.3",
        "hardware": "simulator",
        "demo": False,
        "started_at": START - 60,
        "hostname": socket.gethostname(),
    }

    stored = await api.password_hash()
    assert stored is not None
    assert passwords.verify(stored, PASSWORD)
    token = api.client.cookies[COOKIE]
    session = await api.context.db.read(
        partial(auth.get_session, token_hash=passwords.token_hash(token))
    )
    assert session == auth.Session(
        passwords.token_hash(token),
        int(START),
        int(START),
        "Testbrowser",
        User(1, "admin", Role.ADMIN, int(START), int(START)),
    )
    (event,) = await api.events("password_set")
    assert event.message == "Passwort beim ersten Start gesetzt (von 127.0.0.1)"

    async with api.browser() as other:
        again = await other.post("/api/auth/setup", json={"password": "Anderes123"})
        assert again.status_code == 409
        assert (await other.get("/api/auth")).json() == LOGGED_OUT
    assert await api.password_hash() == stored


async def test_login_and_logout(api: Api) -> None:
    await api.setup()
    async with api.browser("192.168.1.20") as phone:
        wrong = await phone.post("/api/auth/login", json={"password": "schinken123"})
        assert wrong.status_code == 401
        assert wrong.json()["detail"] == "Das Passwort ist falsch."
        assert "set-cookie" not in wrong.headers

        assert (await phone.post("/api/auth/login", json={"password": PASSWORD})).status_code == 204
        token = phone.cookies[COOKIE]
        assert (await phone.get("/api/system")).status_code == 200
        assert await api.context.db.read(auth.count_sessions) == 2

        response = await phone.post("/api/auth/logout")
        assert response.status_code == 204
        assert f'{COOKIE}=""' in response.headers["set-cookie"]
        await assert_not_logged_in(phone, "GET", "/api/system")
        # the token is worthless now, also if the browser kept it
        response = await phone.get("/api/system", headers={"cookie": f"{COOKIE}={token}"})
        assert response.status_code == 401
    assert await api.context.db.read(auth.count_sessions) == 1
    assert (await api.client.get("/api/system")).status_code == 200  # the other stays


async def test_wrong_passwords_block_the_address_for_a_while(api: Api) -> None:
    await api.setup()
    async with api.browser("192.168.1.66") as guesser, api.browser("192.168.1.20") as owner:
        for _ in range(5):
            response = await guesser.post("/api/auth/login", json={"password": "falsch123"})
            assert response.status_code == 401
        (event,) = await api.events("login_blocked")
        assert event.severity == "warning"
        assert event.message == (
            "5 falsche Passwörter in Folge von 192.168.1.66, Anmeldung für 60 s gesperrt"
        )

        # now even the right password has to wait, but only from that address
        blocked = await guesser.post("/api/auth/login", json={"password": PASSWORD})
        assert blocked.status_code == 429
        assert blocked.json()["detail"] == "Zu viele falsche Passwörter, wieder möglich in 60 s."
        assert blocked.headers["retry-after"] == "60"
        assert (await owner.post("/api/auth/login", json={"password": PASSWORD})).status_code == 204

        api.clock.now += 59.5
        blocked = await guesser.post("/api/auth/login", json={"password": PASSWORD})
        assert blocked.headers["retry-after"] == "1"
        api.clock.now += 0.5
        assert (
            await guesser.post("/api/auth/login", json={"password": "falsch123"})
        ).status_code == 401
        assert (
            await guesser.post("/api/auth/login", json={"password": PASSWORD})
        ).status_code == 429
        assert (await api.events("login_blocked"))[0].message.endswith("für 120 s gesperrt")

        api.clock.now += 120
        assert (
            await guesser.post("/api/auth/login", json={"password": PASSWORD})
        ).status_code == 204
        assert api.context.throttle.failures("192.168.1.66") == 0


def test_the_throttle_doubles_forgets_and_stays_small() -> None:
    throttle = LoginThrottle(
        free_failures=3, block_s=10, max_block_s=35, forget_s=100, max_clients=2
    )
    assert [throttle.failed("a", 1, 0) for _ in range(3)] == [0, 0, 10]
    assert throttle.blocked_for("a", 4) == 6
    assert throttle.failed("a", 1, 10) == 20
    assert throttle.failed("a", 1, 30) == 35  # not 40
    assert throttle.blocked_for("a", 65) == 0
    # failures long ago are forgotten
    assert throttle.failed("a", 1, 200) == 0
    assert throttle.failures("a") == 1
    # only the most recent addresses are kept
    throttle.failed("b", 1, 201)
    throttle.failed("c", 1, 202)
    assert throttle.failures("a") == 0
    assert throttle.failures("b") == throttle.failures("c") == 1
    throttle.succeeded("b", 1)
    assert throttle.failures("b") == 0


def test_a_correct_password_only_clears_the_wrong_ones_of_the_same_user() -> None:
    throttle = LoginThrottle(free_failures=3, block_s=10)
    for now in range(2):
        assert throttle.failed("a", 1, now) == 0
    assert throttle.failed("a", "unknown", 2) == 10
    throttle.succeeded("a", 2)
    assert throttle.failures("a") == 3
    throttle.succeeded("a", 1)
    assert throttle.failures("a") == 1
    throttle.succeeded("a", "unknown")
    assert throttle.failures("a") == 0


async def test_an_own_login_does_not_help_guessing_the_password_of_another(api: Api) -> None:
    await api.setup()
    added = {"name": "Bernd", "role": "viewer", "password": "Salami4567"}
    assert (await api.client.post("/api/users", json=added)).status_code == 201
    guess = {"name": "admin", "password": "falsch123"}
    own = {"name": "Bernd", "password": "Salami4567"}
    async with api.browser("192.168.1.66") as bernd:
        answers = []
        for _ in range(6):
            answers.append((await bernd.post("/api/auth/login", json=guess)).status_code)
            answers.append((await bernd.post("/api/auth/login", json=own)).status_code)
        assert answers == [401, 204] * 4 + [401, 429] + [429, 429]


async def test_a_session_lasts_while_it_is_used(api: Api) -> None:
    await api.setup()
    token_hash = passwords.token_hash(api.client.cookies[COOKIE])

    async def last_used() -> int:
        session = await api.context.db.read(partial(auth.get_session, token_hash=token_hash))
        assert session is not None
        return session.last_used_at

    # used again within the hour: nothing is written
    api.clock.now += TOUCH_INTERVAL_S - 1
    response = await api.client.get("/api/system")
    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    assert await last_used() == int(START)

    # later: the use is noted and the cookie lasts 30 days from now
    api.clock.now += 1
    response = await api.client.get("/api/system")
    assert "Max-Age=2592000" in response.headers["set-cookie"]
    assert await last_used() == int(api.clock.now)

    # 30 days without a request end it
    api.clock.now += 30 * DAY
    assert (await api.client.get("/api/system")).status_code == 200
    api.clock.now += 30 * DAY + 1
    await assert_not_logged_in(api.client, "GET", "/api/system")
    assert (await api.client.get("/api/auth")).json() == LOGGED_OUT


async def test_session_days_come_from_the_settings(db: Database) -> None:
    clock = Clock()
    context = ApiContext(
        db=db,
        settings=ApiSettings(session_days=1),
        events=EventLog(db),
        version="1",
        hardware="simulator",
        started_at=0,
        clock=clock,
    )
    transport = httpx.ASGITransport(app=create_app(context))
    async with httpx.AsyncClient(transport=transport, base_url="http://reifeos.test") as client:
        response = await client.post("/api/auth/setup", json={"password": PASSWORD})
        assert "Max-Age=86400" in response.headers["set-cookie"]
        clock.now += DAY + 1
        await assert_not_logged_in(client, "GET", "/api/system")


async def test_the_cookie_is_secure_over_https(api: Api) -> None:
    await api.setup()
    async with api.browser() as other:
        response = await other.post(
            "https://reifeos.test/api/auth/login", json={"password": PASSWORD}
        )
        assert response.status_code == 204
        assert "Secure" in response.headers["set-cookie"]


async def test_change_password(api: Api) -> None:
    await api.setup()
    async with api.browser("192.168.1.20") as phone:
        assert (await phone.post("/api/auth/login", json={"password": PASSWORD})).status_code == 204

        new = {"current_password": PASSWORD, "new_password": "Salami4567"}
        wrong = await api.client.put(
            "/api/auth/password", json={**new, "current_password": "falsch123"}
        )
        assert wrong.status_code == 403
        assert wrong.json()["detail"] == "Das bisherige Passwort ist falsch."
        weak = await api.client.put("/api/auth/password", json={**new, "new_password": "kurz"})
        assert weak.status_code == 422
        assert weak.json()["detail"] == "Das Passwort braucht mindestens 8 Zeichen."

        assert (await api.client.put("/api/auth/password", json=new)).status_code == 204
        # this browser stays logged in, the phone is logged out
        assert (await api.client.get("/api/system")).status_code == 200
        await assert_not_logged_in(phone, "GET", "/api/system")
        old = await phone.post("/api/auth/login", json={"password": PASSWORD})
        assert old.status_code == 401
        assert (
            await phone.post("/api/auth/login", json={"password": "Salami4567"})
        ).status_code == 204
    event = (await api.events("password_set"))[0]
    assert event.message == (
        "„admin“ hat das eigene Passwort geändert (von 127.0.0.1), 1 andere Sitzung(en) beendet"
    )


async def test_guessing_through_the_password_change_is_throttled_too(api: Api) -> None:
    await api.setup()
    body = {"current_password": "falsch123", "new_password": "Salami4567"}
    for _ in range(5):
        assert (await api.client.put("/api/auth/password", json=body)).status_code == 403
    right = {**body, "current_password": PASSWORD}
    assert (await api.client.put("/api/auth/password", json=right)).status_code == 429


async def test_a_weak_old_hash_is_replaced_at_the_login(api: Api) -> None:
    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSWORD)
    await api.context.db.write(partial(users.add_first, hashed=weak))
    assert (
        await api.client.post("/api/auth/login", json={"password": PASSWORD})
    ).status_code == 204
    stored = await api.password_hash()
    assert stored is not None
    assert stored != weak
    assert not passwords.needs_rehash(stored)
    assert passwords.verify(stored, PASSWORD)


async def test_logins_keep_a_bounded_number_of_sessions(api: Api) -> None:
    await api.setup()
    for _ in range(MAX_SESSIONS + 5):
        async with api.browser() as other:
            assert (
                await other.post("/api/auth/login", json={"password": PASSWORD})
            ).status_code == 204
        api.clock.now += 1
    assert await api.context.db.read(auth.count_sessions) == MAX_SESSIONS


async def test_the_database_never_holds_the_token(api: Api) -> None:
    await api.setup()
    token = api.client.cookies[COOKIE]
    rows = await api.context.db.read(lambda conn: conn.execute("SELECT * FROM sessions").fetchall())
    assert token not in repr([tuple(row) for row in rows])
    assert rows[0]["token_hash"] == passwords.token_hash(token)
