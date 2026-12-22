# SPDX-License-Identifier: GPL-3.0-only
"""The API served by uvicorn on a real port, as in the service."""

import asyncio
import contextlib
import socket
from collections.abc import AsyncIterator

import httpx
import pytest

from reifeos.api import ApiContext, ApiServer, create_app
from reifeos.api.server import listen_socket
from reifeos.config import ApiSettings
from reifeos.core.events import EventLog
from reifeos.db import Database, history


def context(db: Database, settings: ApiSettings) -> ApiContext:
    return ApiContext(
        db=db,
        settings=settings,
        events=EventLog(db),
        version="1.2.3",
        hardware="simulator",
        started_at=0,
    )


async def wait_for_port(server: ApiServer) -> int:
    await asyncio.wait_for(server.listening.wait(), timeout=5)
    assert server.port is not None
    return server.port


@contextlib.asynccontextmanager
async def running(server: ApiServer) -> AsyncIterator[asyncio.Task[None]]:
    task = asyncio.create_task(server.run())
    try:
        yield task
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def test_serves_on_a_port_and_closes_it_when_cancelled(db: Database) -> None:
    settings = ApiSettings(host="127.0.0.1", port=0)
    server = ApiServer(create_app(context(db, settings)), settings)
    async with running(server) as task:
        port = await wait_for_port(server)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            response = await client.get("/api/auth")
            assert response.json() == {"password_set": False, "logged_in": False}
            assert "server" not in response.headers
            assert (await client.get("/api/system")).status_code == 401
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        assert server.port is None
        with pytest.raises(OSError), socket.create_connection(("127.0.0.1", port), timeout=1):
            pass


async def test_a_busy_port_is_reported_once_and_tried_again(db: Database) -> None:
    blocker = listen_socket("127.0.0.1", 0)
    port = blocker.getsockname()[1]
    settings = ApiSettings(host="127.0.0.1", port=port)
    server = ApiServer(create_app(context(db, settings)), settings, EventLog(db), retry_s=0.05)
    async with running(server):
        await asyncio.sleep(0.3)  # several tries
        assert server.port is None
        events = await db.read(history.events)
        (event,) = [e for e in events if e.kind == "api_unavailable"]
        assert event.severity == "warning"
        assert event.message.startswith(f"Die API kann 127.0.0.1:{port} nicht öffnen (")
        assert event.message.endswith("neuer Versuch alle 0 s")

        blocker.close()
        assert await wait_for_port(server) == port
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            assert (await client.get("/api/auth")).status_code == 200


async def test_without_an_event_log_the_busy_port_is_logged(
    db: Database, caplog: pytest.LogCaptureFixture
) -> None:
    with listen_socket("127.0.0.1", 0) as blocker:
        settings = ApiSettings(host="127.0.0.1", port=blocker.getsockname()[1])
        server = ApiServer(create_app(context(db, settings)), settings, retry_s=0.05)
        async with running(server):
            await asyncio.sleep(0.2)
    assert "nicht öffnen" in caplog.text


@pytest.mark.skipif(not socket.has_ipv6, reason="no IPv6")
def test_listen_socket_for_ipv6() -> None:
    try:
        sock = listen_socket("::1", 0)
    except OSError:
        pytest.skip("IPv6 loopback not available")
    with sock:
        assert sock.family == socket.AF_INET6


def test_listen_socket_reports_a_bad_address() -> None:
    with pytest.raises(OSError):
        listen_socket("192.0.2.1", 0)  # TEST-NET-1, not an address of this machine


async def test_behind_a_reverse_proxy(db: Database, caplog: pytest.LogCaptureFixture) -> None:
    settings = ApiSettings(host="127.0.0.1", port=0, trusted_proxies=("192.0.2.7", "10.1.0.0/16"))
    server = ApiServer(create_app(context(db, settings)), settings)
    allowed = server.uvicorn_config().forwarded_allow_ips
    assert allowed == ["127.0.0.1", "::1", "192.0.2.7", "10.1.0.0/16"]
    # requests from 127.0.0.1 stand in for the proxy (trusted like the configured ones)
    proxy = {"x-forwarded-for": "203.0.113.9", "x-forwarded-proto": "https"}
    async with running(server):
        port = await wait_for_port(server)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=proxy) as client:
            setup = await client.post("/api/auth/setup", json={"password": "Schinken123"})
            assert setup.status_code == 204, setup.text
            assert "secure" in setup.headers["set-cookie"].lower()  # HTTPS at the proxy
            wrong = await client.post("/api/auth/login", json={"password": "Falsch12345"})
            assert wrong.status_code == 401
    assert "Wrong password from 203.0.113.9" in caplog.text  # the browser, not the proxy


def test_trusted_proxies_are_addresses_or_networks() -> None:
    assert ApiSettings(trusted_proxies=("fd00::1", "192.168.1.0/24")).trusted_proxies
    with pytest.raises(ValueError, match="keine IP-Adresse"):
        ApiSettings(trusted_proxies=("npm.local",))
