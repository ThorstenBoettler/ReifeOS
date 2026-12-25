# SPDX-License-Identifier: GPL-3.0-only
"""New firmware for the Nextion display over the API (step 3.5)."""

import asyncio
import io
import zipfile
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import BinaryIO

import pytest

from apitest import CabinetApi, open_api
from reifeos import firmware as firmware_module
from reifeos.api import display as display_api
from reifeos.db import Database
from reifeos.display_firmware import Look, convert
from reifeos.firmware import DisplayFirmware, FirmwareTarget
from reifeos.hardware.nextion import DisplayInfo, UploadFailedError
from reifeos.piager_files import unpack
from tft import pi_ager_tft

TFT = bytes(range(256)) * 40


class FakeDisplay:
    def __init__(self) -> None:
        self.connected = True
        self.info: DisplayInfo | None = DisplayInfo(9600, model="NX3224T024_011R", firmware="163")
        self.look: Look | None = "pi_ager"
        self.received: list[bytes] = []
        self.release = asyncio.Event()
        self.problem: str | None = None

    async def upload_firmware(
        self, file: BinaryIO, size: int, progress: Callable[[int], None]
    ) -> None:
        data = file.read()
        assert len(data) == size
        self.received.append(data)
        progress(size // 2)
        await self.release.wait()
        if self.problem is not None:
            raise UploadFailedError(self.problem)
        progress(size)


def zipped(**members: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name.replace("_", "-").replace("-tft", ".tft"), data)
    return buffer.getvalue()


@pytest.fixture
def screen() -> FakeDisplay:
    return FakeDisplay()


@pytest.fixture
def work(tmp_path: Path) -> Path:
    path = tmp_path / "data"
    path.mkdir()
    return path


def leftovers(work: Path) -> list[str]:
    """Nothing of the firmware stays on the card."""
    return [path.name for path in work.iterdir()]


@pytest.fixture
async def api(db: Database, screen: FakeDisplay, work: Path) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        assert isinstance(screen, FirmwareTarget)
        api.context.firmware = DisplayFirmware(screen, api.context.events, work)
        yield api


async def finished(api: CabinetApi) -> None:
    assert api.context.firmware is not None
    await api.context.firmware.wait()


async def test_send_firmware(api: CabinetApi, screen: FakeDisplay, work: Path) -> None:
    response = await api.client.get("/api/display/firmware")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "connected": True,
        "model": "NX3224T024_011R",
        "firmware": "163",
        "look": "pi_ager",
        "looks": ["reifeos", "original"],
        "running": False,
        "sent": 0,
        "total": 0,
        "last": None,
    }
    response = await api.client.put("/api/display/firmware", content=TFT)
    assert response.status_code == 202, response.text
    assert response.json()["running"] is True
    assert response.json()["total"] == len(TFT)
    await asyncio.sleep(0.05)
    state = (await api.client.get("/api/display/firmware")).json()
    assert (state["sent"], state["total"]) == (len(TFT) // 2, len(TFT))
    for again in (
        await api.client.put("/api/display/firmware", content=TFT),
        await api.client.post("/api/display/firmware?look=reifeos"),
    ):
        assert again.status_code == 409
        assert again.json()["detail"] == "Es wird schon Firmware aufgespielt."

    screen.release.set()
    await finished(api)
    state = (await api.client.get("/api/display/firmware")).json()
    assert state["running"] is False
    assert state["sent"] == len(TFT)
    assert state["last"]["ok"] is True
    assert state["last"]["message"] == (
        "Display-Firmware aufgespielt (0,0 MB, Display meldet Firmware 163)."
    )
    assert screen.received == [TFT]
    assert [e.message for e in await api.events("display_firmware_started")] == [
        "Display-Firmware wird aufgespielt (0,0 MB)."
    ]
    assert len(await api.events("display_firmware_finished")) == 1
    assert leftovers(work) == []


@pytest.mark.parametrize("look", ["reifeos", "original"])
async def test_without_a_file(
    api: CabinetApi, screen: FakeDisplay, work: Path, tmp_path: Path, look: str
) -> None:
    """ReifeOS brings the firmware for the display along."""
    expected = tmp_path / "pi-ager.tft"
    unpack("NX3224T024", expected)
    if look == "reifeos":
        convert(expected, tmp_path / "reifeos.tft")
        expected = tmp_path / "reifeos.tft"
    screen.release.set()
    response = await api.client.post(f"/api/display/firmware?look={look}")
    assert response.status_code == 202, response.text
    assert response.json()["total"] == expected.stat().st_size
    await finished(api)
    assert screen.received == [expected.read_bytes()]
    assert leftovers(work) == []


@pytest.mark.parametrize(
    ("model", "looks"), [("NX3224F028_011", ["original"]), ("NX4832K035_011R", []), (None, [])]
)
async def test_what_other_models_can_have(
    api: CabinetApi, screen: FakeDisplay, work: Path, model: str | None, looks: list[str]
) -> None:
    screen.info = DisplayInfo(9600, model=model) if model is not None else None
    state = (await api.client.get("/api/display/firmware")).json()
    assert state["looks"] == looks
    response = await api.client.post("/api/display/firmware?look=reifeos")
    assert response.status_code == 422
    assert response.json() == {
        "detail": "Diese Firmware gibt es für das Modell dieses Displays nicht.",
        "detail_en": "There is no such firmware for the model of this display.",
    }
    assert screen.received == []
    assert leftovers(work) == []


async def test_pi_ager_zip(api: CabinetApi, screen: FakeDisplay) -> None:
    screen.release.set()
    response = await api.client.put(
        "/api/display/firmware", content=zipped(pi_ager_tft=TFT, readme_txt=b"hallo")
    )
    assert response.status_code == 202, response.text
    await finished(api)
    assert screen.received == [TFT]


@pytest.mark.parametrize("packed", [False, True])
async def test_reifeos_look(
    api: CabinetApi, screen: FakeDisplay, work: Path, tmp_path: Path, packed: bool
) -> None:
    """Pi-Ager's file gets ReifeOS' look on the way to the display."""
    original = pi_ager_tft()
    (tmp_path / "pi-ager.tft").write_bytes(original)
    convert(tmp_path / "pi-ager.tft", tmp_path / "reifeos.tft")
    screen.release.set()
    content = zipped(pi_ager_tft=original) if packed else original
    response = await api.client.put("/api/display/firmware?look=reifeos", content=content)
    assert response.status_code == 202, response.text
    await finished(api)
    assert screen.received == [(tmp_path / "reifeos.tft").read_bytes()]
    assert leftovers(work) == []


async def test_reifeos_look_needs_pi_agers_file(
    api: CabinetApi, screen: FakeDisplay, work: Path
) -> None:
    response = await api.client.put("/api/display/firmware?look=reifeos", content=TFT)
    assert response.status_code == 422
    assert response.json()["detail"] == "Das ist keine Firmware für ein Nextion-Display."
    assert leftovers(work) == []
    response = await api.client.put("/api/display/firmware?look=steak", content=TFT)
    assert response.status_code == 422
    assert screen.received == []


@pytest.mark.parametrize(
    ("content", "detail"),
    [
        (b"", "Es kam keine Datei an."),
        (zipped(readme_txt=b"x"), "genau eine .tft-Datei"),
        (zipped(a_tft=TFT, b_tft=TFT), "genau eine .tft-Datei"),
        (b"PK\x03\x04kaputt", "Die ZIP-Datei ist kaputt"),
        (zipped(pi_ager_tft=b""), "Die Firmware-Datei ist leer."),
    ],
)
async def test_useless_files(
    api: CabinetApi, screen: FakeDisplay, work: Path, content: bytes, detail: str
) -> None:
    response = await api.client.put("/api/display/firmware", content=content)
    assert response.status_code == 422
    assert detail in response.json()["detail"]
    assert screen.received == []
    assert leftovers(work) == []


async def test_too_large(api: CabinetApi, work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(firmware_module, "MAX_BYTES", 1000)
    monkeypatch.setattr(display_api, "MAX_BYTES", 1000)
    response = await api.client.put("/api/display/firmware", content=TFT)
    assert response.status_code == 413

    async def chunks() -> AsyncIterator[bytes]:  # without Content-Length
        for _ in range(4):
            yield b"x" * 400

    response = await api.client.put("/api/display/firmware", content=chunks())
    assert response.status_code == 413
    assert response.json()["detail"] == "Die Firmware ist größer als 0 MB."
    response = await api.client.put("/api/display/firmware", content=zipped(pi_ager_tft=TFT))
    assert response.status_code == 413
    assert leftovers(work) == []


async def test_failed_upload(api: CabinetApi, screen: FakeDisplay) -> None:
    screen.problem = "Das Display hat nach 8192 Bytes abgebrochen (keine Antwort)."
    screen.release.set()
    response = await api.client.put("/api/display/firmware", content=TFT)
    assert response.status_code == 202
    await finished(api)
    last = (await api.client.get("/api/display/firmware")).json()["last"]
    assert last["ok"] is False
    assert last["message"] == (
        "Display-Firmware nicht aufgespielt: Das Display hat nach 8192 Bytes abgebrochen "
        "(keine Antwort)."
    )
    assert len(await api.events("display_firmware_failed")) == 1


async def test_without_display(api: CabinetApi, screen: FakeDisplay) -> None:
    screen.connected = False
    screen.info = None
    response = await api.client.put("/api/display/firmware", content=TFT)
    assert response.status_code == 409
    assert response.json()["detail"] == "Es ist kein Display verbunden."
    state = (await api.client.get("/api/display/firmware")).json()
    assert (state["connected"], state["model"], state["firmware"]) == (False, None, None)
    api.context.firmware = None
    response = await api.client.get("/api/display/firmware")
    assert response.status_code == 503
    assert response.json()["detail"] == "Es ist kein Nextion-Display eingerichtet."
