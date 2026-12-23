# SPDX-License-Identifier: GPL-3.0-only
"""The webcam picture over the API (step 3.6)."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from apitest import CabinetApi, open_api, simulated_hardware
from reifeos.db import Database
from reifeos.hardware import CameraError
from reifeos.hardware.simulator import SimCamera, SimulatedCabinet

JPEG = b"\xff\xd8\xff\xe0 picture \xff\xd9"


class FakeCamera:
    def __init__(self) -> None:
        self.problem: str | None = None
        self.calls = 0

    async def snapshot(self, *, fresh: bool = False) -> bytes:
        self.calls += 1
        await asyncio.sleep(0)
        if self.problem is not None:
            raise CameraError(self.problem)
        return JPEG


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db, hardware=simulated_hardware()) as api:
        yield api


async def test_a_current_picture(api: CabinetApi) -> None:
    camera = api.context.camera = FakeCamera()
    for calls in (1, 2):
        response = await api.client.get("/api/camera")
        assert response.status_code == 200, response.text
        assert response.content == JPEG
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"] == "no-store"
        assert camera.calls == calls  # every request takes a new one


async def test_the_reason_when_there_is_no_picture(
    api: CabinetApi, caplog: pytest.LogCaptureFixture
) -> None:
    camera = api.context.camera = FakeCamera()
    camera.problem = "Keine Webcam unter /dev/video0 (eingesteckt?)."
    response = await api.client.get("/api/camera")
    assert response.status_code == 502
    assert response.json() == {"detail": "Keine Webcam unter /dev/video0 (eingesteckt?)."}
    assert "No webcam picture: Keine Webcam unter /dev/video0" in caplog.text


async def test_without_a_camera(api: CabinetApi) -> None:
    response = await api.client.get("/api/camera")
    assert response.status_code == 503
    assert response.json() == {"detail": "Es ist keine Webcam eingerichtet."}


async def test_the_simulated_camera(api: CabinetApi) -> None:
    cabinet = SimulatedCabinet()
    api.context.camera = SimCamera(cabinet)
    response = await api.client.get("/api/camera")
    assert response.status_code == 200
    assert response.content.startswith(b"\xff\xd8")
    cabinet.fail("camera")
    response = await api.client.get("/api/camera")
    assert response.status_code == 502
    assert response.json() == {"detail": "Die simulierte Webcam ist ausgefallen."}


async def test_documented(api: CabinetApi) -> None:
    spec = (await api.client.get("/api/openapi.json")).json()
    answers = spec["paths"]["/api/camera"]["get"]["responses"]
    assert set(answers) == {"200", "401", "502", "503"}
    assert "image/jpeg" in answers["200"]["content"]
