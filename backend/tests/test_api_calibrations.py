# SPDX-License-Identifier: GPL-3.0-only
"""Step 3.2: calibrations through the API, used by the running service at once."""

import dataclasses
from collections.abc import AsyncIterator
from typing import cast

import pytest

from apitest import CabinetApi, open_api, simulated_hardware
from reifeos.cabinet import TARE_VALID_S
from reifeos.db import Database, calibrations
from reifeos.hardware import ClimateReading, Hardware
from reifeos.hardware.hx711 import Hx711, Hx711Error, Hx711Scale
from reifeos.hardware.mcp3204 import (
    PROBE_TYPES,
    CurrentType,
    Mcp3204,
    Mcp3204CurrentSensor,
    Mcp3204MeatProbes,
    NtcType,
)


class RawHx711:
    """Stands in for the HX711: every reading is ``raw``."""

    def __init__(self, raw: int) -> None:
        self.raw = raw
        self.broken = False
        self.retries = 0

    def read(self) -> int:
        if self.broken:
            raise Hx711Error("antwortet nicht (Daten bleiben auf 1)")
        return self.raw


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


def pi_hardware(hx: RawHx711) -> Hardware:
    """The simulator, but with the drivers of the Pi for probes and one scale."""
    adc = cast(Mcp3204, object())  # never read in these tests
    lem = PROBE_TYPES[18]
    assert isinstance(lem, CurrentType)
    return dataclasses.replace(
        simulated_hardware(),
        meat_probes=Mcp3204MeatProbes(adc, (None, None, None)),
        current_sensor=Mcp3204CurrentSensor(adc, lem),
        scales=(Hx711Scale(cast(Hx711, hx), "Waage 1"),),
    )


def types_of(hardware: Hardware) -> tuple[NtcType | None, ...]:
    assert isinstance(hardware.meat_probes, Mcp3204MeatProbes)
    return hardware.meat_probes.types


async def calibrated(api: CabinetApi) -> list[str]:
    return [event.message for event in await api.events("calibration_changed")]


async def test_all_calibrations(api: CabinetApi) -> None:
    body = (await api.client.get("/api/calibrations")).json()
    assert body["humidity_offsets"] == {"climate": 0.0, "climate_external": 0.0}
    assert body["meat_probes"] == [
        {"channel": channel, "type": None, "name": None} for channel in range(1, 5)
    ]
    assert body["scales"] == [
        {"number": 1, "reference_unit": None, "offset": None, "present": True},
        {"number": 2, "reference_unit": None, "offset": None, "present": False},
    ]


async def test_the_probe_types(api: CabinetApi) -> None:
    types = (await api.client.get("/api/calibrations/probe-types")).json()
    assert len(types) == len(PROBE_TYPES)
    assert types[0] == {"number": 1, "name": "Fantast", "kind": "ntc"}
    assert types[17] == {"number": 18, "name": "LEM-HO6P-AC", "kind": "current"}


async def test_humidity_offset_applies_at_once(api: CabinetApi) -> None:
    response = await api.client.put(
        "/api/calibrations/humidity/climate", json={"humidity_offset": 2.5}
    )
    assert response.status_code == 200, response.text
    assert response.json()["humidity_offsets"] == {"climate": 2.5, "climate_external": 0.0}
    core = api.cabinet.core
    assert core.humidity_offsets == {"climate": 2.5}
    assert core._calibrated("climate", ClimateReading(10.0, 50.0)) == ClimateReading(10.0, 52.5)
    assert await api.db.read(lambda c: calibrations.get(c, "climate")) == {"humidity_offset": 2.5}
    assert await calibrated(api) == [
        "Feuchte des Klimasensors korrigiert um +2,5 % (vorher +0,0 %)"
    ]

    await api.client.put(
        "/api/calibrations/humidity/climate_external", json={"humidity_offset": -1}
    )
    await api.client.put("/api/calibrations/humidity/climate", json={"humidity_offset": 0})
    assert core.humidity_offsets == {"climate_external": -1.0}
    assert (await calibrated(api))[-1] == (
        "Feuchte des Klimasensors korrigiert um +0,0 % (vorher +2,5 %)"
    )


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/calibrations/humidity/climate", {"humidity_offset": 31}),
        ("/api/calibrations/humidity/climate", {}),
        ("/api/calibrations/humidity/aussen", {"humidity_offset": 1}),
        ("/api/calibrations/probes/5", {"type": 1}),
        ("/api/calibrations/probes/1", {"type": 0}),
        ("/api/calibrations/scales/3", {"reference_unit": 1, "offset": 0}),
        ("/api/calibrations/scales/1", {"reference_unit": 1}),
    ],
)
async def test_invalid_requests(api: CabinetApi, path: str, body: dict[str, object]) -> None:
    response = await api.client.put(path, json=body)
    assert response.status_code == 422, (path, body)
    assert await api.db.read(calibrations.get_all) == {}


async def test_probe_types_apply_at_once(db: Database) -> None:
    async with open_api(db, hardware=pi_hardware(RawHx711(0))) as api:
        hardware = api.cabinet.core.hardware
        assert isinstance(hardware.meat_probes, Mcp3204MeatProbes)
        assert isinstance(hardware.current_sensor, Mcp3204CurrentSensor)

        response = await api.client.put("/api/calibrations/probes/2", json={"type": 1})
        assert response.status_code == 200, response.text
        assert response.json()["meat_probes"][1] == {"channel": 2, "type": 1, "name": "Fantast"}
        assert types_of(hardware) == (None, PROBE_TYPES[1], None)

        await api.client.put("/api/calibrations/probes/4", json={"type": 19})
        assert hardware.current_sensor.probe == PROBE_TYPES[19]
        await api.client.put("/api/calibrations/probes/2", json={"type": None})
        assert types_of(hardware) == (None, None, None)
        assert await calibrated(api) == [
            "Fühler 2: Fantast",
            "Fühler 4: LEM-HO6P-DC",
            "Fühler 2: kein Fühler",
        ]


async def test_a_current_transducer_only_on_channel_4(api: CabinetApi) -> None:
    response = await api.client.put("/api/calibrations/probes/1", json={"type": 18})
    assert response.status_code == 422
    assert "nur an Kanal 4" in response.json()["detail"]
    unknown = await api.client.put("/api/calibrations/probes/1", json={"type": 99})
    assert unknown.status_code == 422
    assert isinstance(PROBE_TYPES[1], NtcType)


async def test_scale_values_by_hand(db: Database) -> None:
    hx = RawHx711(18_000)
    async with open_api(db, hardware=pi_hardware(hx)) as api:
        response = await api.client.put(
            "/api/calibrations/scales/1", json={"reference_unit": 20, "offset": 400}
        )
        assert response.status_code == 200, response.text
        assert response.json()["scales"][0] == {
            "number": 1,
            "reference_unit": 20.0,
            "offset": 400.0,
            "present": True,
        }
        assert await api.cabinet.core.hardware.scales[0].read() == 500.0  # at once
        zero = await api.client.put(
            "/api/calibrations/scales/1", json={"reference_unit": 0, "offset": 0}
        )
        assert zero.status_code == 422
        assert zero.json() == {"detail": "Der Referenzwert darf nicht 0 sein."}
        assert await calibrated(api) == [
            "Waage 1 eingestellt: Referenzwert 20,000, Nullpunkt 400,000 g"
        ]


async def test_tare_and_calibrate_a_scale(db: Database) -> None:
    hx = RawHx711(8000)
    async with open_api(db, hardware=pi_hardware(hx)) as api:
        not_tared = await api.client.post(
            "/api/calibrations/scales/1/calibrate", json={"weight_g": 500}
        )
        assert not_tared.status_code == 409
        assert not_tared.json()["detail"].startswith("Erst die leere Waage 1 tarieren")

        tared = await api.client.post("/api/calibrations/scales/1/tare")
        assert tared.status_code == 200, tared.text
        assert tared.json()["scales"][0]["offset"] == 8000.0

        hx.raw = 8000 + 500 * 20  # 500 g on a scale that gives 20 per gram
        response = await api.client.post(
            "/api/calibrations/scales/1/calibrate", json={"weight_g": 500}
        )
        assert response.status_code == 200, response.text
        scale = response.json()["scales"][0]
        assert scale["reference_unit"] == pytest.approx(20.0)
        assert scale["offset"] == pytest.approx(400.0)
        assert await api.cabinet.core.hardware.scales[0].read() == pytest.approx(500.0)
        stored = await api.db.read(lambda c: calibrations.get(c, "scale_1"))
        assert stored == {"referenceunit": scale["reference_unit"], "offset": scale["offset"]}
        assert await calibrated(api) == [
            "Waage 1 tariert",
            "Waage 1 mit 500 g kalibriert: Referenzwert 20,000",
        ]
        # the tare counts for one calibration only
        again = await api.client.post(
            "/api/calibrations/scales/1/calibrate", json={"weight_g": 500}
        )
        assert again.status_code == 409


async def test_a_calibration_needs_a_fresh_tare_and_a_weight(db: Database) -> None:
    hx = RawHx711(8000)
    async with open_api(db, hardware=pi_hardware(hx)) as api:
        await api.client.post("/api/calibrations/scales/1/tare")
        nothing = await api.client.post(
            "/api/calibrations/scales/1/calibrate", json={"weight_g": 500}
        )
        assert nothing.status_code == 422
        assert nothing.json()["detail"].startswith("Mit und ohne Gewicht kam dasselbe heraus")
        api.wall.now += TARE_VALID_S + 1
        hx.raw = 18_000
        late = await api.client.post("/api/calibrations/scales/1/calibrate", json={"weight_g": 500})
        assert late.status_code == 409
        for weight in (0, -5):
            response = await api.client.post(
                "/api/calibrations/scales/1/calibrate", json={"weight_g": weight}
            )
            assert response.status_code == 422


async def test_a_scale_that_does_not_answer(db: Database) -> None:
    hx = RawHx711(8000)
    async with open_api(db, hardware=pi_hardware(hx)) as api:
        hx.broken = True
        response = await api.client.post("/api/calibrations/scales/1/tare")
        assert response.status_code == 503
        assert response.json()["detail"].startswith("Waage 1: antwortet nicht")
        assert response.json()["detail"].endswith("Nichts geändert.")
        assert await api.db.read(calibrations.get_all) == {}


async def test_scales_of_the_simulator(api: CabinetApi) -> None:
    response = await api.client.post("/api/calibrations/scales/1/tare")
    assert response.status_code == 200
    assert response.json()["scales"][0]["offset"] is None  # the simulator stores nothing
    calibrate = await api.client.post(
        "/api/calibrations/scales/1/calibrate", json={"weight_g": 100}
    )
    assert calibrate.status_code == 409
    assert "Simulator" in calibrate.json()["detail"]
    missing = await api.client.post("/api/calibrations/scales/2/tare")
    assert missing.status_code == 409
    assert missing.json() == {"detail": "Waage 2 gibt es nicht, nur 1 bis 1."}
    stored = await api.client.put(
        "/api/calibrations/scales/1", json={"reference_unit": 2, "offset": 1}
    )
    assert stored.json()["scales"][0]["reference_unit"] == 2.0


async def test_without_scales(db: Database) -> None:
    async with open_api(db, hardware=simulated_hardware(scales=0)) as api:
        response = await api.client.post("/api/calibrations/scales/1/tare")
    assert response.status_code == 409
    assert response.json() == {"detail": "Waage 1 gibt es nicht, es ist keine eingerichtet."}
