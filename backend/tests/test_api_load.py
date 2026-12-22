# SPDX-License-Identifier: GPL-3.0-only
"""Step 3.2, "Fertig, wenn": saving while the control runs loses no values.

The whole service runs (simulator, control, aging program, API over HTTP) and stores a
measurement every 50 ms. Meanwhile several browsers save settings as fast as they can,
two of them different values of the same settings at the same time, another one keeps
creating, changing and starting programs, and one reads the status and the history.
Afterwards every measurement the core stored is in the database, without a gap, and
every saved value is there as last sent, with one event per change.
"""

import asyncio
import itertools
import socket
import sqlite3
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx
import pytest

from apitest import CLIMATE, PASSWORD, TIMERS
from reifeos.config import Settings
from reifeos.control import settings as control_settings
from reifeos.core import Core
from reifeos.db import Database, history
from reifeos.db.database import connect
from reifeos.service import run

DURATION_S = 3.0
STORE_INTERVAL_S = 0.05


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


async def connected(client: httpx.AsyncClient) -> None:
    async with asyncio.timeout(10):
        while True:
            try:
                await client.get("/api/auth")
                return
            except httpx.ConnectError:
                await asyncio.sleep(0.05)


async def test_saving_while_the_control_runs_loses_no_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    port = free_port()
    monkeypatch.setenv("REIFEOS_API__HOST", "127.0.0.1")
    monkeypatch.setenv("REIFEOS_API__PORT", str(port))
    monkeypatch.setenv("REIFEOS_CORE__MEASURE_INTERVAL_S", str(STORE_INTERVAL_S))
    monkeypatch.setenv("REIFEOS_CORE__STORE_INTERVAL_S", str(STORE_INTERVAL_S))

    def prepare(conn: sqlite3.Connection) -> None:
        control_settings.save_climate(conn, CLIMATE)
        control_settings.save_timers(conn, TIMERS)

    async with Database(tmp_path / "reifeos.sqlite3") as db:
        await db.write(prepare)

    stored = 0
    store_once = Core.store_once

    async def counted(self: Core) -> None:
        nonlocal stored
        await store_once(self)
        stored += 1

    monkeypatch.setattr(Core, "store_once", counted)
    stop = asyncio.Event()
    service = asyncio.create_task(run(Settings(data_dir=tmp_path), stop))
    base = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(base_url=base, timeout=10) as admin:
        await connected(admin)
        assert (await admin.post("/api/auth/setup", json={"password": PASSWORD})).is_success

        last: dict[str, float] = {}
        changes = 0
        requests = 0

        async def browser(work: Callable[[httpx.AsyncClient, int], Awaitable[None]]) -> None:
            nonlocal requests
            async with httpx.AsyncClient(base_url=base, timeout=10) as client:
                login = await client.post("/api/auth/login", json={"password": PASSWORD})
                assert login.is_success, login.text
                deadline = time.monotonic() + DURATION_S
                for i in itertools.count():
                    if time.monotonic() > deadline:
                        return
                    await work(client, i)
                    requests += 1

        async def patch(client: httpx.AsyncClient, change: dict[str, object]) -> None:
            nonlocal changes
            response = await client.patch("/api/settings", json=change)
            assert response.status_code == 200, response.text
            changes += 1

        async def temperature(client: httpx.AsyncClient, i: int) -> None:
            value = 10 + i % 6
            await patch(client, {"climate": {"setpoint_temperature": value}})
            last["temperature"] = value

        async def humidity(client: httpx.AsyncClient, i: int) -> None:
            value = 70 + i % 10
            await patch(client, {"climate": {"setpoint_humidity": value}})
            last["humidity"] = value

        async def exhaust(client: httpx.AsyncClient, i: int) -> None:
            value = 60 + i
            await patch(client, {"timers": {"exhaust": {"on_s": value}}, "monitoring": {}})
            last["exhaust"] = value

        async def programs(client: httpx.AsyncClient, i: int) -> None:
            # a phase sets the circulation fan: the same settings as the exhaust browser
            phases = [{"duration_hours": 24, "circulation_duration_s": 100 + i}]
            created = await client.post("/api/programs", json={"name": f"P{i}", "phases": phases})
            assert created.status_code == 201, created.text
            program_id = created.json()["id"]
            renamed = await client.put(
                f"/api/programs/{program_id}", json={"name": f"Programm {i}", "phases": phases}
            )
            assert renamed.status_code == 200, renamed.text
            started = await client.post("/api/program-run", json={"program_id": program_id})
            assert started.status_code == 201, started.text
            assert (await client.delete("/api/program-run")).status_code == 200

        async def reader(client: httpx.AsyncClient, i: int) -> None:
            for path in ("/api/status", "/api/history/measurements", "/api/history/relays"):
                response = await client.get(path)
                assert response.status_code == 200, response.text
            assert (await client.get("/api/settings")).status_code == 200

        await asyncio.gather(
            *(browser(work) for work in (temperature, humidity, exhaust, programs, reader))
        )
    stop.set()
    await asyncio.wait_for(service, timeout=10)

    conn = connect(tmp_path / "reifeos.sqlite3", read_only=True)
    try:
        measurements = history.measurements(conn, 0, 2**40)
        events = history.events(conn, limit=100_000)
        setup = control_settings.load(conn)
        relay_changes = history.relay_changes(conn, 0, 2**40)
    finally:
        conn.close()

    # every measurement the core stored is there, and it kept storing all the time; one
    # more if the service stopped after the last write but before it was counted
    assert stored <= len(measurements) <= stored + 1
    assert stored >= DURATION_S / STORE_INTERVAL_S / 3
    seconds = [m.ts for m in measurements]
    assert max(b - a for a, b in itertools.pairwise(seconds)) <= 1
    assert relay_changes  # the control switched
    # every saved value is there as last sent, with one event per change
    assert setup.climate is not None and setup.timers is not None
    assert setup.climate.setpoint_temperature == last["temperature"]
    assert setup.climate.setpoint_humidity == last["humidity"]
    assert setup.timers.exhaust.on_s == last["exhaust"]
    kinds = [event.kind for event in events]
    assert kinds.count("settings_changed") == changes
    assert "task_crashed" not in kinds
    assert requests > 50
