# SPDX-License-Identifier: GPL-3.0-only
"""Live data over the WebSocket /api/live (step 3.3), served by uvicorn on a real port."""

import asyncio
import contextlib
import socket
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.routing import APIWebSocketRoute, iter_route_contexts
from starlette.datastructures import Headers

from apitest import CLIMATE, PASSWORD, CabinetApi, open_api
from reifeos import passwords
from reifeos.api import ApiServer, live
from reifeos.api.auth import COOKIE, NOT_LOGGED_IN, TOUCH_INTERVAL_S
from reifeos.config import ApiSettings, Settings
from reifeos.control import settings as control_settings
from reifeos.db import Database, auth, history
from reifeos.hardware import InputReading, Relay
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware
from reifeos.hardware.simulator_control import CONTROL_FILENAME, SimulatorControl, write_control
from reifeos.service import run
from wsclient import Closed, LiveClient, RejectedError, connect


@dataclass
class Live:
    api: CabinetApi
    server: ApiServer
    port: int
    cookie: str
    """The ``cookie`` header of the logged-in browser."""
    sim: SimulatedCabinet

    def connect(self, **kwargs: Any) -> contextlib.AbstractAsyncContextManager[LiveClient]:
        return connect(self.port, self.cookie, **kwargs)


@contextlib.asynccontextmanager
async def serving(server: ApiServer) -> AsyncIterator[asyncio.Task[None]]:
    task = asyncio.create_task(server.run())
    try:
        await asyncio.wait_for(server.listening.wait(), timeout=5)
        yield task
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@pytest.fixture
async def live_api(db: Database) -> AsyncIterator[Live]:
    sim = SimulatedCabinet(meat_probe_count=2, scale_count=1)
    hardware = build_simulated_hardware(sim, display=False, camera=False)
    async with open_api(db, hardware=hardware) as api:
        server = ApiServer(api.app, ApiSettings(host="127.0.0.1", port=0))
        async with serving(server):
            assert server.port is not None
            token = api.client.cookies[COOKIE]
            yield Live(api, server, server.port, f"{COOKIE}={token}", sim)


async def nothing_within(client: LiveClient, seconds: float) -> None:
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(seconds):
            received = await client.receive()
            pytest.fail(f"unexpected {received}")


def without_time(status: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in status.items() if key != "time"}


# --- the whole service ----------------------------------------------------------------------


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def switch_closed(status: dict[str, Any]) -> bool:
    closed: bool = status["inputs"]["switch_closed"]
    return closed


async def test_the_service_shows_reifeos_simulate_without_reloading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The "Fertig, wenn" of step 3.3 with the whole service: ``reifeos simulate switch
    closed`` appears in the browser long before the next measurement round (10 s)."""
    port = free_port()
    monkeypatch.setenv("REIFEOS_API__HOST", "127.0.0.1")
    monkeypatch.setenv("REIFEOS_API__PORT", str(port))
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        await db.write(lambda conn: control_settings.save_climate(conn, CLIMATE))
    stop = asyncio.Event()
    service = asyncio.create_task(run(Settings(data_dir=tmp_path), stop))
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as browser:
            async with asyncio.timeout(10):
                while True:
                    try:
                        setup = await browser.post("/api/auth/setup", json={"password": PASSWORD})
                        break
                    except httpx.ConnectError:
                        await asyncio.sleep(0.05)
            assert setup.status_code == 204, setup.text
            async with connect(port, f"{COOKIE}={browser.cookies[COOKIE]}") as client:
                status = await client.message("status")
                assert not switch_closed(status)
                assert status["setpoints"]["temperature"] == CLIMATE.setpoint_temperature
                started = time.monotonic()
                write_control(tmp_path / CONTROL_FILENAME, SimulatorControl(switch_closed=True))
                while not switch_closed(status):
                    status = await client.message("status")
                assert time.monotonic() - started < 3
    finally:
        stop.set()
        await asyncio.wait_for(service, timeout=10)


# --- what comes -----------------------------------------------------------------------------


async def test_the_status_comes_at_once_as_get_status_shows_it(live_api: Live) -> None:
    await live_api.api.cabinet.core.measure_once()
    async with live_api.connect() as client:
        status = await client.message("status")
    expected = (await live_api.api.client.get("/api/status")).json()
    assert without_time(status) == without_time(expected)
    assert status["climate"] is not None


async def test_a_new_measurement_round_sends_the_new_values(live_api: Live) -> None:
    core = live_api.api.cabinet.core
    await core.measure_once()
    async with live_api.connect() as client:
        first = await client.message("status")
        live_api.sim.state.temperature = 3.5
        await core.measure_once()
        status = await client.message("status")
    assert first["climate"]["temperature"] != 3.5
    assert status["climate"]["temperature"] == pytest.approx(3.5, abs=0.05)


async def test_an_unchanged_status_is_not_sent_again(live_api: Live) -> None:
    async with live_api.connect() as client:
        await client.message("status")
        live_api.api.cabinet.core.feed.status_changed()
        await nothing_within(client, 0.4)


async def test_relays_the_control_switches_appear(live_api: Live) -> None:
    core = live_api.api.cabinet.core
    await core.measure_once()
    async with live_api.connect() as client:
        before = await client.message("status")
        await core.control_once()  # the first decision: at least the circulation fan
        after = await client.message("status")
    assert not any(before["relays"].values())
    assert after["relays"][Relay.CIRCULATION_FAN] is True
    assert after["relays"] == {str(relay): on for relay, on in core.status.relays.items()}


async def test_a_change_in_the_simulator_appears_without_reloading(live_api: Live) -> None:
    """The "Fertig, wenn" of step 3.3: the door switch of the simulator."""
    core = live_api.api.cabinet.core
    await core.read_inputs()
    async with live_api.connect() as client:
        before = await client.message("status")
        live_api.sim.inputs = InputReading(switch_closed=True)
        await core.read_inputs()
        after = await client.message("status")
    assert before["inputs"]["switch_closed"] is False
    assert after["inputs"]["switch_closed"] is True


async def test_a_settings_change_sends_the_event_and_then_the_new_status(live_api: Live) -> None:
    async with live_api.connect() as client:
        await client.message("status")
        response = await live_api.api.client.patch(
            "/api/settings", json={"climate": {"setpoint_temperature": 14}}
        )
        assert response.status_code == 200, response.text
        event = await client.message("event")
        status = await client.message("status")
    stored = (await live_api.api.events("settings_changed"))[-1]
    assert event == {
        "id": stored.id,
        "ts": stored.ts,
        "kind": "settings_changed",
        "severity": "info",
        "message": "Im Browser geändert: 14,0 °C (vorher 12,0 °C)",
        "message_en": "Changed in the browser: 14.0 °C (was 12.0 °C)",
        "data": stored.data,
        "acknowledged_at": None,
    }
    assert status["setpoints"]["temperature"] == 14.0


async def test_events_come_in_order_with_their_numbers(live_api: Live) -> None:
    events = live_api.api.context.events
    async with live_api.connect() as client:
        await client.message("status")
        for number in range(3):
            await events.emit("test", "warning", f"Nummer {number}", {"number": number})
        received = [await client.message("event") for _ in range(3)]
    stored = await live_api.api.events("test")
    assert [event["id"] for event in received] == [event.id for event in stored]
    assert [event["message"] for event in received] == ["Nummer 0", "Nummer 1", "Nummer 2"]
    assert received[0]["severity"] == "warning"
    assert received[0]["data"] == {"number": 0}


async def test_stored_measurements_come_for_the_charts(live_api: Live) -> None:
    core = live_api.api.cabinet.core
    await core.measure_once()
    async with live_api.connect() as client:
        await client.message("status")
        await core.store_once()
        measurement = await client.message("measurement")
    stored = await live_api.api.db.read(lambda c: history.measurements(c, 0, 2**40))
    assert measurement == asdict(stored[-1])


async def test_a_starting_program_appears(live_api: Live) -> None:
    api = live_api.api
    response = await api.client.post(
        "/api/programs", json={"name": "Salami", "phases": [{"duration_hours": 24}]}
    )
    program_id = response.json()["id"]
    async with live_api.connect() as client:
        assert (await client.message("status"))["program"] is None
        response = await api.client.post("/api/program-run", json={"program_id": program_id})
        assert response.status_code == 201, response.text
        assert api.cabinet.program is not None
        await api.cabinet.program.step()
        started = await client.message("event")
        status = await client.message("status")
    assert started["kind"] == "program_started"
    assert status["program"]["program_name"] == "Salami"
    assert status["program"]["phase"] == 1


async def test_what_the_browser_sends_is_ignored(live_api: Live) -> None:
    async with live_api.connect() as client:
        await client.message("status")
        client.send_text("hallo")
        await live_api.api.context.events.emit("test", "info", "noch da")
        assert (await client.message("event"))["message"] == "noch da"


async def test_several_browsers_get_the_same(live_api: Live) -> None:
    async with live_api.connect() as first, live_api.connect() as second:
        await first.message("status")
        await second.message("status")
        assert live_api.api.cabinet.core.feed.watchers == 2
        await live_api.api.context.events.emit("test", "info", "für alle")
        assert (await first.message("event"))["message"] == "für alle"
        assert (await second.message("event"))["message"] == "für alle"
    await wait_until(lambda: live_api.api.cabinet.core.feed.watchers == 0)


async def wait_until(condition: Callable[[], bool], within_s: float = 5.0) -> None:
    async with asyncio.timeout(within_s):
        while not condition():  # noqa: ASYNC110 - polling state of the code under test
            await asyncio.sleep(0.01)


# --- login ----------------------------------------------------------------------------------


async def test_every_websocket_is_tested_here(live_api: Live) -> None:
    paths = {
        route.path
        for route in iter_route_contexts(live_api.api.app.routes)
        if isinstance(route.original_route, APIWebSocketRoute)
    }
    assert paths == {live.PATH}


@pytest.mark.parametrize("cookie", [None, f"{COOKIE}=ausgedacht"])
async def test_without_login_it_closes_at_once(live_api: Live, cookie: str | None) -> None:
    async with connect(live_api.port, cookie) as client:
        closed = await client.close_reason()
    assert closed == Closed(live.NOT_LOGGED_IN_CODE, NOT_LOGGED_IN)
    assert live_api.api.cabinet.core.feed.watchers == 0


@pytest.mark.parametrize("origin", ["http://example.com", "null", "http://127.0.0.1:1"])
async def test_pages_of_other_sites_cannot_connect(live_api: Live, origin: str) -> None:
    with pytest.raises(RejectedError) as rejected:
        async with live_api.connect(origin=origin):
            pass
    assert rejected.value.status == 403


async def test_a_program_without_origin_needs_the_cookie_only(live_api: Live) -> None:
    async with live_api.connect(origin=None) as client:
        await client.message("status")


async def test_logging_out_ends_the_connection_at_once(live_api: Live) -> None:
    async with live_api.connect() as client:
        await client.message("status")
        assert (await live_api.api.client.post("/api/auth/logout")).status_code == 204
        async with asyncio.timeout(live.SESSION_CHECK_S / 10):
            closed = await client.close_reason()
    assert closed == Closed(live.NOT_LOGGED_IN_CODE, NOT_LOGGED_IN)


async def test_a_session_ended_elsewhere_ends_the_connection(
    live_api: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``reifeos password`` on the Pi is another process, it cannot tell the service."""
    monkeypatch.setattr(live, "SESSION_CHECK_S", 0.05)
    async with live_api.connect() as client:
        await client.message("status")
        await live_api.api.db.write(lambda c: auth.delete_sessions(c, user_id=1))
        closed = await client.close_reason()
    assert closed == Closed(live.NOT_LOGGED_IN_CODE, NOT_LOGGED_IN)


async def test_a_viewer_watches_and_learns_a_new_role_at_once(live_api: Live) -> None:
    api = live_api.api
    async with (
        api.login_as("viewer") as viewer,
        connect(live_api.port, f"{COOKIE}={viewer.cookies[COOKIE]}") as client,
    ):
        await client.message("status")
        async with asyncio.timeout(live.SESSION_CHECK_S / 10):
            changed = await api.client.patch("/api/users/2", json={"role": "user"})
            assert changed.status_code == 200, changed.text
            account = await client.message("account")
            assert account == {"id": 2, "name": "viewer", "role": "user"}
            # and is out as soon as the user is gone
            assert (await api.client.delete("/api/users/2")).status_code == 204
            closed = await client.close_reason()
    assert closed == Closed(live.NOT_LOGGED_IN_CODE, NOT_LOGGED_IN)


async def test_a_role_changed_before_the_page_connected_arrives_too(live_api: Live) -> None:
    """The page asks who is logged in first and connects once it is shown (or again after a
    break); what changed in between came with neither."""
    api = live_api.api
    async with api.login_as("viewer") as viewer:
        assert (await viewer.get("/api/auth")).json()["user"]["role"] == "viewer"
        changed = await api.client.patch("/api/users/2", json={"role": "user"})
        assert changed.status_code == 200, changed.text
        async with connect(live_api.port, f"{COOKIE}={viewer.cookies[COOKIE]}") as client:
            account = await client.message("account")
    assert account == {"id": 2, "name": "viewer", "role": "user"}


async def test_a_role_changed_while_something_else_is_sent_is_not_missed(
    live_api: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both wake the connection only once."""
    monkeypatch.setattr(live, "SETTLE_S", 0.2)
    api = live_api.api
    async with (
        api.login_as("viewer") as viewer,
        connect(live_api.port, f"{COOKIE}={viewer.cookies[COOKIE]}") as client,
    ):
        await client.message("status")
        await api.context.events.emit("defrost_started", "info", "Abtauen bis 8 °C")
        await asyncio.sleep(0.1)
        await api.client.patch("/api/users/2", json={"role": "user"})
        async with asyncio.timeout(live.SESSION_CHECK_S / 10):
            account = await client.message("account")
    assert account["role"] == "user"


async def test_a_long_connection_keeps_the_session_in_use(
    live_api: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "SESSION_CHECK_S", 0.05)
    api = live_api.api
    token_hash = passwords.token_hash(api.client.cookies[COOKIE])

    async def last_used() -> int:
        session = await api.db.read(lambda c: auth.get_session(c, token_hash))
        assert session is not None
        return session.last_used_at

    async with live_api.connect() as client:
        await client.message("status")
        api.wall.now += TOUCH_INTERVAL_S + 1
        async with asyncio.timeout(5):
            while await last_used() != int(api.wall.now):  # noqa: ASYNC110 - polling the db
                await asyncio.sleep(0.02)
        await api.context.events.emit("test", "info", "noch angemeldet")
        assert (await client.message("event"))["message"] == "noch angemeldet"


# --- limits ---------------------------------------------------------------------------------


async def test_too_many_browsers_are_told_to_try_later(
    live_api: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "MAX_CONNECTIONS", 2)
    async with live_api.connect() as first, live_api.connect() as second:
        await first.message("status")
        await second.message("status")
        async with live_api.connect() as third:
            closed = await third.close_reason()
    assert closed.code == live.TRY_AGAIN_CODE
    assert closed.reason == "Zu viele Live-Verbindungen, höchstens 2."


async def test_a_browser_that_falls_behind_is_closed(
    live_api: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "SETTLE_S", 0.3)
    feed = live_api.api.cabinet.core.feed
    feed.max_pending = 5
    async with live_api.connect() as client:
        await client.message("status")
        await live_api.api.context.events.emit("test", "info", "eins")
        await asyncio.sleep(0.05)  # the sender waits SETTLE_S before it takes them
        for number in range(6):
            await live_api.api.context.events.emit("test", "info", f"mehr {number}")
        closed = await client.close_reason()
    assert closed == Closed(live.TRY_AGAIN_CODE, live.TOO_SLOW)
    await wait_until(lambda: feed.watchers == 0)


BIG = "x" * 100_000
"""An event of which 100 (10 MB) are more than any socket takes."""


@contextlib.asynccontextmanager
async def takes_nothing(live_api: Live) -> AsyncIterator[None]:
    """A browser that connects and then takes nothing more."""
    live_api.api.cabinet.core.feed.max_pending = 10_000
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    sock.setblocking(False)
    await asyncio.get_running_loop().sock_connect(sock, ("127.0.0.1", live_api.port))
    reader, writer = await asyncio.open_connection(sock=sock)
    client = LiveClient(reader, writer)
    try:
        await client.handshake(f"127.0.0.1:{live_api.port}", live.PATH, {"cookie": live_api.cookie})
        await client.message("status")
        yield
    finally:
        await client.close()


async def test_a_browser_that_takes_nothing_holds_up_nobody(
    live_api: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The events go on while the service still waits for it. How long one takes says
    nothing about that: storing it waits for the disk (SQLite's checkpoint every 4 MB)."""
    monkeypatch.setattr(live, "SEND_TIMEOUT_S", 600)
    feed = live_api.api.cabinet.core.feed
    async with takes_nothing(live_api):
        async with asyncio.timeout(60):
            for _ in range(100):
                await live_api.api.context.events.emit("test", "info", BIG)
                await asyncio.sleep(0.01)
        assert feed.watchers == 1
    await wait_until(lambda: feed.watchers == 0)


async def test_a_browser_that_takes_nothing_is_closed(
    live_api: Live, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(live, "SEND_TIMEOUT_S", 0.2)
    feed = live_api.api.cabinet.core.feed
    async with takes_nothing(live_api):
        assert feed.watchers == 1
        for _ in range(100):
            await live_api.api.context.events.emit("test", "info", BIG)
            if feed.watchers == 0:
                break
            await asyncio.sleep(0.01)
        await wait_until(lambda: feed.watchers == 0)
    assert "Live connection took no message" in caplog.text


async def test_the_service_stopping_closes_the_connections(db: Database) -> None:
    async with open_api(db) as api:
        server = ApiServer(api.app, ApiSettings(host="127.0.0.1", port=0))
        task = asyncio.create_task(server.run())
        await asyncio.wait_for(server.listening.wait(), timeout=5)
        assert server.port is not None
        async with connect(server.port, f"{COOKIE}={api.client.cookies[COOKIE]}") as client:
            await client.message("status")
            started = time.monotonic()
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            assert time.monotonic() - started < 2
            closed = await client.close_reason()
        assert closed.code == 1012  # service restart: the page connects again
        assert api.cabinet.core.feed.watchers == 0


async def test_the_page_to_try_it(live_api: Live) -> None:
    response = await live_api.api.client.get("/api/live/view")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "/api/live" in response.text
    assert "4401" in response.text


@pytest.mark.parametrize(
    ("headers", "same"),
    [
        ({"host": "reifeos-test.local:8080", "origin": "http://reifeos-test.local:8080"}, True),
        # Nginx Proxy Manager on port 8443 passes the host without its port
        (
            {
                "host": "reifeos.example.org",
                "origin": "https://reifeos.example.org:8443",
                "x-forwarded-proto": "https",
            },
            True,
        ),
        ({"host": "reifeos.example.org", "origin": "https://reifeos.example.org:8443"}, False),
        (
            {
                "host": "reifeos.example.org",
                "origin": "https://evil.example.org",
                "x-forwarded-proto": "https",
            },
            False,
        ),
        ({"host": "reifeos.example.org", "origin": "ftp://reifeos.example.org"}, False),
    ],
)
def test_same_origin_behind_a_proxy(headers: dict[str, str], same: bool) -> None:
    assert live.same_origin(Headers(headers)) is same
