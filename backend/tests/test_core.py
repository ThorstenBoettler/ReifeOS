# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import contextlib
import sqlite3
from collections.abc import AsyncIterator, Callable, Mapping

import pytest

from reifeos.config import CoreSettings
from reifeos.core import CabinetStatus, ControlEvent, Core, Supervisor
from reifeos.db import Database, history
from reifeos.hardware import ClimateReading, Hardware, Relay, SensorError
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware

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
