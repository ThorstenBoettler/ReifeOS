# SPDX-License-Identifier: GPL-3.0-only
"""Step 3.2: reading and changing the settings through the API."""

import dataclasses
import sqlite3
from collections.abc import AsyncIterator

import pytest

from apitest import CLIMATE, TIMERS, CabinetApi, open_api, simulated_hardware
from reifeos.api.common import DATABASE_FAILED
from reifeos.control import ClimateSettings, Mode, TimerSettings
from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import (
    BuzzerSettings,
    MiThermometerSettings,
    SwitchSettings,
)
from reifeos.control.switch import SwitchAction
from reifeos.db import Database, program_runs, programs
from reifeos.db import settings as settings_db
from reifeos.db.programs import Phase
from reifeos.hardware import InputReading, Relay
from reifeos.hardware.mithermometer import MiThermometer


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


def climate_of(api: CabinetApi) -> ClimateSettings | None:
    return api.cabinet.strategy.settings


async def stored(api: CabinetApi) -> control_settings.ControlSetup:
    return await api.db.read(control_settings.load)


async def test_all_settings_as_they_apply(api: CabinetApi) -> None:
    body = (await api.client.get("/api/settings")).json()
    values = body["values"]
    assert set(values) == {
        "climate",
        "timers",
        "defrost",
        "compressor_check",
        "monitoring",
        "mithermometer",
        "switch",
        "buzzer",
        "notifications",
        "system",
    }
    assert ClimateSettings.model_validate(values["climate"]) == CLIMATE
    assert TimerSettings.model_validate(values["timers"]) == TIMERS
    assert values["defrost"] is None
    assert values["monitoring"]["temperature_high"] == 35.0  # the defaults apply
    assert values["mithermometer"] == {"warn_after_min": 2}  # as in Pi-Ager
    assert values["switch"] == {"light": "none", "uv": "none"}
    assert values["notifications"] == {"events": {}}  # no event goes to people
    assert values["system"] == {"language": "de"}
    assert body["source"] == "ReifeOS"
    assert body["problems"] == body["problems_en"] == []
    assert body["program"] is None


async def test_without_climate_settings_the_problem_is_named(db: Database) -> None:
    async with open_api(db, climate=None, timers=None) as api:
        body = (await api.client.get("/api/settings")).json()
    assert body["values"]["climate"] is None
    assert body["values"]["timers"] is None
    assert body["source"] == ""
    assert body["problems"][0].startswith("Es gibt noch keine Regelungseinstellungen")


async def test_a_change_is_stored_used_and_reported(api: CabinetApi) -> None:
    response = await api.client.patch(
        "/api/settings", json={"climate": {"setpoint_temperature": 14}}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["values"]["climate"]["setpoint_temperature"] == 14.0
    assert body["values"]["climate"]["setpoint_humidity"] == 78.0  # the rest stays
    assert body["changed"] == "14,0 °C (vorher 12,0 °C)"
    setup = await stored(api)
    assert setup.climate is not None and setup.climate.setpoint_temperature == 14.0
    assert api.cabinet.strategy.settings == setup.climate  # the control uses it now
    assert api.cabinet.strategy.parameters is not None
    assert api.cabinet.strategy.parameters.setpoint_temperature == 14.0
    [event] = await api.events("settings_changed")
    assert event.message == "Im Browser geändert: 14,0 °C (vorher 12,0 °C)"
    assert event.data == {
        "source": "api",
        "keys": ["climate"],
        "changes": {"climate.setpoint_temperature": {"from": 12.0, "to": 14.0}},
    }


async def test_several_settings_in_one_change(api: CabinetApi) -> None:
    change = {
        "climate": {"mode": 0},
        "timers": {"exhaust": {"on_s": 900}},
        "defrost": {"cycle_hours": 8},
        "compressor_check": {"threshold_a": 2.5},
    }
    body = (await api.client.patch("/api/settings", json=change)).json()
    assert "Kühlen (vorher Kühlen mit Befeuchtung)" in body["changed"]
    assert "Abluft 15 min an, 55 min Pause" in body["changed"]
    assert body["changed"].endswith(
        "; außerdem defrost eingerichtet, compressor_check eingerichtet"
    )
    setup = await stored(api)
    strategy = api.cabinet.strategy
    assert setup.climate is not None and setup.climate.mode is Mode.COOLING
    assert setup.timers is not None and setup.timers.exhaust.on_s == 900
    assert setup.defrost is not None and setup.defrost.cycle_hours == 8
    assert setup.compressor_check is not None and setup.compressor_check.threshold_a == 2.5
    assert (strategy.settings, strategy.timers) == (setup.climate, setup.timers)
    assert (strategy.defrost, strategy.compressor_check) == (setup.defrost, setup.compressor_check)
    assert strategy.defrost_parameters.cycle_hours == 8
    [event] = await api.events("settings_changed")
    assert event.data["keys"] == ["climate", "timers", "defrost", "compressor_check"]


async def test_monitoring_switch_and_buzzer_apply_at_once(api: CabinetApi) -> None:
    change = {
        "monitoring": {"temperature_high": 20, "temperature_average_min": 5},
        "switch": {"light": "closed"},
        "buzzer": {"events": {"sensor_failed": "long"}},
    }
    response = await api.client.patch("/api/settings", json=change)
    assert response.status_code == 200, response.text
    monitor = api.cabinet.monitor
    assert monitor.parameters.limits.high == 20
    assert monitor.temperature._values.maxlen == 5
    assert api.cabinet.alarms is not None
    assert set(api.cabinet.alarms.patterns) == {"sensor_failed"}
    core = api.cabinet.core
    core.status.inputs = InputReading(switch_closed=True)
    await core.measure_once()
    await core.control_once()
    assert core.status.relays[Relay.LIGHT] is True  # the switch now turns on the light
    setup = await stored(api)
    assert setup.switch == SwitchSettings(light=SwitchAction.CLOSED)
    assert setup.buzzer is not None and setup.buzzer.events == {"sensor_failed": "long"}


async def test_the_warning_of_the_mithermometer_applies_at_once(db: Database) -> None:
    thermometer = MiThermometer("A4:C1:38:80:0B:F3")
    hardware = dataclasses.replace(simulated_hardware(), climate_external=thermometer)
    async with open_api(db, hardware=hardware) as api:
        assert thermometer.warn_after_s == 120
        change = {"mithermometer": {"warn_after_min": 30}}
        response = await api.client.patch("/api/settings", json=change)
        assert response.status_code == 200, response.text
        assert response.json()["values"]["mithermometer"] == {"warn_after_min": 30}
        assert thermometer.warn_after_s == 1800
        setup = await stored(api)
        assert setup.mithermometer == MiThermometerSettings(warn_after_min=30)
        for minutes in (0, 1441, 2.5):
            invalid = {"mithermometer": {"warn_after_min": minutes}}
            refused = await api.client.patch("/api/settings", json=invalid)
            assert refused.status_code == 422
            assert "mithermometer.warn_after_min" in refused.json()["detail"]
        assert thermometer.warn_after_s == 1800

        async with api.login_as("user") as user:
            change = {"mithermometer": {"warn_after_min": 5}}
            assert (await user.patch("/api/settings", json=change)).status_code == 403
        assert thermometer.warn_after_s == 1800


async def test_null_removes_a_value_and_its_default_applies(api: CabinetApi) -> None:
    await api.client.patch("/api/settings", json={"buzzer": {"events": {"sensor_failed": "long"}}})
    response = await api.client.patch(
        "/api/settings", json={"buzzer": {"events": {"sensor_failed": None}}}
    )
    assert response.json()["values"]["buzzer"]["events"] == {}
    assert (await stored(api)).buzzer == BuzzerSettings()


async def test_an_invalid_value_changes_nothing(api: CabinetApi) -> None:
    change = {"climate": {"setpoint_temperature": 15}, "timers": {"light": {"mode": 9}}}
    response = await api.client.patch("/api/settings", json=change)
    assert response.status_code == 422
    assert response.json()["detail"].startswith("timers.light.mode: ")
    setup = await stored(api)
    assert setup.climate == CLIMATE  # the valid climate was not stored either
    assert setup.timers == TIMERS
    assert api.cabinet.strategy.settings == CLIMATE
    assert await api.events("settings_changed") == []


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({}, "Keine Änderung angegeben."),
        ({"climate": {"setpoint_humidity": 120}}, "climate.setpoint_humidity: "),
        ({"climate": {"unknown": 1}}, "climate.unknown: "),
    ],
)
async def test_what_is_refused(api: CabinetApi, change: dict[str, object], detail: str) -> None:
    response = await api.client.patch("/api/settings", json=change)
    assert response.status_code == 422
    assert response.json()["detail"].startswith(detail)


async def test_the_request_must_name_known_settings(api: CabinetApi) -> None:
    changes: list[object] = [{"climat": {}}, {"climate": 5}, [1]]
    for change in changes:
        response = await api.client.patch("/api/settings", json=change)
        assert response.status_code == 422, change
    assert await api.events("settings_changed") == []


async def test_if_the_database_fails_the_caller_learns_it_and_nothing_applies(
    api: CabinetApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(settings_db, "save", broken)
    response = await api.client.patch(
        "/api/settings", json={"climate": {"setpoint_temperature": 3}}
    )
    assert response.status_code == 500
    assert response.json()["detail"] == f"{DATABASE_FAILED}: disk I/O error"
    monkeypatch.undo()
    assert (await stored(api)).climate == CLIMATE
    assert api.cabinet.strategy.settings == CLIMATE
    assert await api.events("settings_changed") == []


async def test_saving_the_same_values(api: CabinetApi) -> None:
    body = (await api.client.patch("/api/settings", json={"climate": {"mode": 1}})).json()
    assert body["changed"] == ""
    [event] = await api.events("settings_changed")
    assert event.message == "Im Browser gespeichert, ohne Änderung."


async def test_the_first_climate_settings_start_the_control(db: Database) -> None:
    async with open_api(db, climate=None, timers=None) as api:
        assert climate_of(api) is None
        change = {"climate": {"mode": 0, "setpoint_temperature": 10, "setpoint_humidity": 70}}
        body = (await api.client.patch("/api/settings", json=change)).json()
        assert body["changed"] == "Regelung eingerichtet mit Kühlen, 10,0 °C, 70 %"
        assert body["source"] == "ReifeOS"
        assert body["problems"] == []
        assert climate_of(api) is not None
        await api.cabinet.core.measure_once()
        await api.cabinet.core.control_once()  # decides with the new settings


async def test_while_a_program_runs_the_note_says_what_it_changes(api: CabinetApi) -> None:
    def start(conn: sqlite3.Connection) -> None:
        program = programs.get(conn, programs.create(conn, "Salami", [Phase(24, 1, 14.0)]))
        assert program is not None
        program_runs.start(conn, program)

    await api.db.write(start)
    body = (
        await api.client.patch("/api/settings", json={"climate": {"setpoint_humidity": 80}})
    ).json()
    assert body["program"] is not None
    assert "Reifeprogramm „Salami“" in body["program"]
    assert body["values"]["climate"]["setpoint_humidity"] == 80.0


async def test_also_in_the_running_phase(api: CabinetApi) -> None:
    """Step 4.5: "Auch in Phase X des Programms speichern"."""

    def start(conn: sqlite3.Connection) -> int:
        program_id = programs.create(
            conn, "Salami", [Phase(24, 1, 18.0, 90.0), Phase(72, temperature=14.0)]
        )
        program = programs.get(conn, program_id)
        assert program is not None
        program_runs.start(conn, program, phase=2)
        return program_id

    program_id = await api.db.write(start)
    runner = api.cabinet.program
    assert runner is not None
    await runner.step()
    runner._wake.clear()

    response = await api.client.patch(
        "/api/settings",
        json={
            "climate": {"setpoint_temperature": 13.5, "setpoint_humidity": 82},
            "timers": {"exhaust": {"on_s": 600}},
            "program_phase": True,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["values"]["climate"]["setpoint_temperature"] == 13.5
    assert runner._wake.is_set()
    run = await api.db.read(program_runs.running)
    program = await api.db.read(lambda conn: programs.get(conn, program_id))
    assert run is not None and program is not None
    for phases in (run.phases, program.phases):
        assert phases[0] == Phase(24, 1, 18.0, 90.0)  # only the running phase
        assert phases[1] == Phase(72, temperature=13.5, humidity=82.0, exhaust_duration_s=600)
    (changed,) = await api.events("settings_changed")
    assert changed.message.endswith("55 min Pause). Auch in Phase 2 von „Salami“ gespeichert.")
    # the runner takes the new phases without changing anything again
    await runner.step()
    assert await api.events("program_changed") == []
    settings = runner.strategy.settings
    assert settings is not None and settings.setpoint_temperature == 13.5


async def test_also_in_the_phase_needs_a_running_program(api: CabinetApi) -> None:
    response = await api.client.patch(
        "/api/settings", json={"climate": {"setpoint_temperature": 13.5}, "program_phase": True}
    )
    assert response.status_code == 422
    assert response.json()["detail"].startswith("Es läuft kein Reifeprogramm")
    assert climate_of(api) == CLIMATE


async def test_a_phase_takes_at_most_60_degrees(api: CabinetApi) -> None:
    def start(conn: sqlite3.Connection) -> None:
        program_id = programs.create(conn, "Salami", [Phase(24, 1, 18.0, 90.0)])
        program = programs.get(conn, program_id)
        assert program is not None
        program_runs.start(conn, program)

    await api.db.write(start)
    response = await api.client.patch(
        "/api/settings", json={"climate": {"setpoint_temperature": 65}, "program_phase": True}
    )
    assert response.status_code == 422
    assert response.json()["detail"].startswith("In einer Phase gehen höchstens 60 °C.")
    assert climate_of(api) == CLIMATE
