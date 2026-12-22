# SPDX-License-Identifier: GPL-3.0-only
"""Step 3.2: aging programs and their runs through the API."""

from collections.abc import AsyncIterator
from typing import Any

import pytest

from apitest import CabinetApi, open_api
from reifeos.db import Database, program_runs

SALAMI: dict[str, Any] = {
    "name": "Salami",
    "description": "Klassisch",
    "phases": [
        {"duration_hours": 24, "mode": 1, "temperature": 18, "humidity": 90},
        {"duration_hours": 72, "temperature": 14, "comment": "Schimmel prüfen"},
        {"duration_hours": 240, "humidity": 75, "exhaust_duration_s": 900},
    ],
}


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


async def create(api: CabinetApi, program: dict[str, Any] = SALAMI) -> dict[str, Any]:
    response = await api.client.post("/api/programs", json=program)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_create_list_and_get(api: CabinetApi) -> None:
    assert (await api.client.get("/api/programs")).json() == []
    created = await create(api)
    assert created["name"] == "Salami"
    assert created["hours"] == 336
    assert created["phases"][1] == {
        "duration_hours": 72,
        "mode": None,
        "temperature": 14.0,
        "humidity": None,
        "circulation_duration_s": None,
        "circulation_period_s": None,
        "exhaust_duration_s": None,
        "exhaust_period_s": None,
        "comment": "Schimmel prüfen",
    }
    assert (await api.client.get("/api/programs")).json() == [created]
    assert (await api.client.get(f"/api/programs/{created['id']}")).json() == created


async def test_names_are_unique_and_trimmed(api: CabinetApi) -> None:
    await create(api, {**SALAMI, "name": "  Salami  "})
    response = await api.client.post("/api/programs", json=SALAMI)
    assert response.status_code == 409
    assert response.json() == {"detail": "Es gibt schon ein Reifeprogramm „Salami“."}


@pytest.mark.parametrize(
    "program",
    [
        {**SALAMI, "phases": []},
        {**SALAMI, "name": " "},
        {**SALAMI, "phases": [{"duration_hours": 0}]},
        {**SALAMI, "phases": [{"duration_hours": 1, "temperature": 65}]},
        {**SALAMI, "phases": [{"duration_hours": 1, "humidity": 96}]},
        {**SALAMI, "phases": [{"duration_hours": 1, "mode": 5}]},
        {**SALAMI, "phases": [{"duration_hours": 1, "exhaust_period_s": -1}]},
        {**SALAMI, "phases": [{"duration_hours": 1, "colour": "rot"}]},
        {**SALAMI, "owner": "ich"},
    ],
)
async def test_invalid_programs_are_refused(api: CabinetApi, program: dict[str, Any]) -> None:
    response = await api.client.post("/api/programs", json=program)
    assert response.status_code == 422, program
    assert (await api.client.get("/api/programs")).json() == []


async def test_unknown_programs(api: CabinetApi) -> None:
    for method in ("GET", "PUT", "DELETE"):
        response = await api.client.request(method, "/api/programs/7", json=SALAMI)
        assert response.status_code == 404, method
        assert response.json() == {"detail": "Ein Reifeprogramm mit der Nummer 7 gibt es nicht."}


async def test_update(api: CabinetApi) -> None:
    created = await create(api)
    api.wall.now += 10  # not used by the database, which takes the real time
    change = {"name": "Salami fein", "phases": [{"duration_hours": 12, "mode": 0}]}
    response = await api.client.put(f"/api/programs/{created['id']}", json=change)
    assert response.status_code == 200, response.text
    updated = response.json()
    assert (updated["name"], updated["description"], updated["hours"]) == ("Salami fein", "", 12)
    assert updated["created_at"] == created["created_at"]
    await create(api, {**SALAMI, "name": "Coppa"})
    clash = await api.client.put(f"/api/programs/{created['id']}", json={**change, "name": "Coppa"})
    assert clash.status_code == 409
    assert (await api.client.get(f"/api/programs/{created['id']}")).json() == updated


async def test_delete(api: CabinetApi) -> None:
    created = await create(api)
    response = await api.client.delete(f"/api/programs/{created['id']}")
    assert response.status_code == 204
    assert (await api.client.get("/api/programs")).json() == []
    assert (await api.client.delete(f"/api/programs/{created['id']}")).status_code == 404


# --- runs -------------------------------------------------------------------------------


async def test_start_follow_and_stop(api: CabinetApi) -> None:
    assert (await api.client.get("/api/program-run")).json() is None
    program = await create(api)
    runner = api.cabinet.program
    assert runner is not None

    response = await api.client.post(
        "/api/program-run", json={"program_id": program["id"], "phase": 2, "hour": 3}
    )
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["program_id"] == program["id"]
    assert run["running"] is True
    assert (run["start_phase"], run["start_hour"]) == (2, 3)
    assert run["picked_up"] is False
    assert run["phase"] is None
    assert runner._wake.is_set()  # the service looks right away

    await runner.step()
    api.clock.now += 1800
    run = (await api.client.get("/api/program-run")).json()
    assert run["picked_up"] is True
    assert (run["phase"], run["hour"]) == (2, 3)
    assert run["phase_elapsed_s"] == 2.5 * 3600
    assert run["phase_remaining_s"] == 69.5 * 3600
    assert run["remaining_s"] == (69.5 + 240) * 3600
    assert api.cabinet.strategy.settings is not None
    assert api.cabinet.strategy.settings.setpoint_temperature == 14.0

    again = await api.client.post("/api/program-run", json={"program_id": program["id"]})
    assert again.status_code == 409
    assert again.json() == {"detail": "Es läuft schon „Salami“. Erst anhalten."}

    runner._wake.clear()
    response = await api.client.delete("/api/program-run")
    assert response.status_code == 200
    stopped = response.json()
    assert stopped["running"] is False
    assert stopped["end_reason"] == "stopped"
    assert stopped["remaining_s"] == 0.0
    assert runner._wake.is_set()
    await runner.step()
    assert [e.kind for e in await api.events("program_stopped")] == ["program_stopped"]

    response = await api.client.delete("/api/program-run")
    assert response.status_code == 409
    assert response.json() == {"detail": "Es läuft kein Reifeprogramm."}
    assert (await api.client.get("/api/program-run")).json()["id"] == stopped["id"]


@pytest.mark.parametrize(
    ("start", "detail"),
    [
        ({"phase": 4}, "Phase 4 gibt es nicht, „Salami“ hat 3 Phasen."),
        ({"phase": 1, "hour": 25}, "Stunde 25 gibt es nicht, Phase 1 hat 24."),
    ],
)
async def test_a_start_that_does_not_exist(
    api: CabinetApi, start: dict[str, int], detail: str
) -> None:
    program = await create(api)
    response = await api.client.post(
        "/api/program-run", json={"program_id": program["id"], **start}
    )
    assert response.status_code == 422
    assert response.json() == {"detail": detail}
    assert await api.db.read(program_runs.running) is None


async def test_start_an_unknown_program(api: CabinetApi) -> None:
    response = await api.client.post("/api/program-run", json={"program_id": 3})
    assert response.status_code == 404


async def test_no_start_without_climate_settings(db: Database) -> None:
    async with open_api(db, climate=None, timers=None) as api:
        program = await create(api)
        response = await api.client.post("/api/program-run", json={"program_id": program["id"]})
    assert response.status_code == 422
    assert response.json()["detail"].startswith("Ohne Regelungseinstellungen läuft kein Programm")


async def test_the_run_follows_its_changed_program(api: CabinetApi) -> None:
    """Step 4.5: the editor changes the program that runs."""
    program = await create(api)
    runner = api.cabinet.program
    assert runner is not None
    await api.client.post("/api/program-run", json={"program_id": program["id"], "phase": 2})
    await runner.step()
    runner._wake.clear()

    phases = [dict(phase) for phase in SALAMI["phases"]]
    phases[1]["temperature"] = 12
    phases.append({"duration_hours": 48, "humidity": 70})
    response = await api.client.put(
        f"/api/programs/{program['id']}", json={**SALAMI, "phases": phases}
    )
    assert response.status_code == 200, response.text
    assert runner._wake.is_set()  # the service takes it right away
    run = (await api.client.get("/api/program-run")).json()
    assert len(run["phases"]) == 4
    assert run["phases"][1]["temperature"] == 12
    await runner.step()
    settings = runner.strategy.settings
    assert settings is not None and settings.setpoint_temperature == 12
    (changed,) = await api.events("program_changed")
    assert "Phase 2 von 4 gilt sofort" in changed.message

    # it runs in phase 2: it needs at least two phases
    response = await api.client.put(
        f"/api/programs/{program['id']}", json={**SALAMI, "phases": phases[:1]}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "„Salami“ läuft gerade in Phase 2. Solange es läuft, braucht es mindestens 2 Phasen."
    )
    assert len((await api.client.get(f"/api/programs/{program['id']}")).json()["phases"]) == 4


async def test_a_run_keeps_its_phases_when_another_program_changes_or_its_own_goes(
    api: CabinetApi,
) -> None:
    program = await create(api)
    other = await create(api, {**SALAMI, "name": "Coppa"})
    await api.client.post("/api/program-run", json={"program_id": program["id"]})
    await api.client.put(
        f"/api/programs/{other['id']}",
        json={**SALAMI, "name": "Coppa", "phases": [{"duration_hours": 1}]},
    )
    assert len((await api.client.get("/api/program-run")).json()["phases"]) == 3
    assert (await api.client.delete(f"/api/programs/{program['id']}")).status_code == 204
    run = (await api.client.get("/api/program-run")).json()
    assert run["program_id"] is None
    assert run["running"] is True
    assert len(run["phases"]) == 3
