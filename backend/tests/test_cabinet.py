# SPDX-License-Identifier: GPL-3.0-only
"""What the display sees of the service and what it may change (step 2.10)."""

import asyncio
import sqlite3
from collections.abc import Sequence
from typing import Any

import pytest

from reifeos.cabinet import Cabinet, rounded
from reifeos.config import CoreSettings
from reifeos.control import ClimateSettings, ClimateStrategy, Mode, operation
from reifeos.control import settings as control_settings
from reifeos.control.climate import absolute_humidity, absolute_humidity_exact
from reifeos.control.monitoring import Monitor
from reifeos.control.monitoring_settings import MonitoringSettings
from reifeos.control.program_runner import ProgramRunner
from reifeos.core import Core, Supervisor
from reifeos.db import Database, history, program_runs, programs, settings
from reifeos.db.programs import Phase
from reifeos.hardware import ClimateReading, DisplayOptions, DisplayProgram, Relay
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware

FAST = CoreSettings(measure_interval_s=0.01, store_interval_s=0.02, sensor_timeout_s=0.05)
CLIMATE = ClimateSettings(
    mode=Mode.COOLING_HUMIDIFYING, setpoint_temperature=12, setpoint_humidity=78
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def make_cabinet(
    db: Database, climate: ClimateSettings | None = CLIMATE, *, running: bool = True
) -> Cabinet:
    clock = Clock()
    hardware = build_simulated_hardware(
        SimulatedCabinet(meat_probe_count=2, scale_count=1), display=False, camera=False
    )
    strategy = ClimateStrategy(climate, clock=clock)
    monitor = Monitor(MonitoringSettings().parameters(), strategy, clock=clock)
    supervisor = Supervisor(on_crash=None, min_backoff_s=0.01)
    core = Core(FAST, hardware, db, strategy, supervisor, monitor=monitor, running=running)
    return Cabinet(core, strategy, monitor, db, external_sensor=True, watch_interval_s=0.01)


def running(cabinet: Cabinet) -> bool:
    return cabinet.core.status.running


async def events(db: Database) -> list[history.Event]:
    return list(reversed(await db.read(lambda c: history.events(c, limit=100))))


async def start_program(
    db: Database, phases: Sequence[Phase] = (Phase(24, 1, 14.0, 85.0),)
) -> None:
    def write(conn: sqlite3.Connection) -> None:
        program_id = programs.create(conn, "Salami", list(phases))
        program = programs.get(conn, program_id)
        assert program is not None
        program_runs.start(conn, program)

    await db.write(write)


# --- values ---------------------------------------------------------------------------------


def test_rounded_like_piager() -> None:
    assert rounded(12.345) == 12.35
    assert rounded(12.344) == 12.34
    assert rounded(-1.234) == -1.22  # int() cuts towards zero, as in Pi-Ager


async def test_display_values_are_the_means(db: Database) -> None:
    cabinet = make_cabinet(db)
    status = cabinet.core.status
    assert cabinet.display_values().temperature is None  # nothing measured yet

    status.climate = ClimateReading(12.0, 80.0)
    cabinet.monitor.check(status)
    status.climate = ClimateReading(13.0, 77.0)
    cabinet.monitor._next_sample = None  # the next sample right away
    cabinet.monitor.check(status)
    status.climate_external = ClimateReading(4.0, 90.0)
    status.meat = (11.5, None)
    status.weights = (1234.5,)
    status.relays = {**status.relays, Relay.COOLING: True}
    values = cabinet.display_values()
    assert (values.temperature, values.humidity) == (12.5, 78.5)  # the means, not 13 and 77
    assert values.humidity_abs == rounded(absolute_humidity_exact(12.5, 78.5)) == 8.63
    assert (values.temperature_setpoint, values.humidity_setpoint, values.mode) == (12, 78, 1)
    assert values.external_sensor
    assert (values.temperature_external, values.humidity_external) == (4.0, 90.0)
    assert values.humidity_abs_external == absolute_humidity(4.0, 90.0)
    assert values.meat == (11.5, None)
    assert values.weights == (1234.5,)
    assert values.relays[Relay.COOLING] and not values.relays[Relay.HEATING]
    assert values.running

    status.climate = None  # the sensor failed: no means shown, though the monitor has some
    assert cabinet.display_values().temperature is None
    assert cabinet.display_values().humidity_abs is None


async def test_display_values_without_settings(db: Database) -> None:
    values = make_cabinet(db, None).display_values()
    assert (values.temperature_setpoint, values.humidity_setpoint, values.mode) == (None,) * 3
    assert values.humidity_abs_external is None


async def test_display_shows_the_program_and_its_day(db: Database) -> None:
    cabinet = make_cabinet(db)
    clock = Clock()
    runner = cabinet.program = ProgramRunner(db, cabinet.strategy, clock=clock)
    assert cabinet.display_values().program is None
    await start_program(db, [Phase(36, 1, 14.0, 85.0), Phase(60, 1, 12.0, 80.0)])
    await runner.step()
    assert cabinet.display_values().program == DisplayProgram("Salami", 1, 4)
    clock.now = 24 * 3600
    await runner.step()
    assert cabinet.display_values().program == DisplayProgram("Salami", 2, 4)
    clock.now = 36 * 3600
    await runner.step()  # the second phase begins in the middle of day 2
    assert cabinet.display_values().program == DisplayProgram("Salami", 2, 4)
    clock.now = 48 * 3600
    await runner.step()
    assert cabinet.display_values().program == DisplayProgram("Salami", 3, 4)


async def test_display_shows_what_needs_attention(db: Database) -> None:
    cabinet = make_cabinet(db)
    status, limits = cabinet.core.status, cabinet.monitor.limits

    def problem() -> tuple[str, str]:
        found = cabinet.display_values().problem
        return ("", "") if found is None else (found.kind, found.text)

    assert problem() == ("", "")
    cabinet.monitor.power_failed = True
    assert problem()[0] == "power_failed"
    limits.high_reached = True
    status.climate = ClimateReading(36.04, 80.0)
    cabinet.monitor.check(status)
    limits.high_reached = True
    assert problem() == (
        "temperature_high",
        "Im Mittel 36,0\u00a0°C. Die Grenze liegt bei 35,0\u00a0°C.",
    )
    limits.high_reached, limits.low_reached = False, True
    assert problem()[0] == "temperature_low"
    status.running = False  # stopped on purpose: the limits do not count
    assert problem()[0] == "power_failed"
    status.safe_state_reasons.add("climate_sensor")
    assert problem()[0] == "climate_sensor_failed"


async def test_display_options_are_stored(db: Database) -> None:
    cabinet = make_cabinet(db)
    assert await cabinet.display_options() == DisplayOptions(60)
    await cabinet.save_display_options(DisplayOptions(0))
    assert await cabinet.display_options() == DisplayOptions(0)
    for stored, expected in (
        ({"dark_after_s": -5}, DisplayOptions(0)),
        ({"dark_after_s": "bald"}, DisplayOptions(60)),
        ({"dark_after_s": True}, DisplayOptions(60)),
        ({"brightness": 75, "dark_after_s": 300}, DisplayOptions(300)),
        ("hell", DisplayOptions()),
    ):
        await db.write(lambda conn, value=stored: settings.save(conn, {"display": value}))  # type: ignore[misc]
        assert await cabinet.display_options() == expected


async def test_the_light_button_shows_in_the_values(db: Database) -> None:
    cabinet = make_cabinet(db)
    await cabinet.set_light(True)
    assert cabinet.display_values().light
    await cabinet.set_light(False)
    assert not cabinet.display_values().light


# --- start and stop -------------------------------------------------------------------------


async def test_stop_is_stored_and_stops_a_program(db: Database) -> None:
    cabinet = make_cabinet(db)
    await start_program(db)
    assert await cabinet.program_running()

    await cabinet.set_running(False)
    assert not cabinet.core.status.running
    assert not await db.read(operation.is_running)
    assert not await cabinet.program_running()
    assert [e.kind for e in await events(db)] == ["control_stopped"]

    await cabinet.set_running(True)
    assert running(cabinet)
    assert await db.read(operation.is_running)
    assert [e.data for e in await events(db)][-1] == {"source": "display"}


async def test_the_control_stops_even_if_the_database_fails(
    db: Database, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    cabinet = make_cabinet(db)

    async def broken(*args: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(cabinet.db, "write", broken)
    monkeypatch.setattr(cabinet.core.events, "emit", broken)
    with pytest.raises(sqlite3.OperationalError):
        await cabinet.set_running(False)  # the event cannot be stored ...
    assert not running(cabinet)  # ... but the control is stopped
    assert "Could not store that the control was stopped" in caplog.text


async def test_reifeos_control_is_picked_up(db: Database) -> None:
    cabinet = make_cabinet(db)
    await cabinet.check_stored_running()  # nothing stored: keeps running
    assert cabinet.core.status.running

    await db.write(operation.stop)
    task = asyncio.create_task(cabinet.watch())
    try:
        async with asyncio.timeout(2):
            while running(cabinet):  # noqa: ASYNC110 - state of the code under test
                await asyncio.sleep(0.005)
    finally:
        task.cancel()
    assert [(e.kind, e.data) for e in await events(db)] == [
        ("control_stopped", {"source": "command"})
    ]

    await cabinet.set_running(True)  # the display starts it again
    await cabinet.check_stored_running()  # the stored start is no change
    assert running(cabinet)
    assert len(await events(db)) == 2


async def test_a_stop_while_the_service_ran_stopped_counts_only_once(db: Database) -> None:
    await db.write(operation.stop)
    cabinet = make_cabinet(db, running=False)
    await cabinet.check_stored_running()
    assert await events(db) == []


# --- setpoints ------------------------------------------------------------------------------


async def test_new_setpoints_are_stored_used_and_reported(db: Database) -> None:
    await db.write(lambda conn: control_settings.save_climate(conn, CLIMATE))
    cabinet = make_cabinet(db)
    assert await cabinet.save_setpoints(14, 82, 3)

    stored = (await db.read(control_settings.load)).climate
    assert stored is not None
    assert (stored.setpoint_temperature, stored.setpoint_humidity, stored.mode) == (14, 82, 3)
    assert stored.compressor_delay_s == CLIMATE.compressor_delay_s  # the rest stays
    assert cabinet.strategy.settings == stored
    (event,) = await events(db)
    assert event.kind == "settings_changed"
    assert event.message.startswith("Am Display geändert: ")
    assert "14" in event.message and "82" in event.message
    assert event.data["source"] == "display"
    assert event.data["changes"] == {
        "mode": {"from": 1, "to": 3},
        "setpoint_temperature": {"from": 12.0, "to": 14.0},
        "setpoint_humidity": {"from": 78.0, "to": 82.0},
    }


async def test_saving_the_same_setpoints(db: Database) -> None:
    await db.write(lambda conn: control_settings.save_climate(conn, CLIMATE))
    cabinet = make_cabinet(db)
    assert await cabinet.save_setpoints(12, 78, 1)
    (event,) = await events(db)
    assert event.message == "Am Display gespeichert, ohne Änderung."


async def test_setpoints_keep_other_stored_changes(db: Database) -> None:
    """A change in the database the service has not taken over yet is kept."""
    stored = CLIMATE.model_copy(update={"compressor_delay_s": 120})
    await db.write(lambda conn: control_settings.save_climate(conn, stored))
    cabinet = make_cabinet(db)
    assert await cabinet.save_setpoints(10, 75, 2)
    climate = (await db.read(control_settings.load)).climate
    assert climate is not None
    assert climate.compressor_delay_s == 120
    assert climate.setpoint_temperature == 10


async def test_without_stored_climate_the_service_settings_are_stored(db: Database) -> None:
    cabinet = make_cabinet(db)
    assert await cabinet.save_setpoints(10, 75, 2)
    climate = await db.read(lambda conn: settings.get(conn, control_settings.CLIMATE_KEY))
    assert isinstance(climate, dict)
    assert climate["setpoint_temperature"] == 10


async def test_no_setpoints_while_a_program_runs(db: Database) -> None:
    await db.write(lambda conn: control_settings.save_climate(conn, CLIMATE))
    cabinet = make_cabinet(db)
    await start_program(db)
    assert not await cabinet.save_setpoints(14, 82, 1)
    assert cabinet.strategy.settings == CLIMATE
    assert (await db.read(control_settings.load)).climate == CLIMATE
    assert await events(db) == []


async def test_no_setpoints_without_climate_settings(
    db: Database, caplog: pytest.LogCaptureFixture
) -> None:
    cabinet = make_cabinet(db, None)
    assert not await cabinet.save_setpoints(14, 82, 1)
    assert "No climate settings" in caplog.text


async def test_setpoints_out_of_range_are_not_saved(
    db: Database, caplog: pytest.LogCaptureFixture
) -> None:
    cabinet = make_cabinet(db)
    assert not await cabinet.save_setpoints(14, 99, 1)
    assert cabinet.strategy.settings == CLIMATE
    assert "Setpoints from the display not saved" in caplog.text


# --- operation ------------------------------------------------------------------------------


async def test_operation_in_the_database(db: Database) -> None:
    def check(conn: sqlite3.Connection) -> None:
        assert operation.is_running(conn)  # nothing stored
        assert operation.stop(conn, ts=10) is None
        assert not operation.is_running(conn)
        assert settings.get(conn, operation.RUNNING_KEY) is False
        operation.start(conn, ts=20)
        assert operation.is_running(conn)

    await db.write(check)


# --- settings through the API (step 3.2) ---------------------------------------------------


async def test_changes_and_phases_at_the_same_time_keep_each_other(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A phase reads the control's settings, stores them and hands them back; the lock
    keeps a change through the API from getting lost in between (and the other way
    round). The change is slow to store here, so the phase comes in while it is stored."""
    import time

    from reifeos.control import edit
    from reifeos.control.program_runner import ProgramRunner

    update_many = edit.update_many

    def slow(*args: Any, **kwargs: Any) -> list[edit.Change]:
        time.sleep(0.05)  # in the database's thread
        return update_many(*args, **kwargs)

    monkeypatch.setattr(edit, "update_many", slow)
    await db.write(lambda conn: control_settings.save_climate(conn, CLIMATE))
    first = make_cabinet(db)
    runner = ProgramRunner(db, first.strategy, clock=Clock())
    cabinet = Cabinet(first.core, first.strategy, first.monitor, db, program=runner)
    assert cabinet.settings_lock is runner.lock

    def start(conn: sqlite3.Connection, temperature: float) -> None:
        program_runs.stop(conn)
        program_id = programs.create(conn, f"P{temperature}", [Phase(1, None, temperature)])
        program = programs.get(conn, program_id)
        assert program is not None
        program_runs.start(conn, program)

    for round_ in range(3):
        temperature, humidity = 5.0 + round_, 60.0 + round_
        await db.write(lambda conn: start(conn, temperature))  # noqa: B023
        runner.current = runner.timer = None  # take the new run without a stop event
        await asyncio.gather(
            cabinet.change_settings({"climate": {"setpoint_humidity": humidity}}),
            runner.step(),
        )
        stored = (await db.read(control_settings.load)).climate
        assert stored is not None
        assert (stored.setpoint_temperature, stored.setpoint_humidity) == (temperature, humidity)
        assert cabinet.strategy.settings == stored
