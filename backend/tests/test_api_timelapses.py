# SPDX-License-Identifier: GPL-3.0-only
"""The timelapses over the API (0.5.0)."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from apitest import START, CabinetApi, open_api, simulated_hardware
from reifeos.db import Database
from reifeos.hardware.simulator import SimCamera, SimulatedCabinet
from reifeos.timelapse import MIN_FREE_BYTES, TimelapseRecorder

pytestmark = pytest.mark.usefixtures("berlin")

PATH = "/api/timelapses"


@pytest.fixture
async def api(db: Database, tmp_path: Path) -> AsyncIterator[CabinetApi]:
    async with open_api(db, hardware=simulated_hardware()) as api:
        api.context.timelapse = TimelapseRecorder(
            db,
            tmp_path / "timelapse",
            api.cabinet.core,
            api.context.events,
            SimCamera(SimulatedCabinet()),
            wall_clock=api.wall,
            free_bytes=lambda: 5 * MIN_FREE_BYTES,
            light_lead_s=0,
        )
        yield api


def recorder(api: CabinetApi) -> TimelapseRecorder:
    assert api.context.timelapse is not None
    return api.context.timelapse


async def test_record_look_and_delete(api: CabinetApi) -> None:
    nothing = (await api.client.get(PATH)).json()
    assert nothing == {
        "settings": {"interval_min": 60, "with_program": False},
        "camera": True,
        "recording": None,
        "next_at": None,
        "problem": None,
        "problem_en": None,
        "timelapses": [],
        "free_bytes": 5 * MIN_FREE_BYTES,
        "min_free_bytes": MIN_FREE_BYTES,
    }

    started = await api.client.post(PATH, json={"name": "Coppa"})
    assert started.status_code == 201, started.text
    assert started.json()["recording"]["pictures"] == 0
    assert started.json()["next_at"] == START  # now
    await recorder(api).step()
    api.wall.now += 3600
    await recorder(api).step()

    state = (await api.client.get(PATH)).json()
    size = len(await SimCamera(SimulatedCabinet()).snapshot())
    timelapse_id = state["recording"]["id"]
    assert state["timelapses"] == [state["recording"]]
    assert state["recording"] == {
        "id": timelapse_id,
        "name": "Coppa",
        "run_id": None,
        "started_at": START,
        "ended_at": None,
        "pictures": 2,
        "bytes": 2 * size,
        "first_at": START,
        "last_at": START + 3600,
        "last_number": 2,
    }
    assert state["next_at"] == START + 7200

    pictures = await api.client.get(f"{PATH}/{timelapse_id}/pictures")
    assert pictures.json() == [
        {"number": 1, "taken_at": START},
        {"number": 2, "taken_at": START + 3600},
    ]
    picture = await api.client.get(f"{PATH}/{timelapse_id}/pictures/2")
    assert picture.status_code == 200
    assert picture.headers["content-type"] == "image/jpeg"
    assert picture.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert picture.content.startswith(b"\xff\xd8")
    missing = await api.client.get(f"{PATH}/{timelapse_id}/pictures/3")
    assert (missing.status_code, missing.json()["detail"]) == (404, "Dieses Bild gibt es nicht.")

    refused = await api.client.delete(f"{PATH}/{timelapse_id}")
    assert refused.status_code == 409
    stopped = await api.client.post(f"{PATH}/{timelapse_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["recording"] is None
    assert stopped.json()["timelapses"][0]["ended_at"] == START + 3600
    deleted = await api.client.delete(f"{PATH}/{timelapse_id}")
    assert deleted.json()["timelapses"] == []
    assert (await api.client.get(f"{PATH}/{timelapse_id}/pictures/1")).status_code == 404


async def test_settings(api: CabinetApi) -> None:
    changed = await api.client.put(
        f"{PATH}/settings", json={"interval_min": 30, "with_program": True}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["settings"] == {"interval_min": 30, "with_program": True}
    assert (await api.client.get(PATH)).json()["settings"]["interval_min"] == 30
    for wrong in (0, 1441, "oft"):
        response = await api.client.put(f"{PATH}/settings", json={"interval_min": wrong})
        assert response.status_code == 422


async def test_refusals(api: CabinetApi) -> None:
    for method, path in (
        ("DELETE", f"{PATH}/7"),
        ("POST", f"{PATH}/7/stop"),
        ("GET", f"{PATH}/7/pictures"),
    ):
        response = await api.client.request(method, path)
        assert response.status_code == 404
        assert response.json()["detail"] == "Eine Timelapse mit der Nummer 7 gibt es nicht."
    assert (await api.client.post(PATH, json={"name": "x" * 81})).status_code == 422
    await api.client.post(PATH, json={})
    second = await api.client.post(PATH, json={})
    assert second.status_code == 409
    assert "schon eine Timelapse" in second.json()["detail"]


async def test_without_a_webcam(api: CabinetApi) -> None:
    recorder(api).camera = None
    response = await api.client.post(PATH, json={})
    assert response.status_code == 503
    assert response.json()["detail"] == "Es ist keine Webcam eingerichtet."
    assert (await api.client.get(PATH)).json()["camera"] is False


async def test_only_logged_in(api: CabinetApi) -> None:
    api.client.cookies.clear()
    for path in (PATH, f"{PATH}/1/pictures", f"{PATH}/1/pictures/1"):
        assert (await api.client.get(path)).status_code == 401
