# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import contextlib
import dataclasses
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable, Mapping
from pathlib import Path

import pytest

from reifeos.config import CoreSettings
from reifeos.control.switch import SwitchAction, SwitchRule
from reifeos.core import CabinetStatus, ControlEvent, Core, Supervisor
from reifeos.db import Database, history
from reifeos.hardware import (
    ClimateReading,
    Hardware,
    InputReading,
    Relay,
    SensorError,
    SensorStartingError,
    SensorWaitingError,
)
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware
from reifeos.hardware.simulator_control import CONTROL_FILENAME, SimulatorControl, write_control

FAST = CoreSettings(
    measure_interval_s=0.01,
    store_interval_s=0.02,
    sensor_timeout_s=0.05,
    sensor_failure_threshold=3,
)


class Thermostat:
    """Test strategy: cooling on above 12 °C, off below; light always on."""

    def __init__(self) -> None:
        self.calls = 0

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        self.calls += 1
        assert status.climate is not None
        return {Relay.COOLING: status.climate.temperature > 12, Relay.LIGHT: True}


@pytest.fixture
def cabinet() -> SimulatedCabinet:
    return SimulatedCabinet(meat_probe_count=2, scale_count=1, speed=600)


@pytest.fixture
def hardware(cabinet: SimulatedCabinet) -> Hardware:
    return build_simulated_hardware(cabinet)


@contextlib.asynccontextmanager
async def running(core: Core) -> AsyncIterator[asyncio.Task[None]]:
    stop = asyncio.Event()
    task = asyncio.create_task(core.run(stop))
    try:
        yield task
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=2)


async def wait_until(condition: Callable[[], bool], limit_s: float = 2.0) -> None:
    async with asyncio.timeout(limit_s):
        while not condition():  # noqa: ASYNC110 - polling state of the code under test
            await asyncio.sleep(0.005)


def make_core(hardware: Hardware, db: Database, **kwargs: object) -> Core:
    supervisor = Supervisor(on_crash=None, min_backoff_s=0.01)
    core = Core(FAST, hardware, db, supervisor=supervisor, **kwargs)  # type: ignore[arg-type]
    supervisor._on_crash = core._report_crash
    return core


async def stored_measurements(db: Database) -> list[history.Measurement]:
    return await db.read(lambda c: history.measurements(c, 0, 2**40))


async def event_kinds(db: Database) -> list[str]:
    return [e.kind for e in reversed(await db.read(lambda c: history.events(c, limit=1000)))]


async def test_core_measures_and_stores_with_simulator(hardware: Hardware, db: Database) -> None:
    core = make_core(hardware, db)
    async with running(core):
        await wait_until(lambda: core.status.measured_at is not None)
        assert core.status.climate is not None
        assert len(core.status.meat) == 2
        assert len(core.status.weights) == 1
        await asyncio.sleep(0.1)
    rows = await stored_measurements(db)
    assert len(rows) >= 2
    last = rows[-1]
    assert last.temperature is not None and last.humidity is not None
    assert last.temperature_ext is not None
    assert last.meat_1 is not None and last.meat_2 is not None and last.meat_3 is None
    assert last.weight_1 is not None and last.weight_2 is None


async def test_control_switches_relays_and_records_changes(
    cabinet: SimulatedCabinet, hardware: Hardware, db: Database
) -> None:
    cabinet.speed = 6000
    strategy = Thermostat()
    core = make_core(hardware, db, strategy=strategy)
    async with running(core):
        await wait_until(lambda: hardware.relays.states()[Relay.COOLING])
        await wait_until(lambda: not hardware.relays.states()[Relay.COOLING])  # reached 12 °C
    changes = await db.read(lambda c: history.relay_changes(c, 0, 2**40))
    assert [(c.relay, c.state, c.reason) for c in changes[:2]] == [
        ("cooling", True, "control"),
        ("light", True, "control"),
    ]
    # on shutdown everything is switched off and that is recorded too
    assert not any(hardware.relays.states().values())
    assert changes[-1].reason == "shutdown"


async def test_climate_sensor_failure_leads_to_safe_state_and_recovery(
    cabinet: SimulatedCabinet, hardware: Hardware, db: Database
) -> None:
    """Fertig-wenn of step 1.5: the core survives a simulated sensor failure."""
    core = make_core(hardware, db, strategy=Thermostat())
    async with running(core) as task:
        await wait_until(lambda: hardware.relays.states()[Relay.LIGHT])

        cabinet.fail("climate")
        await wait_until(lambda: core.status.safe_state)
        assert not any(hardware.relays.states().values())  # safe state: everything off
        assert core.status.failed_sensors == {"climate"}
        rows_before = len(await stored_measurements(db))
        await asyncio.sleep(0.1)
        assert not task.done()  # the core keeps running ...
        assert not any(hardware.relays.states().values())  # ... and keeps everything off
        rows = await stored_measurements(db)
        assert len(rows) > rows_before  # other sensors are still recorded
        assert rows[-1].temperature is None and rows[-1].temperature_ext is not None

        cabinet.repair("climate")
        await wait_until(lambda: not core.status.safe_state)
        await wait_until(lambda: hardware.relays.states()[Relay.LIGHT])  # control resumes

    kinds = await event_kinds(db)
    assert kinds[kinds.index("sensor_failed") :][:4] == [
        "sensor_failed",
        "safe_state_entered",
        "sensor_recovered",
        "safe_state_left",
    ]
    alarms = [e for e in await db.read(history.events) if e.severity == "alarm"]
    assert {e.kind for e in alarms} == {"sensor_failed", "safe_state_entered"}


async def test_single_failed_read_does_not_trigger_safe_state(
    cabinet: SimulatedCabinet, hardware: Hardware, db: Database
) -> None:
    core = make_core(hardware, db)
    await core.measure_once()
    cabinet.fail("climate")
    await core.measure_once()
    await core.measure_once()
    assert not core.status.safe_state  # 2 of 3
    cabinet.repair("climate")
    await core.measure_once()
    cabinet.fail("climate")
    await core.measure_once()
    await core.measure_once()
    assert not core.status.safe_state  # counter was reset by the good read
    await core.measure_once()
    assert core.status.safe_state


async def test_failure_of_other_sensors_only_warns(
    cabinet: SimulatedCabinet, hardware: Hardware, db: Database
) -> None:
    core = make_core(hardware, db)
    cabinet.fail("scale_1")
    cabinet.fail("display")
    for _ in range(3):
        await core.measure_once()
    assert core.status.failed_sensors == {"scale_1"}
    assert core.status.weights == (None,)
    assert not core.status.safe_state
    events = await db.read(history.events)
    assert [(e.kind, e.severity, e.data) for e in events] == [
        ("sensor_failed", "warning", {"sensor": "scale_1"})
    ]


async def test_hanging_sensor_counts_as_failure(db: Database) -> None:
    class HangingSensor:
        async def read(self) -> ClimateReading:
            await asyncio.sleep(3600)
            raise AssertionError

    cabinet = SimulatedCabinet()
    hardware = build_simulated_hardware(cabinet, external_sensor=False)
    hardware = Hardware(climate=HangingSensor(), relays=hardware.relays)
    core = make_core(hardware, db)
    for _ in range(3):
        await core.measure_once()
    assert core.status.safe_state


async def test_missing_measurements_lead_to_safe_state(hardware: Hardware, db: Database) -> None:
    """If the measure task is stuck, control must not leave relays on."""
    core = make_core(hardware, db, strategy=Thermostat())

    async with running(core):
        await wait_until(lambda: hardware.relays.states()[Relay.LIGHT])
        # kill the measure task for good (the supervisor only restarts after crashes)
        for task in asyncio.all_tasks():
            if task.get_name() == "measure":
                task.cancel()
        await wait_until(lambda: core.status.safe_state, limit_s=3)
        assert core.status.safe_state_reasons == {"measurements_stale"}
        assert not any(hardware.relays.states().values())


async def test_crashing_strategy_is_restarted_and_reported(
    hardware: Hardware, db: Database
) -> None:
    class Broken:
        def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
            raise ZeroDivisionError("bad math")

    core = make_core(hardware, db, strategy=Broken())
    async with running(core):
        await wait_until(lambda: core._supervisor.restarts.get("control", 0) >= 2)
        await asyncio.sleep(0.05)
    assert "task_crashed" in await event_kinds(db)
    assert len(await stored_measurements(db)) >= 1  # storing went on


async def test_database_failure_does_not_stop_control(
    hardware: Hardware, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken_write(func: Callable[[sqlite3.Connection], object]) -> object:
        raise sqlite3.OperationalError("disk I/O error")

    strategy = Thermostat()
    core = make_core(hardware, db, strategy=strategy)
    monkeypatch.setattr(db, "write", broken_write)
    async with running(core):
        await wait_until(lambda: strategy.calls >= 5)
        assert hardware.relays.states()[Relay.LIGHT]
    assert core._supervisor.restarts["store"] >= 1


async def test_sensor_error_from_meat_probes_keeps_channel_count(db: Database) -> None:
    cabinet = SimulatedCabinet(meat_probe_count=4)
    hardware = build_simulated_hardware(cabinet)
    core = make_core(hardware, db)
    cabinet.fail("meat_probes")
    await core.measure_once()
    assert core.status.meat == (None, None, None, None)
    with pytest.raises(SensorError):
        assert hardware.meat_probes is not None
        await hardware.meat_probes.read()


async def test_humidity_offsets_are_added_to_the_climate_readings(db: Database) -> None:
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    offsets = {"climate": 2.5, "climate_external": -60.0}
    core = Core(FAST, hardware, db, humidity_offsets=offsets)
    await core.measure_once()
    assert core.status.climate == ClimateReading(20.0, 57.5)  # the room: 20 °C, 55 %
    assert core.status.climate_external == ClimateReading(20.0, 0.0)  # never below 0 %
    snapshot = core.snapshot()
    assert snapshot is not None and snapshot.humidity == 57.5


async def test_a_starting_sensor_is_no_failure(
    db: Database, caplog: pytest.LogCaptureFixture
) -> None:
    """The MiThermometer in its first two minutes; a failure afterwards counts as before."""

    class Thermometer:
        def __init__(self) -> None:
            self.error: SensorError = SensorStartingError("MiThermometer: Noch keine Daten.")

        async def read(self) -> ClimateReading:
            raise self.error

    caplog.set_level(logging.INFO, "reifeos.core.core")
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0)
    simulated = build_simulated_hardware(cabinet, display=False, camera=False)
    thermometer = Thermometer()
    core = make_core(dataclasses.replace(simulated, climate_external=thermometer), db)
    for _ in range(10):
        await core.measure_once()
    assert core.status.climate_external is None
    assert core.status.failed_sensors == set()
    assert await db.read(history.events) == []
    assert caplog.text.count("Waiting for climate_external") == 1

    thermometer.error = SensorError("MiThermometer: Noch keine Daten.")
    for _ in range(3):
        await core.measure_once()
    assert core.status.failed_sensors == {"climate_external"}
    events = await db.read(history.events)
    assert [(e.kind, e.severity, e.data) for e in events] == [
        ("sensor_failed", "warning", {"sensor": "climate_external"})
    ]


async def test_a_silent_sensor_has_no_value_but_fails_only_later(
    db: Database, caplog: pytest.LogCaptureFixture
) -> None:
    """The MiThermometer between its last values and the time set for the warning."""

    class Thermometer:
        def __init__(self) -> None:
            self.error: SensorError | None = None

        async def read(self) -> ClimateReading:
            if self.error is not None:
                raise self.error
            return ClimateReading(17.8, 59.9)

    def failed() -> set[str]:
        return set(core.status.failed_sensors)

    def external() -> ClimateReading | None:
        return core.status.climate_external

    caplog.set_level(logging.INFO, "reifeos.core.core")
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0)
    simulated = build_simulated_hardware(cabinet, display=False, camera=False)
    thermometer = Thermometer()
    core = make_core(dataclasses.replace(simulated, climate_external=thermometer), db)
    for silence in (1, 2):  # each silence is in the log once
        thermometer.error = None
        await core.measure_once()
        assert external() == ClimateReading(17.8, 59.9)
        thermometer.error = SensorWaitingError("Seit 121 s keine Daten")
        for _ in range(5):
            await core.measure_once()
        assert external() is None
        assert failed() == set()
        assert caplog.text.count("Waiting for climate_external") == silence
    assert await db.read(history.events) == []

    thermometer.error = SensorError("Seit 30 min keine Daten")
    for _ in range(3):
        await core.measure_once()
    assert failed() == {"climate_external"}
    thermometer.error = SensorWaitingError("Seit 31 min keine Daten")  # a longer time was set
    await core.measure_once()
    assert failed() == {"climate_external"}  # failed until it measures again
    thermometer.error = None
    await core.measure_once()
    assert failed() == set()
    events = await db.read(history.events)
    assert [e.kind for e in events] == ["sensor_recovered", "sensor_failed"]


async def test_humidity_offset_keeps_the_battery_of_the_mithermometer(db: Database) -> None:
    class Thermometer:
        async def read(self) -> ClimateReading:
            return ClimateReading(17.81, 59.94, battery_v=2.448)

    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0)
    simulated = build_simulated_hardware(cabinet, display=False, camera=False)
    hardware = dataclasses.replace(simulated, climate_external=Thermometer())
    core = Core(FAST, hardware, db, humidity_offsets={"climate_external": 1.0})
    await core.measure_once()
    assert core.status.climate_external == ClimateReading(17.81, 60.94, battery_v=2.448)


async def test_core_reads_the_current_sensor_and_logs_strategy_events(db: Database) -> None:
    class Reporter:
        def __init__(self) -> None:
            self.currents: list[float | None] = []

        def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
            self.currents.append(status.compressor_current)
            return {Relay.COOLING: True}

        def take_events(self) -> list[ControlEvent]:
            return [ControlEvent("test_event", "warning", "hallo", {"n": len(self.currents)})]

    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    strategy = Reporter()
    core = make_core(hardware, db, strategy=strategy)
    await core.measure_once()
    await core.control_once()
    await core.measure_once()
    await core.control_once()
    assert strategy.currents == [0.0, 1.4]
    events = await db.read(history.events)
    assert [(e.kind, e.severity, e.message, e.data) for e in events] == [
        ("test_event", "warning", "hallo", {"n": 2}),
        ("test_event", "warning", "hallo", {"n": 1}),
    ]
    cabinet.fail("current_sensor")
    for _ in range(3):
        await core.measure_once()
    assert core.status.compressor_current is None
    assert core.status.failed_sensors == {"current_sensor"}
    assert not core.status.safe_state


class LightsStrategy:
    """Test strategy: UV light on, light off, cooling on."""

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        return {Relay.UV: True, Relay.LIGHT: False, Relay.COOLING: True}


class CountingMonitor:
    def __init__(self) -> None:
        self.seen: list[CabinetStatus] = []

    def check(self, status: CabinetStatus) -> list[ControlEvent]:
        self.seen.append(status)
        return [ControlEvent("monitor_test", "info", "geprüft", {"n": len(self.seen)})]


async def relay_reasons(db: Database) -> list[tuple[str, bool, str]]:
    changes = await db.read(lambda c: history.relay_changes(c, 0, 2**40))
    return [(c.relay, c.state, c.reason) for c in changes]


async def test_the_switch_turns_the_light_on_and_the_uv_light_off(
    tmp_path: Path, db: Database
) -> None:
    control = tmp_path / CONTROL_FILENAME
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, control_file=control)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    rule = SwitchRule(light=SwitchAction.OPEN, uv=SwitchAction.OPEN)
    core = make_core(hardware, db, strategy=LightsStrategy(), outputs=rule)

    await core.read_inputs()  # the switch is open: light on at once
    assert core.status.inputs == InputReading()
    await core.measure_once()
    await core.control_once()
    assert cabinet.relays[Relay.LIGHT] and not cabinet.relays[Relay.UV]
    assert cabinet.relays[Relay.COOLING]

    write_control(control, SimulatorControl(switch_closed=True))
    await core.read_inputs()  # the switch closes: what the control asked for
    assert not cabinet.relays[Relay.LIGHT] and cabinet.relays[Relay.UV]
    await core.read_inputs()  # nothing changed, nothing switched
    assert await relay_reasons(db) == [
        ("light", True, "switch"),
        ("cooling", True, "control"),
        ("light", False, "switch"),
        ("uv", True, "switch"),
    ]
    assert core.status.relays[Relay.UV]


async def test_without_a_rule_the_switch_only_shows_in_the_status(
    tmp_path: Path, db: Database
) -> None:
    control = tmp_path / CONTROL_FILENAME
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, control_file=control)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    core = make_core(hardware, db, strategy=LightsStrategy())
    await core.measure_once()
    await core.control_once()
    write_control(control, SimulatorControl(switch_closed=True, power_failed=True))
    await core.read_inputs()
    assert core.status.inputs == InputReading(switch_closed=True, power_failed=True)
    assert cabinet.relays[Relay.UV] and not cabinet.relays[Relay.LIGHT]


async def test_safe_state_ignores_the_switch_but_the_monitor_keeps_watching(
    tmp_path: Path, db: Database
) -> None:
    control = tmp_path / CONTROL_FILENAME
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, control_file=control)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    rule = SwitchRule(light=SwitchAction.OPEN)
    monitor = CountingMonitor()
    core = make_core(hardware, db, strategy=LightsStrategy(), outputs=rule, monitor=monitor)
    cabinet.fail("climate")
    for _ in range(3):
        await core.measure_once()
    assert core.status.safe_state
    await core.read_inputs()  # switch open, but all relays stay off
    await core.control_once()
    assert not any(cabinet.relays.values())
    assert len(monitor.seen) == 1  # the monitor still looks (e.g. at the UPS)
    assert "monitor_test" in await event_kinds(db)

    cabinet.repair("climate")
    await core.measure_once()
    await core.control_once()
    assert cabinet.relays[Relay.LIGHT] and cabinet.relays[Relay.UV]


async def test_failing_inputs_are_reported_like_a_sensor(db: Database) -> None:
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    core = make_core(hardware, db, outputs=SwitchRule(light=SwitchAction.OPEN))
    await core.read_inputs()
    assert cabinet.relays[Relay.LIGHT]
    cabinet.fail("inputs")
    for _ in range(3):
        await core.read_inputs()
    assert core.status.failed_sensors == {"inputs"}
    assert not core.status.safe_state
    assert core.status.inputs == InputReading()  # the last reading stays
    assert cabinet.relays[Relay.LIGHT]
    events = await db.read(history.events)
    assert (events[0].kind, events[0].severity, events[0].data) == (
        "sensor_failed",
        "warning",
        {"sensor": "inputs"},
    )


async def test_the_inputs_task_runs_with_the_core(tmp_path: Path, db: Database) -> None:
    control = tmp_path / CONTROL_FILENAME
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, control_file=control)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    settings = FAST.model_copy(update={"input_interval_s": 0.005})
    supervisor = Supervisor(on_crash=None, min_backoff_s=0.01)
    rule = SwitchRule(uv=SwitchAction.CLOSED)
    core = Core(settings, hardware, db, LightsStrategy(), supervisor, outputs=rule)
    async with running(core):
        await wait_until(lambda: cabinet.relays[Relay.UV])
        write_control(control, SimulatorControl(switch_closed=True))
        await wait_until(lambda: not cabinet.relays[Relay.UV])
    hardware_without = build_simulated_hardware(cabinet, inputs=False)
    core = make_core(hardware_without, db)
    async with running(core):
        await wait_until(lambda: core.status.measured_at is not None)
    assert core.status.inputs is None


class RestartingLights(LightsStrategy):
    def __init__(self) -> None:
        self.calls = 0
        self.restarts = 0
        self.stops = 0
        self.reported = False

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        self.calls += 1
        return super().decide(status)

    def stop(self) -> None:
        self.stops += 1

    def restart(self) -> None:
        self.restarts += 1

    def take_events(self) -> list[ControlEvent]:
        if self.stops and not self.reported:
            self.reported = True
            return [ControlEvent("defrost_stopped", "info", "Abtauen beendet")]
        return []


def quiet_hardware(tmp_path: Path) -> tuple[SimulatedCabinet, Hardware]:
    control = tmp_path / CONTROL_FILENAME
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, control_file=control)
    write_control(control, SimulatorControl(switch_closed=True))
    return cabinet, build_simulated_hardware(cabinet, display=False, camera=False)


async def test_stop_turns_the_relays_off_and_start_begins_afresh(
    tmp_path: Path, db: Database
) -> None:
    cabinet, hardware = quiet_hardware(tmp_path)
    strategy = RestartingLights()
    core = make_core(hardware, db, strategy=strategy)
    await core.measure_once()
    await core.control_once()
    assert cabinet.relays[Relay.UV] and cabinet.relays[Relay.COOLING]

    await core.set_running(False, "display")
    assert not core.status.running
    assert not any(cabinet.relays.values())
    calls = strategy.calls
    await core.measure_once()
    await core.control_once()  # stopped: the strategy is not asked
    assert strategy.calls == calls
    assert not any(cabinet.relays.values())
    await core.set_running(False, "display")  # already stopped: nothing happens

    await core.set_running(True, "command")
    assert strategy.restarts == 1
    await core.control_once()
    assert cabinet.relays[Relay.UV] and cabinet.relays[Relay.COOLING]
    assert strategy.stops == 1
    events = [(e.kind, e.message, e.data) for e in reversed(await db.read(history.events))]
    assert events == [
        ("defrost_stopped", "Abtauen beendet", {}),
        (
            "control_stopped",
            "Regelung angehalten (am Display): Relais aus, Licht-Taste und Schalter wirken weiter.",
            {"source": "display"},
        ),
        ("control_started", "Regelung gestartet (mit reifeos control).", {"source": "command"}),
    ]
    assert (await relay_reasons(db))[2:] == [
        ("cooling", False, "stopped"),
        ("uv", False, "stopped"),
        ("cooling", True, "control"),
        ("uv", True, "control"),
    ]


async def test_a_stopped_core_switches_nothing(tmp_path: Path, db: Database) -> None:
    _, hardware = quiet_hardware(tmp_path)
    strategy = RestartingLights()
    core = make_core(hardware, db, strategy=strategy, running=False)
    async with running(core):
        await wait_until(lambda: core.status.measured_at is not None)
        await asyncio.sleep(0.05)
    assert strategy.calls == 0
    assert await relay_reasons(db) == []


async def test_the_light_button_holds_the_light_on(tmp_path: Path, db: Database) -> None:
    cabinet, hardware = quiet_hardware(tmp_path)
    core = make_core(hardware, db, strategy=LightsStrategy())  # asks for the light off
    await core.measure_once()
    await core.control_once()
    await core.set_manual_light(True)
    assert cabinet.relays[Relay.LIGHT]
    await core.control_once()
    assert cabinet.relays[Relay.LIGHT]  # the strategy does not turn it off

    await core.set_running(False, "display")
    assert cabinet.relays[Relay.LIGHT]  # also while stopped
    assert not cabinet.relays[Relay.UV]
    await core.control_once()
    assert cabinet.relays[Relay.LIGHT]

    await core.set_manual_light(False)  # back to what the control asks for
    assert not any(cabinet.relays.values())
    assert await relay_reasons(db) == [
        ("cooling", True, "control"),
        ("uv", True, "control"),
        ("light", True, "light_button"),
        ("cooling", False, "stopped"),
        ("uv", False, "stopped"),
        ("light", False, "light_button"),
    ]


async def test_the_light_for_a_picture_goes_back_to_what_it_was(
    tmp_path: Path, db: Database
) -> None:
    cabinet, hardware = quiet_hardware(tmp_path)
    core = make_core(hardware, db, strategy=LightsStrategy())  # asks for the light off
    await core.measure_once()
    await core.control_once()
    await core.set_camera_light(True)
    assert cabinet.relays[Relay.LIGHT]
    await core.control_once()
    assert cabinet.relays[Relay.LIGHT]  # the strategy does not turn it off meanwhile
    await core.set_camera_light(False)
    assert not cabinet.relays[Relay.LIGHT]

    await core.set_manual_light(True)
    before = await relay_reasons(db)
    await core.set_camera_light(True)
    await core.set_camera_light(False)
    assert cabinet.relays[Relay.LIGHT]  # someone wants it on: it stays, without a click
    assert await relay_reasons(db) == before
    assert before[-3:] == [
        ("light", True, "timelapse"),
        ("light", False, "timelapse"),
        ("light", True, "light_button"),
    ]

    await core.set_camera_light(True)
    await core.set_manual_light(False)
    assert cabinet.relays[Relay.LIGHT]  # not in the middle of a picture
    await core.set_camera_light(False)
    assert not cabinet.relays[Relay.LIGHT]


async def test_while_stopped_the_switch_still_turns_the_light_on(
    tmp_path: Path, db: Database
) -> None:
    control = tmp_path / CONTROL_FILENAME
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, control_file=control)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    rule = SwitchRule(light=SwitchAction.OPEN)
    core = make_core(hardware, db, strategy=LightsStrategy(), outputs=rule, running=False)
    write_control(control, SimulatorControl(switch_closed=True))
    await core.read_inputs()
    await core.measure_once()
    await core.control_once()
    assert not any(cabinet.relays.values())
    write_control(control, SimulatorControl(switch_closed=False))
    await core.read_inputs()  # the door opens
    assert cabinet.relays[Relay.LIGHT]


async def test_the_light_button_does_nothing_in_the_safe_state(
    tmp_path: Path, db: Database
) -> None:
    cabinet, hardware = quiet_hardware(tmp_path)
    core = make_core(hardware, db, strategy=LightsStrategy(), running=False)
    cabinet.fail("climate")
    for _ in range(3):
        await core.measure_once()
    assert core.status.safe_state
    await core.set_manual_light(True)
    await core.control_once()
    assert not any(cabinet.relays.values())
    await core.set_running(True, "display")
    await core.control_once()
    assert not any(cabinet.relays.values())

    cabinet.repair("climate")
    await core.measure_once()
    await core.control_once()
    assert cabinet.relays[Relay.LIGHT] and cabinet.relays[Relay.UV]


async def test_measurements_keep_the_setpoints_and_the_defrosting(db: Database) -> None:
    class Targets:
        def __init__(self) -> None:
            self.setpoints: tuple[float, float] | None = (12.0, 78.0)
            self.defrosting = True

        def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
            return {}

    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0)
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    strategy = Targets()
    core = make_core(hardware, db, strategy=strategy)
    await core.measure_once()
    snapshot = core.snapshot()
    assert snapshot is not None
    assert (snapshot.setpoint_temperature, snapshot.setpoint_humidity) == (12.0, 78.0)
    assert snapshot.defrosting == 1.0

    strategy.setpoints, strategy.defrosting = None, False
    snapshot = core.snapshot()
    assert snapshot is not None
    assert (snapshot.setpoint_temperature, snapshot.setpoint_humidity) == (None, None)
    assert snapshot.defrosting == 0.0

    # a strategy without setpoints stores none
    plain = make_core(hardware, db)
    await plain.measure_once()
    snapshot = plain.snapshot()
    assert snapshot is not None and snapshot.defrosting is None
