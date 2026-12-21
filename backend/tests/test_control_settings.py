# SPDX-License-Identifier: GPL-3.0-only
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from reifeos.control import (
    ClimateSettings,
    CompressorCheckSettings,
    DefrostSettings,
    Dehumidification,
    LightMode,
    Mode,
    TimerSettings,
)
from reifeos.control import settings as control_settings
from reifeos.control.alarms import BeepPattern
from reifeos.control.monitoring_settings import (
    DEFAULT_PATTERNS,
    BeepPatternSettings,
    BuzzerSettings,
    EventKind,
    MonitoringSettings,
    SwitchSettings,
)
from reifeos.control.settings import (
    FanTimerSettings,
    HumidityOffsets,
    LightTimerSettings,
    SettingsError,
    humidity_offsets_from_piager,
    settings_from_piager,
    timers_from_piager,
)
from reifeos.control.switch import SwitchAction, SwitchRule
from reifeos.db import Database, calibrations, settings
from reifeos.db._common import JsonValue
from reifeos.piager_import import import_piager

SAMPLE = Path(__file__).parent / "data" / "pi-ager-9caf293.sqlite3"

# Thorsten's cabinet, Pi-Ager 4.0.0: no parameter tables, no dehumidifier run-on time
PIAGER_400: dict[str, JsonValue] = {
    "modus": 0.0,
    "setpoint_temperature": 7.0,
    "setpoint_humidity": 75.0,
    "cooling_hysteresis": 1.0,
    "heating_hysteresis": 3.5,
    "cooling_hysteresis_offset": 0.5,
    "heating_hysteresis_offset": -0.5,
    "humidifier_hysteresis": 3.0,
    "dehumidifier_hysteresis": 5.0,
    "humidifier_hysteresis_offset": 0.0,
    "dehumidifier_hysteresis_offset": 1.0,
    "saturation_point": 93.0,
    "dehumidifier_modus": 1.0,
    "delay_humidify": 5.0,
    "dewpoint_check": 0.0,
    "humidity_check_hysteresis": 0.2,
    "delay_cooler": 60.0,
    "sensortype": 5.0,
    "secondsensortype": 14.0,
}


def test_defaults_are_those_of_pi_ager_413() -> None:
    p = ClimateSettings().parameters()
    assert (p.mode, p.setpoint_temperature, p.setpoint_humidity) == (4, 20.0, 80.0)
    # humidifier table at 20 °C: halfway between (18, 4, -2) and (22, 5, -2)
    assert (p.humidifier_delay_min, p.humidifier_hysteresis_offset) == (4, -2.0)
    assert (p.cooling_hysteresis_offset, p.heating_hysteresis_offset) == (0.5, -0.5)
    assert (p.dehumidifier_delay_min, p.dehumidifier_hysteresis_offset) == (0, 0.0)


def test_pi_ager_400_becomes_tables_with_one_row() -> None:
    climate = settings_from_piager({"piager.config": PIAGER_400})
    assert climate.mode == Mode.COOLING
    assert climate.dehumidification == Dehumidification.EXHAUST
    assert climate.humidity_check is False
    assert climate.humidifier_offsets == (
        HumidityOffsets(setpoint_temperature=7.0, delay_min=5.0, offset=0.0),
    )
    p = climate.parameters()
    assert (p.cooling_hysteresis_offset, p.heating_hysteresis_offset) == (0.5, -0.5)
    assert (p.humidifier_delay_min, p.humidifier_hysteresis_offset) == (5, 0.0)
    assert (p.dehumidifier_delay_min, p.dehumidifier_hysteresis_offset) == (0, 1.0)
    # one row applies to every setpoint, as the single values did in Pi-Ager
    other = climate.model_copy(update={"setpoint_temperature": 15.0}).parameters()
    assert other.humidifier_delay_min == 5


def test_pi_ager_tables_are_taken_over() -> None:
    values: dict[str, JsonValue] = {
        "piager.config": {**PIAGER_400, "setpoint_temperature": 12.0},
        "piager.humidifier_params": [
            {"id": 2, "setpoint_temp": 14.0, "delay_humidifier": 3.0, "offset_humidifier": -2.0},
            {"id": 1, "setpoint_temp": 10.0, "delay_humidifier": 0.0, "offset_humidifier": 2.0},
        ],
    }
    p = settings_from_piager(values).parameters()
    assert (p.humidifier_delay_min, p.humidifier_hysteresis_offset) == (1, 0.0)  # int(1.5)


def test_invalid_pi_ager_values_are_reported() -> None:
    with pytest.raises(SettingsError, match="mode"):
        settings_from_piager({"piager.config": {**PIAGER_400, "modus": 7.0}})
    with pytest.raises(SettingsError, match=r"piager\.config"):
        settings_from_piager({})
    bad_row: JsonValue = {"setpoint_temp": None, "delay_humidifier": 0, "offset_humidifier": 0}
    with pytest.raises(SettingsError, match="Zeile"):
        settings_from_piager({"piager.config": PIAGER_400, "piager.humidifier_params": [bad_row]})


def test_tables_must_be_sorted_and_filled() -> None:
    row = {"setpoint_temperature": 10.0, "delay_min": 0.0, "offset": 0.0}
    with pytest.raises(ValidationError, match="aufsteigend"):
        ClimateSettings.model_validate({"humidifier_offsets": [row, row]})
    with pytest.raises(ValidationError, match="mindestens eine Zeile"):
        ClimateSettings.model_validate({"temperature_offsets": []})
    with pytest.raises(ValidationError):
        ClimateSettings(setpoint_humidity=99)


def test_humidity_offsets_by_pi_ager_sensor_type() -> None:
    offsets: dict[str, JsonValue] = {"SHT3x": 1.5, "SHT3x-mod": 9.0, "MiThermometer": -2.0}
    values: dict[str, JsonValue] = {"piager.config": PIAGER_400, "piager.humidity_offset": offsets}
    assert humidity_offsets_from_piager(values) == {"climate": 1.5, "climate_external": -2.0}
    no_second = {**PIAGER_400, "secondsensortype": 0.0}
    values = {"piager.config": no_second, "piager.humidity_offset": offsets}
    assert humidity_offsets_from_piager(values) == {"climate": 1.5}
    assert humidity_offsets_from_piager({"piager.config": PIAGER_400}) == {}


@pytest.fixture
def piager(tmp_path: Path) -> Path:
    path = tmp_path / "pi-ager.sqlite3"
    shutil.copy(SAMPLE, path)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE humidity_offset SET AHT30 = 2.5")  # the sample has an AHT30
        conn.execute(
            "INSERT INTO config (key, value, last_change) VALUES ('setpoint_temperature', 14, 1)"
        )
    conn.close()
    return path


async def test_import_writes_reifeos_settings(db: Database, piager: Path) -> None:
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert "climate" in report.settings
    assert "climate" in report.calibrations
    stored = await db.read(lambda c: settings.get(c, "climate"))
    climate = ClimateSettings.model_validate(stored)
    assert len(climate.humidifier_offsets) == 6  # Pi-Ager 4.1.3 has the tables
    p = climate.parameters()
    assert (p.mode, p.setpoint_temperature) == (Mode.AUTOMATIC_DEHUMIDIFYING, 14.0)
    assert (p.humidifier_delay_min, p.humidifier_hysteresis_offset) == (3, -2.0)
    assert await db.read(lambda c: calibrations.get(c, "climate")) == {"humidity_offset": 2.5}

    setup = await db.read(control_settings.load)
    assert setup.climate == climate
    assert setup.source == "ReifeOS"
    assert setup.humidity_offsets == {"climate": 2.5}


async def test_import_with_unusable_settings_leaves_the_control_off(
    db: Database, piager: Path
) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute("INSERT INTO config (key, value, last_change) VALUES ('modus', 9, 2)")
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert any("Regelung nicht übernommen" in w for w in report.warnings)
    assert "climate" not in report.settings


async def test_load_maps_an_older_import(db: Database) -> None:
    """Databases imported before step 2.3 only have the piager.* keys."""
    values: dict[str, JsonValue] = {
        "piager.config": PIAGER_400,
        "piager.humidity_offset": {"SHT3x": -1.0},
    }
    await db.write(lambda c: settings.save(c, values))
    setup = await db.read(control_settings.load)
    assert setup.climate == settings_from_piager(values)
    assert setup.source == "Pi-Ager-Import"
    assert setup.humidity_offsets == {"climate": -1.0}

    # own settings and calibrations win
    own = ClimateSettings(mode=Mode.AUTOMATIC, setpoint_temperature=16)
    await db.write(lambda c: control_settings.save_climate(c, own))
    await db.write(lambda c: control_settings.save_humidity_offsets(c, {"climate": 0.0}))
    setup = await db.read(control_settings.load)
    assert (setup.climate, setup.source, setup.humidity_offsets) == (own, "ReifeOS", {})


async def test_load_without_or_with_broken_settings(db: Database) -> None:
    setup = await db.read(control_settings.load)
    assert setup.climate is None
    assert "noch keine Regelungseinstellungen" in setup.problem

    await db.write(lambda c: settings.save(c, {"climate": {"mode": 12}}))
    setup = await db.read(control_settings.load)
    assert setup.climate is None
    assert "ungültig" in setup.problem

    await db.write(lambda c: settings.delete(c, "climate"))
    bad: dict[str, JsonValue] = {"piager.config": {**PIAGER_400, "saturation_point": 50.0}}
    await db.write(lambda c: settings.save(c, bad))
    setup = await db.read(control_settings.load)
    assert setup.climate is None
    assert "saturation_point" in setup.problem


# --- timers (step 2.4) ----------------------------------------------------------------------

# Thorsten's cabinet: circulation fan always on, no exhaust timer, UV light "always on"
# but paused, light off
PIAGER_400_TIMERS: dict[str, JsonValue] = {
    "circulation_air_period": 0.0,
    "circulation_air_duration": 86400.0,
    "exhaust_air_period": 86400.0,
    "exhaust_air_duration": 0.0,
    "uv_modus": 1.0,
    "uv_duration": 86400.0,
    "uv_period": 0.0,
    "switch_on_uv_hour": 11.0,
    "switch_on_uv_minute": 30.0,
    "uv_check": 0.0,
    "light_modus": 1.0,
    "light_duration": 0.0,
    "light_period": 86400.0,
    "switch_on_light_hour": 12.0,
    "switch_on_light_minute": 30.0,
}


def test_timers_of_thorstens_cabinet() -> None:
    values: dict[str, JsonValue] = {
        "piager.config": PIAGER_400 | PIAGER_400_TIMERS,
        "piager.current_values": {"status_uv_manual": 0},
    }
    timers = timers_from_piager(values)
    assert timers.circulation == FanTimerSettings(on_s=86400, off_s=0)
    assert timers.exhaust == FanTimerSettings(on_s=0, off_s=86400)
    assert timers.uv == LightTimerSettings(
        mode=LightMode.INTERVAL, on_s=86400, off_s=0, switch_on_hour=11, switch_on_minute=30
    )
    assert timers.light.mode == LightMode.INTERVAL and timers.light.on_s == 0
    assert (timers.uv_enabled, timers.uv_circulation) == (False, False)
    p = timers.parameters()
    assert (p.circulation.on_s, p.light.switch_on_hour, p.uv_enabled) == (86400, 12, False)


def test_uv_light_stays_paused_without_its_switch_in_the_import() -> None:
    """Imports from before step 2.4 have no piager.current_values."""
    values: dict[str, JsonValue] = {"piager.config": PIAGER_400 | PIAGER_400_TIMERS}
    assert timers_from_piager(values).uv_enabled is False
    values["piager.current_values"] = {"status_uv_manual": 1.0}
    assert timers_from_piager(values).uv_enabled is True


def test_missing_timer_keys_keep_the_defaults() -> None:
    values: dict[str, JsonValue] = {
        "piager.config": {"uv_check": 1.0, "light_modus": 2.0},
        "piager.current_values": {"status_uv_manual": 1},
    }
    timers = timers_from_piager(values)
    assert timers == TimerSettings(
        uv_circulation=True, light=TimerSettings().light.model_copy(update={"mode": 2})
    )


def test_invalid_pi_ager_timers_are_reported() -> None:
    with pytest.raises(SettingsError, match=r"uv\.mode"):
        timers_from_piager({"piager.config": {"uv_modus": 5.0}})
    with pytest.raises(SettingsError, match=r"exhaust\.on_s"):
        timers_from_piager({"piager.config": {"exhaust_air_duration": -60.0}})
    with pytest.raises(ValidationError):
        LightTimerSettings(switch_on_hour=24)


async def test_import_of_a_new_pi_ager_gives_the_default_timers(db: Database, piager: Path) -> None:
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert {"timers", "piager.current_values"} <= set(report.settings)
    stored = await db.read(lambda c: settings.get(c, "piager.current_values"))
    assert stored == {"status_uv_manual": 1.0}
    setup = await db.read(control_settings.load)
    assert setup.timers == TimerSettings()
    assert setup.timers_problem == ""


async def test_import_with_unusable_timers_keeps_the_climate_control(
    db: Database, piager: Path
) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute("INSERT INTO config (key, value, last_change) VALUES ('light_modus', 7, 2)")
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert any("Zeitsteuerung nicht übernommen" in w for w in report.warnings)
    assert "timers" not in report.settings and "climate" in report.settings
    setup = await db.read(control_settings.load)
    assert setup.climate is not None and setup.timers is None
    assert "light.mode" in setup.timers_problem


async def test_load_timers_own_before_imported(db: Database) -> None:
    values: dict[str, JsonValue] = {"piager.config": PIAGER_400 | PIAGER_400_TIMERS}
    await db.write(lambda c: settings.save(c, values))
    setup = await db.read(control_settings.load)
    assert setup.timers == timers_from_piager(values)

    own = TimerSettings(exhaust=FanTimerSettings(on_s=60, off_s=120))
    await db.write(lambda c: control_settings.save_timers(c, own))
    assert (await db.read(control_settings.load)).timers == own

    await db.write(lambda c: settings.save(c, {"timers": {"exhaust": {"on_s": "lang"}}}))
    setup = await db.read(control_settings.load)
    assert setup.timers is None and setup.climate is not None
    assert "ungültig" in setup.timers_problem


async def test_no_timers_without_any_settings(db: Database) -> None:
    setup = await db.read(control_settings.load)
    assert (setup.timers, setup.timers_problem) == (None, "")


# --- compressor delay, defrosting, compressor check (step 2.5) ------------------------------

# Thorsten's cabinet: defrost every 6 h up to 11 °C, no current check (no current sensor)
PIAGER_DEFROST: dict[str, JsonValue] = {
    "active": 1,
    "temperature": 4.0,
    "cycle_hours": 6,
    "temp_limit": 8.0,
    "circulate_air": 1,
}
PIAGER_CURRENT_CHECK: dict[str, JsonValue] = {
    "current_check_active": 0,
    "current_threshold": 1.0,
    "repeat_event_cycle": 15,
}


def test_compressor_delay_defrost_and_check_of_thorstens_cabinet() -> None:
    values: dict[str, JsonValue] = {
        "piager.config": PIAGER_400,
        "piager.config_defrost": PIAGER_DEFROST,
        "piager.config_current_check": PIAGER_CURRENT_CHECK,
    }
    assert settings_from_piager(values).parameters().compressor_delay_s == 60
    defrost = control_settings.defrost_from_piager(values)
    assert defrost == DefrostSettings(
        active=True, temperature_offset=4.0, cycle_hours=6, temperature_limit=8.0
    )
    assert defrost.parameters().circulation is True
    check = control_settings.compressor_check_from_piager(values)
    assert check == CompressorCheckSettings(active=False, threshold_a=1.0, repeat_min=15)
    assert check.parameters().threshold_a == 1.0
    no_tables: dict[str, JsonValue] = {"piager.config": PIAGER_400}
    assert control_settings.defrost_from_piager(no_tables) is None
    assert control_settings.compressor_check_from_piager(no_tables) is None


def test_invalid_defrost_and_check_are_reported() -> None:
    bad_defrost: dict[str, JsonValue] = {
        "piager.config_defrost": PIAGER_DEFROST | {"cycle_hours": 0}
    }
    with pytest.raises(SettingsError, match="cycle_hours"):
        control_settings.defrost_from_piager(bad_defrost)
    bad_check: dict[str, JsonValue] = {
        "piager.config_current_check": PIAGER_CURRENT_CHECK | {"current_threshold": 0.0}
    }
    with pytest.raises(SettingsError, match="threshold_a"):
        control_settings.compressor_check_from_piager(bad_check)
    with pytest.raises(ValidationError):
        ClimateSettings(compressor_delay_s=-1)


async def test_import_writes_defrost_and_check(db: Database, piager: Path) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute(
            "INSERT INTO config (key, value, last_change) VALUES ('meat4_sensortype', 18, 2)"
        )
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert {"defrost", "compressor_check"} <= set(report.settings)
    assert any("Stromsensor" in w and "current_sensor = true" in w for w in report.warnings)
    setup = await db.read(control_settings.load)
    assert setup.defrost == DefrostSettings()  # the sample is a new Pi-Ager 4.1.3
    assert setup.compressor_check == CompressorCheckSettings()
    assert setup.climate is not None and setup.climate.compressor_delay_s == 60


async def test_import_with_unusable_defrost_keeps_the_rest(db: Database, piager: Path) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute("UPDATE config_defrost SET cycle_hours = 99")
        conn.execute("UPDATE config_current_check SET repeat_event_cycle = 0")
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert any("Abtauen nicht übernommen" in w for w in report.warnings)
    assert any("Kompressors nicht übernommen" in w for w in report.warnings)
    assert "defrost" not in report.settings and "climate" in report.settings
    setup = await db.read(control_settings.load)
    assert setup.defrost is None and "cycle_hours" in setup.defrost_problem
    assert setup.compressor_check is None and "repeat_min" in setup.compressor_check_problem


async def test_load_defrost_and_check_own_before_imported(db: Database) -> None:
    values: dict[str, JsonValue] = {
        "piager.config": PIAGER_400,
        "piager.config_defrost": PIAGER_DEFROST,
    }
    await db.write(lambda c: settings.save(c, values))
    setup = await db.read(control_settings.load)
    assert setup.defrost is not None and setup.defrost.cycle_hours == 6
    assert (setup.compressor_check, setup.compressor_check_problem) == (None, "")

    await db.write(lambda c: control_settings.save_defrost(c, DefrostSettings(active=False)))
    check = CompressorCheckSettings(threshold_a=0.5)
    await db.write(lambda c: control_settings.save_compressor_check(c, check))
    setup = await db.read(control_settings.load)
    assert setup.defrost == DefrostSettings(active=False)
    assert setup.compressor_check == check

    await db.write(lambda c: settings.save(c, {"defrost": {"cycle_hours": "oft"}}))
    setup = await db.read(control_settings.load)
    assert setup.defrost is None and "ungültig" in setup.defrost_problem


async def test_climate_stored_before_step_25_gets_the_imported_delay(db: Database) -> None:
    climate = ClimateSettings().model_dump(mode="json")
    del climate["compressor_delay_s"]
    config = PIAGER_400 | {"delay_cooler": 90.0}
    await db.write(lambda c: settings.save(c, {"climate": climate, "piager.config": config}))
    setup = await db.read(control_settings.load)
    assert setup.climate is not None and setup.climate.compressor_delay_s == 90
    await db.write(lambda c: settings.delete(c, "piager.config"))
    setup = await db.read(control_settings.load)
    assert setup.climate is not None and setup.climate.compressor_delay_s == 60  # default


# --- monitoring, switch and buzzer (step 2.7) -------------------------------------------

# Thorsten's cabinet: Pi-Ager's limits and means, no humidifier check, shutdown on a low
# UPS battery, a door switch for light and UV light, beeps for the UPS and power failures
PIAGER_MONITORING: dict[str, JsonValue] = {
    "internal_temperature_low_limit": 0.0,
    "internal_temperature_high_limit": 35.0,
    "internal_temperature_hysteresis": 3.0,
    "temp_avg_maxlen": 40.0,
    "hum_avg_maxlen": 40.0,
    "check_monitoring_humidifier": 0.0,
    "delay_monitoring_humidifier": 10.0,
    "tolerance_monitoring_humidifier": 10.0,
    "shutdown_on_batlow": 1.0,
    "switch_control_light": 1.0,
    "switch_control_uv_light": 1.0,
}
PIAGER_ALARMS: list[JsonValue] = [
    {"id": 1, "alarm": "short", "replication": 3, "sleep": 0.5, "high_time": 0.5, "low_time": 0.5},
    {"id": 2, "alarm": "long", "replication": 3, "sleep": 2.0, "high_time": 3.0, "low_time": 3.0},
]


def messenger_event(event: str, alarm: str = " ", active: int = 1) -> JsonValue:
    return {
        "event": event,
        "e-mail": 1,
        "pushover": 1,
        "telegram": 0,
        "alarm": alarm,
        "event_text": "",
        "active": active,
    }


PIAGER_EVENTS_THORSTEN: list[JsonValue] = [
    messenger_event("Pi-Ager_started"),
    messenger_event("ups_bat_low", "short"),
    messenger_event("powerfail", "short"),
    messenger_event("switch_on", "long", active=0),  # not active: no beep
    messenger_event("humidifier_failure"),
    messenger_event("Mi_Sensor_failed", "long"),  # no counterpart (yet)
]


def thorstens_monitoring() -> dict[str, JsonValue]:
    return {
        "piager.config": PIAGER_400 | PIAGER_MONITORING,
        "piager.config_alarm": PIAGER_ALARMS,
        "piager.config_messenger_event": PIAGER_EVENTS_THORSTEN,
    }


def test_monitoring_switch_and_buzzer_of_thorstens_cabinet() -> None:
    values = thorstens_monitoring()
    monitoring = control_settings.monitoring_from_piager(values)
    assert monitoring == MonitoringSettings(shutdown_on_battery_low=True)
    p = monitoring.parameters()
    assert (p.limits.low, p.limits.high, p.limits.hysteresis) == (0.0, 35.0, 3.0)
    assert (p.temperature_average_min, p.humidity_average_min) == (40, 40)
    assert not p.humidifier.active and p.humidifier.delay_s == 600
    assert p.shutdown_on_battery_low

    switch = control_settings.switch_from_piager(values)
    assert switch == SwitchSettings(light=SwitchAction.OPEN, uv=SwitchAction.OPEN)
    assert switch.rule() == SwitchRule(SwitchAction.OPEN, SwitchAction.OPEN)

    buzzer = control_settings.buzzer_from_piager(values)
    assert buzzer is not None
    assert buzzer.events == {
        EventKind.UPS_BATTERY_LOW: "short",
        EventKind.POWER_FAILED: "short",
    }
    assert buzzer.patterns == DEFAULT_PATTERNS
    patterns = buzzer.beep_patterns()
    assert patterns == {
        "ups_battery_low": BeepPattern(3, 0.5, 0.5, 0.5),
        "power_failed": BeepPattern(3, 0.5, 0.5, 0.5),
    }


def test_monitoring_of_a_new_pi_ager_and_of_older_versions() -> None:
    assert control_settings.monitoring_from_piager({"piager.config": PIAGER_400}) == (
        MonitoringSettings()
    )  # Pi-Ager 4.0 without the keys: the defaults, which are Pi-Ager's
    assert control_settings.switch_from_piager({"piager.config": PIAGER_400}) == SwitchSettings()
    assert control_settings.buzzer_from_piager({"piager.config": PIAGER_400}) is None
    values: dict[str, JsonValue] = {
        "piager.config": PIAGER_400
        | {"switch_control_light": 2.0, "check_monitoring_humidifier": 1.0},
        "piager.config_messenger_event": [messenger_event("Defrost_started", "long")],
    }
    assert control_settings.monitoring_from_piager(values).humidifier_check
    assert control_settings.switch_from_piager(values).light is SwitchAction.CLOSED
    buzzer = control_settings.buzzer_from_piager(values)
    assert buzzer is not None and buzzer.events == {EventKind.DEFROST_STARTED: "long"}


@pytest.mark.parametrize(
    ("values", "function", "message"),
    [
        (
            {"piager.config": PIAGER_MONITORING | {"internal_temperature_low_limit": 40.0}},
            control_settings.monitoring_from_piager,
            "temperature_low muss kleiner",
        ),
        (
            {"piager.config": PIAGER_MONITORING | {"temp_avg_maxlen": 0.0}},
            control_settings.monitoring_from_piager,
            "temperature_average_min",
        ),
        (
            {"piager.config": PIAGER_MONITORING | {"switch_control_uv_light": 3.0}},
            control_settings.switch_from_piager,
            "uv: Pi-Ager kennt nur 0, 1 und 2, nicht 3",
        ),
        (
            {"piager.config_messenger_event": [messenger_event("powerfail", "beep")]},
            control_settings.buzzer_from_piager,
            "beep",
        ),
        (
            {
                "piager.config_alarm": [
                    {"alarm": "x", "replication": 0, "sleep": 1, "high_time": 1, "low_time": 1}
                ]
            },
            control_settings.buzzer_from_piager,
            "Tonfolge x",
        ),
        (
            {"piager.config_alarm": [{"alarm": "x", "replication": 1}]},
            control_settings.buzzer_from_piager,
            "Tonfolge ohne Zahlen",
        ),
    ],
)
def test_invalid_monitoring_switch_and_buzzer_are_reported(
    values: dict[str, JsonValue],
    function: Callable[[dict[str, JsonValue]], object],
    message: str,
) -> None:
    with pytest.raises(SettingsError, match=message):
        function(values)


async def test_import_writes_monitoring_switch_and_buzzer(db: Database, piager: Path) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute("UPDATE config SET value = 1 WHERE key = 'shutdown_on_batlow'")
        conn.execute("UPDATE config SET value = 2 WHERE key = 'switch_control_light'")
        conn.execute(
            "UPDATE config_messenger_event SET alarm = 'long', active = 1 WHERE event = 'powerfail'"
        )
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert {"monitoring", "switch", "buzzer"} <= set(report.settings)
    setup = await db.read(control_settings.load)
    assert setup.monitoring == MonitoringSettings(shutdown_on_battery_low=True)
    assert setup.switch == SwitchSettings(light=SwitchAction.CLOSED)
    assert setup.buzzer is not None
    assert setup.buzzer.events == {EventKind.POWER_FAILED: "long"}
    assert setup.buzzer.patterns == DEFAULT_PATTERNS  # the sample has Pi-Ager's sequences


async def test_import_with_unusable_monitoring_keeps_the_rest(db: Database, piager: Path) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute("UPDATE config SET value = 50 WHERE key = 'internal_temperature_low_limit'")
        conn.execute("UPDATE config SET value = 7 WHERE key = 'switch_control_uv_light'")
        conn.execute("UPDATE config_alarm SET replication = 0")
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert any("Überwachung nicht übernommen" in w for w in report.warnings)
    assert any("Schalter nicht übernommen" in w for w in report.warnings)
    assert any("Summer nicht übernommen" in w for w in report.warnings)
    assert "climate" in report.settings
    assert not {"monitoring", "switch", "buzzer"} & set(report.settings)
    setup = await db.read(control_settings.load)
    assert setup.monitoring is None and "temperature_low muss kleiner" in setup.monitoring_problem
    assert setup.switch is None and "nicht 7" in setup.switch_problem
    assert setup.buzzer is None and "Tonfolge" in setup.buzzer_problem


async def test_load_monitoring_switch_and_buzzer_own_before_imported(db: Database) -> None:
    setup = await db.read(control_settings.load)
    assert (setup.monitoring, setup.switch, setup.buzzer) == (None, None, None)
    assert not (setup.monitoring_problem or setup.switch_problem or setup.buzzer_problem)

    await db.write(lambda c: settings.save(c, thorstens_monitoring()))
    setup = await db.read(control_settings.load)
    assert setup.monitoring is not None and setup.monitoring.shutdown_on_battery_low
    assert setup.switch is not None and setup.switch.uv is SwitchAction.OPEN
    assert setup.buzzer is not None and EventKind.POWER_FAILED in setup.buzzer.events

    own = MonitoringSettings(temperature_high=20.0)
    await db.write(lambda c: control_settings.save_model(c, "monitoring", own))
    await db.write(lambda c: control_settings.save_model(c, "switch", SwitchSettings()))
    await db.write(lambda c: control_settings.save_model(c, "buzzer", BuzzerSettings()))
    setup = await db.read(control_settings.load)
    assert (setup.monitoring, setup.switch, setup.buzzer) == (
        own,
        SwitchSettings(),
        BuzzerSettings(),
    )

    await db.write(lambda c: settings.save(c, {"buzzer": {"events": {"power_failed": "tröt"}}}))
    setup = await db.read(control_settings.load)
    assert setup.buzzer is None and "ungültig" in setup.buzzer_problem


def test_monitoring_settings_are_checked() -> None:
    with pytest.raises(ValidationError, match="temperature_low muss kleiner"):
        MonitoringSettings(temperature_low=10, temperature_high=10)
    with pytest.raises(ValidationError):
        MonitoringSettings(humidifier_check_delay_min=-1)
    with pytest.raises(ValidationError, match="tröt"):
        BuzzerSettings(events={EventKind.POWER_FAILED: "tröt"})
    with pytest.raises(ValidationError):
        BuzzerSettings.model_validate({"events": {"weltuntergang": "short"}})
    own = BuzzerSettings(
        patterns={"tick": BeepPatternSettings(repeat=1, on_s=0.1, off_s=0.0, pause_s=0.0)},
        events={EventKind.SAFE_STATE_ENTERED: "tick"},
    )
    assert own.beep_patterns() == {"safe_state_entered": BeepPattern(1, 0.1, 0.0, 0.0)}
