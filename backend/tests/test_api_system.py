# SPDX-License-Identifier: GPL-3.0-only
"""WLAN, hotspot, clock, restart and power off over the API (step 3.5)."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from apitest import CabinetApi, open_api
from helpertest import HOTSPOT_DEVICES, STATUS, TIMEDATE, RunningHelper, running_helper
from reifeos.db import Database
from reifeos.helper.client import HelperClient


@pytest.fixture
def system(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    with running_helper(socket_dir, tmp_path) as running:
        yield running


@pytest.fixture
async def api(db: Database, system: RunningHelper) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        api.context.helper = system.client
        yield api


async def test_network_status(api: CabinetApi) -> None:
    response = await api.client.get("/api/system/network")
    assert response.status_code == 200, response.text
    status = response.json()
    assert status["wifi"]["ssid"] == "Home"
    assert status["wifi"]["addresses"] == ["10.0.0.9/24"]
    assert status["hotspot"] == {
        "configured": True,
        "active": False,
        "ssid": "ReifeOS",
        "address": "10.42.0.1",
        "open": False,
        "clients": 0,
    }
    assert status["ethernet"] == [
        {"device": "eth0", "state": "connected", "addresses": ["10.0.0.9/24"]}
    ]
    assert [w["name"] for w in status["saved"]] == ["preconfigured"]


async def test_scan(api: CabinetApi) -> None:
    response = await api.client.post("/api/system/network/scan")
    assert response.status_code == 200, response.text
    assert [n["ssid"] for n in response.json()] == ["Home", "Werkstatt"]


async def test_connect_to_a_wlan(api: CabinetApi, system: RunningHelper) -> None:
    body = {"ssid": "Werkstatt", "password": "geheim123", "country": "DE"}
    response = await api.client.put("/api/system/network/wifi", json=body)
    assert response.status_code == 202, response.text
    assert response.json() == {"switching": True, "address": None}
    assert system.helper.wait_idle()
    assert system.fake.ran("nmcli", "--wait", "45", "connection", "up", "id", "reifeos-wlan")
    assert (system.connections / "reifeos-wlan.nmconnection").is_file()
    events = await api.events("network_changed")
    assert [e.message for e in events] == ["WLAN „Werkstatt“ gewählt (im Browser)."]
    status = (await api.client.get("/api/system/network")).json()
    assert status["last_change"]["message"] == "Verbunden mit „Werkstatt“."


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"ssid": "Werkstatt", "password": "kurz"}, "Das WLAN-Passwort braucht 8 bis 63 Zeichen."),
        ({"ssid": "", "password": "geheim123"}, "Ein WLAN-Name hat 1 bis 32 Bytes."),
        (
            {"ssid": "W", "password": "geheim123", "country": "XX"},
            "XX ist kein Ländercode nach ISO 3166.",
        ),
    ],
)
async def test_a_wrong_wlan_is_refused_before_the_helper(
    api: CabinetApi, system: RunningHelper, body: dict[str, str], detail: str
) -> None:
    calls = len(system.fake.calls)
    response = await api.client.put("/api/system/network/wifi", json=body)
    assert response.status_code == 422
    assert response.json()["detail"] == detail
    assert "geheim" not in response.text
    if "country" not in body:  # the list of countries may only be on the Pi
        assert len(system.fake.calls) == calls


async def test_forget_the_wlan_in_use(api: CabinetApi) -> None:
    response = await api.client.delete("/api/system/network/wifi/preconfigured")
    assert response.status_code == 409
    assert "gerade verbunden" in response.json()["detail"]


async def test_hotspot(api: CabinetApi, system: RunningHelper) -> None:
    body = {"ssid": "Reifeschrank", "password": "geheim123"}
    response = await api.client.put("/api/system/network/hotspot", json=body)
    assert response.status_code == 200, response.text
    assert response.json() == {"ssid": "Reifeschrank", "active": False}
    response = await api.client.post("/api/system/network/hotspot/start")
    assert response.status_code == 202
    assert response.json() == {"switching": True, "address": "10.42.0.1"}
    assert system.helper.wait_idle()
    system.fake.on(*STATUS, stdout=HOTSPOT_DEVICES)
    response = await api.client.post("/api/system/network/scan")
    assert response.status_code == 409
    system.fake.on("nmcli", "connection", "down")
    response = await api.client.post("/api/system/network/hotspot/stop")
    assert response.json() == {"switching": True, "address": None}
    assert system.helper.wait_idle()
    events = await api.events("network_changed")
    assert [e.message for e in events] == [
        "Hotspot „Reifeschrank“ eingerichtet (im Browser).",
        "Hotspot eingeschaltet (im Browser).",
        "Hotspot ausgeschaltet (im Browser).",
    ]


async def test_clock(api: CabinetApi, system: RunningHelper) -> None:
    response = await api.client.get("/api/system/time")
    assert response.status_code == 200
    assert response.json() == {
        "time": 1766400000,
        "timezone": "Europe/Berlin",
        "ntp": True,
        "synchronized": False,
    }
    response = await api.client.put("/api/system/time", json={"time": 1766403600})
    assert response.status_code == 200, response.text
    assert system.fake.ran("timedatectl", "set-time") == [
        ["timedatectl", "set-time", "@1766403600"]
    ]
    assert len(await api.events("clock_set")) == 1

    response = await api.client.put("/api/system/time", json={"time": 100})
    assert response.status_code == 422
    assert response.json()["detail"] == "Die Zeit muss zwischen 2024 und 2100 liegen."

    online = TIMEDATE.replace("NTPSynchronized=no", "NTPSynchronized=yes")
    system.fake.on("timedatectl", "show", stdout=online)
    response = await api.client.put("/api/system/time", json={"time": 1766403600})
    assert response.status_code == 409
    assert response.json()["detail"] == "Die Uhr wird schon über das Internet gestellt (NTP)."


async def test_time_zone(api: CabinetApi, system: RunningHelper) -> None:
    zones = (await api.client.get("/api/system/time/zones")).json()
    assert "Europe/Berlin" in zones
    assert "UTC" in zones
    response = await api.client.put("/api/system/time/zone", json={"zone": "Europe/Berlin"})
    # the service checks against the zones of the PC, the helper against its own list
    assert response.status_code == 200, response.text
    assert system.fake.ran("timedatectl", "set-timezone") == [
        ["timedatectl", "set-timezone", "Europe/Berlin"]
    ]
    response = await api.client.put("/api/system/time/zone", json={"zone": "Mars/Olympus"})
    assert response.status_code == 422


@pytest.mark.parametrize(("path", "command"), [("reboot", "reboot"), ("poweroff", "poweroff")])
async def test_restart_and_power_off(
    api: CabinetApi, system: RunningHelper, path: str, command: str
) -> None:
    response = await api.client.post(f"/api/system/{path}")
    assert response.status_code == 202
    assert response.json() == {"in_s": 2.0}
    assert system.helper.wait_idle()
    assert system.fake.ran("systemctl") == [["systemctl", command]]
    assert len(await api.events(f"system_{command}")) == 1


async def test_without_the_helper(api: CabinetApi, socket_dir: Path) -> None:
    api.context.helper = None
    response = await api.client.get("/api/system/network")
    assert response.status_code == 503
    assert response.json() == {
        "detail": "Der Systemhelfer ist in diesem Dienst nicht eingerichtet.",
        "detail_en": "The system helper is not set up in this service.",
    }
    api.context.helper = HelperClient(str(socket_dir / "missing.sock"))
    response = await api.client.post("/api/system/reboot")
    assert response.status_code == 503
    assert "läuft nicht" in response.json()["detail"]


async def test_log(api: CabinetApi, system: RunningHelper) -> None:
    system.fake.on("journalctl", stdout="21:30:00 reifeos[612]: Regelung gestartet\n")
    response = await api.client.get("/api/system/log", params={"lines": 20, "warnings": True})
    assert response.status_code == 200, response.text
    assert response.json() == {
        "unit": "reifeos",
        "lines": ["21:30:00 reifeos[612]: Regelung gestartet"],
        "truncated": False,
    }
    command = system.fake.ran("journalctl")[-1]
    assert command[2:5] == ["reifeos.service", "--lines", "20"]
    assert command[-2:] == ["--priority", "warning"]
    helper = await api.client.get("/api/system/log", params={"unit": "helper"})
    assert helper.json()["unit"] == "helper"
    assert system.fake.ran("journalctl")[-1][2] == "reifeos-helper.service"
    for params in ({"unit": "ssh"}, {"lines": 0}, {"lines": 501}):
        refused = await api.client.get("/api/system/log", params=params)
        assert refused.status_code == 422
