# SPDX-License-Identifier: GPL-3.0-only
"""Changing the settings as JSON (``reifeos settings``, the API of step 3.2)."""

import sqlite3

import pytest

from reifeos.control import ClimateSettings, Mode, TimerSettings, edit
from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import MonitoringSettings
from reifeos.control.settings import DefrostSettings, FanTimerSettings, LightTimerSettings
from reifeos.db import Database, settings
from reifeos.db._common import JsonValue

CLIMATE = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=12, setpoint_humidity=78)
TIMERS = TimerSettings(
    circulation=FanTimerSettings(on_s=600, off_s=1200),
    exhaust=FanTimerSettings(on_s=300, off_s=3300),
    uv=LightTimerSettings(),
    light=LightTimerSettings(),
)


def test_merge_is_a_json_merge_patch() -> None:
    base: JsonValue = {"a": 1, "b": {"c": 2, "d": [1, 2]}, "e": 3}
    change: JsonValue = {"b": {"c": 5, "d": [9]}, "e": None, "f": {"g": None, "h": 1}}
    assert edit.merge(base, change) == {"a": 1, "b": {"c": 5, "d": [9]}, "f": {"h": 1}}
    assert edit.merge(base, [1]) == [1]
    assert edit.merge(3, {"x": 1}) == {"x": 1}
    assert base == {"a": 1, "b": {"c": 2, "d": [1, 2]}, "e": 3}  # unchanged


async def test_update_many_stores_all_or_nothing(db: Database) -> None:
    await db.write(lambda conn: control_settings.save_climate(conn, CLIMATE))
    changes: dict[str, JsonValue] = {
        "climate": {"setpoint_temperature": 14},
        "defrost": {"cycle_hours": 8},
    }
    changed = await db.write(lambda conn: edit.update_many(conn, changes, ts=7))
    assert [(c.key, c.before is None) for c in changed] == [("climate", False), ("defrost", True)]
    stored = await db.read(settings.get_all)
    assert stored["climate"]["setpoint_temperature"] == 14.0  # type: ignore[call-overload,index]
    assert DefrostSettings.model_validate(stored["defrost"]).cycle_hours == 8

    def invalid(conn: sqlite3.Connection) -> None:
        edit.update_many(conn, {"timers": {"exhaust": {"on_s": 1}}, "buzzer": {"x": 1}})

    with pytest.raises(edit.EditError, match=r"^buzzer\.x: "):
        await db.write(invalid)
    assert "timers" not in await db.read(settings.get_all)
    wrongs: list[tuple[dict[str, JsonValue], str]] = [
        ({}, "Keine Änderung"),
        ({"lights": {}}, "gibt es nicht"),
    ]
    for wrong, message in wrongs:
        with pytest.raises(edit.EditError, match=message):
            await db.write(lambda conn: edit.update_many(conn, wrong))  # noqa: B023


def test_change_texts() -> None:
    other = CLIMATE.model_copy(update={"setpoint_humidity": 80.0, "cooling_hysteresis": 2.0})
    before = {"climate": CLIMATE, "timers": TIMERS, "monitoring": MonitoringSettings()}
    after = {**before, "climate": other}
    assert (
        edit.changes_text(before, after)
        == "80 % (vorher 78 %); außerdem climate.cooling_hysteresis"
    )
    assert edit.changed_paths(before, after) == {
        "climate.cooling_hysteresis": {"from": CLIMATE.cooling_hysteresis, "to": 2.0},
        "climate.setpoint_humidity": {"from": 78.0, "to": 80.0},
    }
    assert edit.changes_text(before, before) == ""
    limits = MonitoringSettings(
        temperature_low=1,
        temperature_high=30,
        temperature_hysteresis=1,
        temperature_average_min=2,
        humidity_average_min=2,
        humidifier_check=True,
        humidifier_check_delay_min=1,
        humidifier_check_tolerance=1,
        shutdown_on_battery_low=True,
    )
    text = edit.changes_text(before, {**before, "monitoring": limits})
    assert text.startswith("monitoring.humidifier_check, ")
    assert text.endswith(" und 1 weitere")
    no_climate = {"climate": None, "timers": None}
    assert edit.changes_text(no_climate, {"climate": None, "timers": TIMERS}) == (
        "timers eingerichtet"
    )
