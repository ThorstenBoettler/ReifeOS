# SPDX-License-Identifier: GPL-3.0-only
"""The hardware the service runs with, for the page "Hardware" (step 4.6)."""

import tomllib
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from apitest import CabinetApi, open_api
from helpertest import RunningHelper, running_helper
from reifeos.config import HardwareBackend, HardwareSettings
from reifeos.db import Database


async def test_shows_the_hardware_part_of_the_configuration(db: Database) -> None:
    async with open_api(db) as api:
        api.context.hardware_settings = HardwareSettings(
            external_sensor=True,
            external_sensor_type="mithermometer",
            mithermometer="ATC_800BF3",
            meat_probes=2,
            scales=1,
        )
        api.context.config_file = Path("/etc/reifeos/reifeos.toml")
        response = await api.client.get("/api/system/hardware")
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["config_file"] == "/etc/reifeos/reifeos.toml"
    settings = answer["settings"]
    assert settings["external_sensor_type"] == "mithermometer"
    assert settings["mithermometer"] == "ATC_800BF3"
    assert settings["meat_probes"] == 2
    assert settings["scales"] == 1
    assert settings["sensor_type"] == "sht3x"  # the default, not in the file
    assert settings["display"] is False
    sht3x = next(kind for kind in answer["sensor_types"] if kind["value"] == "sht3x")
    assert sht3x == {"value": "sht3x", "label": "SHT3x", "addresses": [0x44, 0x45]}


async def test_without_a_configuration_file(db: Database) -> None:
    async with open_api(db) as api:
        response = await api.client.get("/api/system/hardware")
    assert response.status_code == 200, response.text
    assert response.json()["config_file"] is None
    assert response.json()["settings"]["backend"] == "simulator"


@pytest.fixture
def system(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    with running_helper(socket_dir, tmp_path) as running:
        yield running


@pytest.fixture
async def api(
    db: Database, system: RunningHelper, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[CabinetApi]:
    monkeypatch.setattr("reifeos.api.system.DEFAULT_CONFIG_PATH", system.config)
    async with open_api(db) as api:
        api.context.helper = system.client
        api.context.config_file = system.config
        api.context.hardware_settings = HardwareSettings(backend=HardwareBackend.RASPBERRY_PI)
        yield api


async def test_changes_the_parts_and_restarts(api: CabinetApi, system: RunningHelper) -> None:
    body = {"meat_probes": 2, "scales": 1, "sensor_address": 0x45}
    response = await api.client.put("/api/system/hardware", json=body)
    assert response.status_code == 202, response.text
    assert response.json() == {"restarting": True, "in_s": 1.0}
    assert system.helper.wait_idle()
    with system.config.open("rb") as file:
        section = tomllib.load(file)["hardware"]
    assert (section["meat_probes"], section["scales"], section["sensor_address"]) == (2, 1, 0x45)
    assert system.fake.ran("systemctl", "restart", "reifeos.service")
    events = await api.events("hardware_changed")
    assert "meat_probes, scales, sensor_address" in events[0].message
    change = await api.client.get("/api/system/hardware/change")
    assert change.json()["ok"] is True
    assert change.json()["keys"] == ["meat_probes", "scales", "sensor_address"]


async def test_nothing_to_change(api: CabinetApi, system: RunningHelper) -> None:
    response = await api.client.put("/api/system/hardware", json={"scales": 0})
    assert response.json() == {"restarting": False, "in_s": 0.0}
    assert (await api.client.get("/api/system/hardware/change")).json() is None
    assert not system.fake.ran("systemctl")


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"current_sensor": True, "meat_probes": 4}, "höchstens 3 Fleischfühler"),
        ({"external_sensor": True, "external_sensor_type": "mithermometer"}, "fehlt mithermometer"),
        ({"display": None}, "display braucht einen Wert"),
        ({"sensor_address": 0x50}, "passt nicht zu SHT3x"),
    ],
)
async def test_parts_that_do_not_fit(
    api: CabinetApi, system: RunningHelper, body: dict[str, object], reason: str
) -> None:
    response = await api.client.put("/api/system/hardware", json=body)
    assert response.status_code == 422, response.text
    assert reason in str(response.json()["detail"])
    assert not system.fake.ran("systemctl")


async def test_only_with_the_usual_file(api: CabinetApi, system: RunningHelper) -> None:
    api.context.config_file = system.config.with_name("anders.toml")
    response = await api.client.put("/api/system/hardware", json={"scales": 1})
    assert response.status_code == 409
    assert "anders.toml" in response.json()["detail"]


def written(system: RunningHelper) -> tuple[bool, str]:
    assert system.helper.wait_idle()
    with system.config.open("rb") as file:
        section = tomllib.load(file)["hardware"]
    return section.get("demo", False), section["backend"]


async def test_switches_the_demo_mode_on_and_off(api: CabinetApi, system: RunningHelper) -> None:
    config = system.config
    config.write_text(config.read_text().replace('"simulator"', '"raspberry_pi"', 1))
    assert (await api.client.get("/api/system")).json()["demo"] is False
    # it is off already
    response = await api.client.put("/api/system/demo", json={"enabled": False})
    assert response.json() == {"restarting": False, "in_s": 0.0}

    response = await api.client.put("/api/system/demo", json={"enabled": True})
    assert response.status_code == 202, response.text
    assert response.json() == {"restarting": True, "in_s": 1.0}
    assert written(system) == (True, "raspberry_pi")
    assert system.fake.ran("systemctl", "restart", "reifeos.service")
    change = (await api.client.get("/api/system/hardware/change")).json()
    assert (change["ok"], change["message_en"]) == (True, "The demo mode is on.")
    events = await api.events("demo_mode")
    assert events[0].message.startswith("Demo-Modus eingeschaltet")

    api.context.hardware_settings = HardwareSettings(
        backend=HardwareBackend.RASPBERRY_PI, demo=True
    )
    assert (await api.client.get("/api/system")).json()["demo"] is True
    response = await api.client.put("/api/system/demo", json={"enabled": False})
    assert response.json()["restarting"] is True
    assert written(system) == (False, "raspberry_pi")


async def test_from_a_configured_simulator_to_the_real_hardware(
    api: CabinetApi, system: RunningHelper
) -> None:
    api.context.hardware_settings = HardwareSettings()
    response = await api.client.put("/api/system/demo", json={"enabled": True})
    assert response.json()["restarting"] is False
    response = await api.client.put("/api/system/demo", json={"enabled": False})
    assert response.json()["restarting"] is True
    assert written(system) == (False, "raspberry_pi")
    events = await api.events("demo_mode")
    assert events[0].message.startswith("Auf echte Hardware umgeschaltet")


async def test_the_real_hardware_must_fit(api: CabinetApi, system: RunningHelper) -> None:
    api.context.hardware_settings = HardwareSettings(current_sensor=True, meat_probes=4)
    response = await api.client.put("/api/system/demo", json={"enabled": False})
    assert response.status_code == 422, response.text
    assert "höchstens 3 Fleischfühler" in response.json()["detail"]
    assert not system.fake.ran("systemctl")


async def test_what_the_demo_mode_does_not_allow(api: CabinetApi, system: RunningHelper) -> None:
    api.context.hardware_settings = HardwareSettings(demo=True)
    for method, path, body in (
        ("PUT", "/api/system/hardware", {"scales": 2}),
        ("GET", "/api/system/backup", None),
        ("POST", "/api/system/backup", None),
        ("GET", "/api/system/restore", None),
    ):
        response = await api.client.request(method, path, json=body)
        assert response.status_code == 409, (method, path, response.text)
        assert "Demo-Modus" in response.json()["detail"]
    assert not system.fake.ran("systemctl")
