# SPDX-License-Identifier: GPL-3.0-only
"""Step 3.2: status, start and stop, the light."""

import sqlite3
from collections.abc import AsyncIterator

import pytest

from apitest import START, CabinetApi, open_api
from reifeos.api.common import NOT_READY
from reifeos.control import operation
from reifeos.db import Database, program_runs, programs
from reifeos.db.programs import Phase
from reifeos.hardware import InputReading, Relay


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


async def test_status_before_the_first_measurement(api: CabinetApi) -> None:
    status = (await api.client.get("/api/status")).json()
    assert status["time"] == START
    assert status["running"] is True
    assert status["safe_state"] == []
    assert status["measured_at"] is None
    assert status["climate"] is None
    assert status["climate_mean"] is None
    assert status["setpoints"] == {
        "mode": 1,
        "mode_name": "Kühlen mit Befeuchtung",
        "temperature": 12.0,
        "humidity": 78.0,
    }
    assert status["relays"] == {str(relay): False for relay in Relay}
    assert status["program"] is None


async def test_status_with_measurements_relays_and_inputs(api: CabinetApi) -> None:
    core = api.cabinet.core
    await core.measure_once()
    await core.control_once()
    core.status.inputs = InputReading(switch_closed=True)
    status = (await api.client.get("/api/status")).json()
    climate = status["climate"]
    assert climate["temperature"] == core.status.climate.temperature  # type: ignore[union-attr]
    assert climate["humidity_abs"] > 0
    assert status["climate_mean"]["temperature"] == pytest.approx(climate["temperature"], abs=0.01)
    assert status["climate_external"] is not None
    assert len(status["meat"]) == 2
    assert len(status["weights"]) == 1
    assert status["relays"] == {str(relay): on for relay, on in core.status.relays.items()}
    assert any(status["relays"].values())  # the control switched something
    assert status["inputs"] == {"switch_closed": True, "battery_low": False, "power_failed": False}
    assert status["defrosting"] is False
    assert status["failed_sensors"] == []


async def test_status_shows_the_running_program(api: CabinetApi) -> None:
    def start(conn: sqlite3.Connection) -> None:
        program_id = programs.create(conn, "Salami", [Phase(24, 1, 14.0, 85.0), Phase(48)])
        program = programs.get(conn, program_id)
        assert program is not None
        program_runs.start(conn, program)

    await api.db.write(start)
    await api.cabinet.program.step()  # type: ignore[union-attr]
    api.clock.now += 2.5 * 3600
    program = (await api.client.get("/api/status")).json()["program"]
    assert program["program_name"] == "Salami"
    assert program["picked_up"] is True
    assert (program["phase"], program["hour"]) == (1, 3)
    assert program["phase_elapsed_s"] == 2.5 * 3600
    assert program["phase_remaining_s"] == 21.5 * 3600
    assert program["remaining_s"] == (21.5 + 48) * 3600
    setpoints = (await api.client.get("/api/status")).json()["setpoints"]
    assert setpoints["temperature"] == 14.0  # the phase applied


async def test_stop_and_start(api: CabinetApi) -> None:
    response = await api.client.put("/api/control", json={"running": False})
    assert response.status_code == 200
    assert response.json() == {"running": False}
    assert api.cabinet.core.status.running is False
    assert await api.db.read(operation.is_running) is False
    stopped = await api.events("control_stopped")
    assert "im Browser" in stopped[-1].message
    assert stopped[-1].data == {"source": "api"}

    assert (await api.client.put("/api/control", json={"running": True})).json() == {
        "running": True
    }
    assert await api.db.read(operation.is_running) is True
    assert "Regelung gestartet (im Browser)." in [
        e.message for e in await api.events("control_started")
    ]


async def test_stop_wakes_the_program(api: CabinetApi) -> None:
    runner = api.cabinet.program
    assert runner is not None
    assert not runner._wake.is_set()
    await api.client.put("/api/control", json={"running": False})
    assert runner._wake.is_set()


async def test_control_needs_a_boolean(api: CabinetApi) -> None:
    for body in ({}, {"running": "vielleicht"}, {"running": True, "extra": 1}):
        response = await api.client.put("/api/control", json=body)
        assert response.status_code == 422, body
    assert api.cabinet.core.status.running is True


async def test_the_light_by_hand(api: CabinetApi) -> None:
    response = await api.client.put("/api/control/light", json={"on": True})
    assert response.json() == {"on": True}
    assert api.cabinet.core.status.relays[Relay.LIGHT] is True
    assert (await api.client.get("/api/status")).json()["manual_light"] is True
    assert (await api.client.get("/api/status")).json()["camera_light"] is False
    response = await api.client.put("/api/control/light", json={"on": False})
    assert response.json() == {"on": False}
    assert api.cabinet.core.status.relays[Relay.LIGHT] is False


async def test_without_a_cabinet_the_endpoints_say_so(api: CabinetApi) -> None:
    api.context.cabinet = None
    for method, path in (("GET", "/api/status"), ("PUT", "/api/control")):
        response = await api.client.request(method, path, json={"running": True})
        assert response.status_code == 503
        assert response.json() == {"detail": NOT_READY}
