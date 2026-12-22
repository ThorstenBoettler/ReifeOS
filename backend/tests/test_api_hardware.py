# SPDX-License-Identifier: GPL-3.0-only
"""The hardware the service runs with, for the page "Hardware" (step 4.6)."""

from pathlib import Path

from apitest import open_api
from reifeos.config import HardwareSettings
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
