# SPDX-License-Identifier: GPL-3.0-only
"""The core: measure, control and store, each in its own supervised task.

* **measure** reads all sensors every ``measure_interval_s`` and adds the humidity
  offsets of the climate sensors (a calibration, Pi-Ager adds it in the sensor classes).
  A read that fails or takes longer than ``sensor_timeout_s`` counts as a failure. After
  ``sensor_failure_threshold`` failures in a row the sensor counts as failed (a sensor that
  is only waiting, ``SensorWaitingError``, has no value but no failure either). If that is
  the climate sensor of the cabinet, the cabinet goes into the safe state: every relay
  off, an alarm event, and control pauses until the sensor delivers again.
* **control** asks the control strategy after every measurement round which relays to
  switch, switches them and records every change. The service runs Pi-Ager's climate
  control (:class:`reifeos.control.ClimateStrategy`); events it reports (defrosting,
  a failed compressor) go to the event log. If no measurement
  arrives for too long (measure task stuck or crashing), control puts the cabinet into
  the safe state as well, so a relay can never stay on unattended.
* **store** writes the latest values to the database every ``store_interval_s``.
* **inputs** reads switch, UPS and power monitor every ``input_interval_s`` (if the
  hardware has them). An output rule (the switch, :mod:`reifeos.control.switch`) may
  change the relays the strategy asked for; the core applies it to every decision and
  again as soon as the switch changes.

The control can be stopped and started (Pi-Ager's start/stop, from the display or
``reifeos control``): stopped, every relay is off and the strategy is not asked; started
again, it begins afresh as at the start of the service. The light button of the display
holds the light on (:meth:`Core.set_manual_light`), on top of what the strategy asks
for, also while the control is stopped; the switch still applies. A picture for the
timelapse does the same for as long as it takes (:meth:`Core.set_camera_light`).

After every measurement round a monitor (:mod:`reifeos.control.monitoring`) looks at the
cabinet, also in the safe state, and its findings go to the event log. The service adds
a task that runs the aging program (:mod:`reifeos.control.program_runner`) and one that
plays the buzzer (:mod:`reifeos.control.alarms`).

Measuring and controlling never depend on the database: if writing fails, it is logged
and the cabinet keeps running.

Whoever watches the cabinet live (the WebSocket of the API) learns from the feed
(:attr:`Core.feed`, :mod:`reifeos.core.feed`) when the status changed and gets every
event and every stored measurement.
"""

import asyncio
import dataclasses
import logging
import sqlite3
import time
from collections.abc import Awaitable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from reifeos.config import CoreSettings
from reifeos.core.events import EventLog
from reifeos.core.status import CabinetStatus, SensorHealth
from reifeos.core.supervisor import Supervisor, TaskSpec
from reifeos.db import Database, history
from reifeos.db._common import JsonValue
from reifeos.db.history import Measurement, Severity
from reifeos.hardware import (
    ClimateReading,
    Hardware,
    InputReading,
    Relay,
    SensorError,
    SensorWaitingError,
)

logger = logging.getLogger(__name__)

CLIMATE = "climate"
CLIMATE_EXTERNAL = "climate_external"

# reasons for the safe state
CLIMATE_SENSOR_FAILED = "climate_sensor_failed"
MEASUREMENTS_STALE = "measurements_stale"

SOURCES = {
    "display": "am Display",
    "command": "mit reifeos control",
    "start": "beim Start",
    "api": "im Browser",
}
"""Who started or stopped the control, for the event text."""


class ControlStrategy(Protocol):
    """Decides the relay states from the current status."""

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        """Desired state of the relays it controls; relays not listed stay as they are."""
        ...


@dataclass(frozen=True, slots=True)
class ControlEvent:
    """Something the control strategy wants in the event log."""

    kind: str
    severity: Severity
    message: str = ""
    data: dict[str, JsonValue] | None = None


@runtime_checkable
class EventSource(Protocol):
    """A control strategy that reports events; the core collects them after each decision."""

    def take_events(self) -> list[ControlEvent]:
        """The events since the last call, oldest first."""
        ...


@runtime_checkable
class Restartable(Protocol):
    """A control strategy that can be stopped and begin afresh when started again."""

    def stop(self) -> None:
        """The control was stopped: end what is under way (it may report events)."""
        ...

    def restart(self) -> None:
        """The control was started again: begin afresh."""
        ...


@runtime_checkable
class SetpointSource(Protocol):
    """A control strategy with setpoints; they are stored with every measurement, for
    the charts (step 4.4)."""

    @property
    def setpoints(self) -> tuple[float, float] | None:
        """Temperature and humidity setpoints; ``None`` without climate settings."""
        ...

    @property
    def defrosting(self) -> bool:
        """The cabinet defrosts right now."""
        ...


class Monitor(Protocol):
    """Looks at the cabinet after every measurement round."""

    def check(self, status: CabinetStatus) -> list[ControlEvent]:
        """What it found, oldest first."""
        ...


class OutputRule(Protocol):
    """Changes the relays the strategy asked for, from the inputs (the switch)."""

    def outputs(
        self, desired: Mapping[Relay, bool], inputs: InputReading | None
    ) -> dict[Relay, bool]: ...


class HoldAllOff:
    """Keeps every relay off."""

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        return dict.fromkeys(Relay, False)


class Core:
    def __init__(
        self,
        settings: CoreSettings,
        hardware: Hardware,
        db: Database,
        strategy: ControlStrategy | None = None,
        supervisor: Supervisor | None = None,
        humidity_offsets: Mapping[str, float] | None = None,
        tasks: Sequence[TaskSpec] = (),
        *,
        events: EventLog | None = None,
        monitor: Monitor | None = None,
        outputs: OutputRule | None = None,
        running: bool = True,
    ) -> None:
        self.settings = settings
        self.hardware = hardware
        self.db = db
        self.strategy: ControlStrategy = strategy or HoldAllOff()
        self.humidity_offsets = dict(humidity_offsets or {})
        """Percent RH added to the readings of ``climate`` and ``climate_external``."""
        self.status = CabinetStatus(running=running)
        self.events = events or EventLog(db)
        self.feed = self.events.feed
        """Tells the browsers that watch what changed (the event log shares it)."""
        self.monitor = monitor
        self.outputs = outputs
        self._desired = dict.fromkeys(Relay, False)
        """What the strategy asked for, before the output rule."""
        self._supervisor = supervisor or Supervisor(on_crash=self._report_crash)
        self._tasks = list(tasks)
        """More tasks to keep running next to measure, control and store."""
        self._health: dict[str, SensorHealth] = {}
        self._waiting: set[str] = set()
        """Sensors without a value that do not count as failed yet (logged once)."""
        self._measured = asyncio.Event()
        self._first_measurement = asyncio.Event()
        self._relay_lock = asyncio.Lock()

    # --- lifecycle --------------------------------------------------------------------

    def add_task(self, task: TaskSpec) -> None:
        """One more task to keep running next to the core's own (before :meth:`run`)."""
        self._tasks.append(task)

    async def run(self, stop: asyncio.Event) -> None:
        """Run until ``stop`` is set. The relays are off before and after."""
        await self._switch_all_off("startup")
        tasks = [
            TaskSpec("measure", self._measure_loop),
            TaskSpec("control", self._control_loop),
            TaskSpec("store", self._store_loop),
        ]
        if self.hardware.inputs is not None:
            tasks.append(TaskSpec("inputs", self._inputs_loop))
        try:
            await self._supervisor.run([*tasks, *self._tasks], stop)
        finally:
            await self._switch_all_off("shutdown")

    async def _report_crash(self, task: str, exc: BaseException) -> None:
        await self.events.emit(
            "task_crashed", "warning", f"{type(exc).__name__}: {exc}", {"task": task}
        )

    # --- measure ------------------------------------------------------------------------

    async def _measure_loop(self) -> None:
        while True:
            await self.measure_once()
            await asyncio.sleep(self.settings.measure_interval_s)

    async def measure_once(self) -> None:
        """Read every sensor once and update the status."""
        hw, status = self.hardware, self.status
        status.climate = self._calibrated(CLIMATE, await self._read(CLIMATE, hw.climate.read()))
        if hw.climate_external is not None:
            external = await self._read(CLIMATE_EXTERNAL, hw.climate_external.read())
            status.climate_external = self._calibrated(CLIMATE_EXTERNAL, external)
        if hw.meat_probes is not None:
            meat = await self._read("meat_probes", hw.meat_probes.read())
            status.meat = meat if meat is not None else (None,) * hw.meat_probes.channels
        status.weights = tuple(
            [await self._read(f"scale_{i}", scale.read()) for i, scale in enumerate(hw.scales, 1)]
        )
        if hw.current_sensor is not None:
            status.compressor_current = await self._read("current_sensor", hw.current_sensor.read())
        status.measured_at = time.time()
        await self._set_safe_state_reason(CLIMATE_SENSOR_FAILED, CLIMATE in status.failed_sensors)
        await self._set_safe_state_reason(MEASUREMENTS_STALE, False)
        logger.debug(
            "Measured climate=%s external=%s meat=%s weights=%s current=%s",
            status.climate,
            status.climate_external,
            status.meat,
            status.weights,
            status.compressor_current,
        )
        self.feed.status_changed()
        self._measured.set()
        self._first_measurement.set()

    async def _read[T](self, sensor: str, reading: Awaitable[T]) -> T | None:
        health = self._health.setdefault(
            sensor, SensorHealth(self.settings.sensor_failure_threshold)
        )
        try:
            value = await asyncio.wait_for(reading, timeout=self.settings.sensor_timeout_s)
        except SensorWaitingError as exc:
            if sensor not in self._waiting:
                self._waiting.add(sensor)
                logger.info("Waiting for %s: %s", sensor, exc)
            return None  # no failure yet
        except (SensorError, TimeoutError) as exc:
            reason = str(exc) or type(exc).__name__
            logger.warning("Reading %s failed: %s", sensor, reason)
            if health.failure():
                self.status.failed_sensors.add(sensor)
                severity: Severity = "alarm" if sensor == CLIMATE else "warning"
                await self.events.emit("sensor_failed", severity, reason, {"sensor": sensor})
            return None
        self._waiting.discard(sensor)
        if health.success():
            self.status.failed_sensors.discard(sensor)
            await self.events.emit("sensor_recovered", "info", data={"sensor": sensor})
        return value

    async def _inputs_loop(self) -> None:
        while True:
            await self.read_inputs()
            await asyncio.sleep(self.settings.input_interval_s)

    async def read_inputs(self) -> None:
        """Read switch, UPS and power monitor; apply the output rule if the switch changed."""
        assert self.hardware.inputs is not None
        reading = await self._read("inputs", self.hardware.inputs.read())
        if reading is None:
            return
        previous, self.status.inputs = self.status.inputs, reading
        if reading != previous:
            self.feed.status_changed()
        changed = previous is None or previous.switch_closed != reading.switch_closed
        if changed and self.outputs is not None and not self.status.safe_state:
            await self._switch_to(self._wanted(), "switch")

    def _calibrated(self, sensor: str, reading: ClimateReading | None) -> ClimateReading | None:
        offset = self.humidity_offsets.get(sensor, 0.0)
        if reading is None or not offset:
            return reading
        humidity = min(100.0, max(0.0, reading.humidity + offset))
        return dataclasses.replace(reading, humidity=humidity)

    async def _set_safe_state_reason(self, reason: str, active: bool) -> None:
        """Add or remove a reason for the safe state and act on the transition."""
        reasons = self.status.safe_state_reasons
        was_safe = bool(reasons)
        if active:
            reasons.add(reason)
        else:
            reasons.discard(reason)
        if reasons and not was_safe:
            await self._switch_all_off("safe_state")
            reason_list: list[JsonValue] = [*sorted(reasons)]
            data: dict[str, JsonValue] = {"reasons": reason_list}
            await self.events.emit("safe_state_entered", "alarm", data=data)
        elif not reasons and was_safe:
            await self.events.emit("safe_state_left", "info")

    # --- control ------------------------------------------------------------------------

    def stale_after_s(self) -> float:
        """Longest time without a measurement round before the safe state kicks in."""
        hw = self.hardware
        reads = 1 + (hw.climate_external is not None) + (hw.meat_probes is not None)
        reads += len(hw.scales) + (hw.current_sensor is not None)
        return 3 * self.settings.measure_interval_s + reads * self.settings.sensor_timeout_s

    async def _control_loop(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self._measured.wait(), timeout=self.stale_after_s())
            except TimeoutError:
                logger.error("No measurement for %.0f s", self.stale_after_s())
                await self._set_safe_state_reason(MEASUREMENTS_STALE, True)
                continue
            self._measured.clear()
            await self.control_once()

    async def control_once(self) -> None:
        """Apply the strategy's decision once (not in the safe state and not while
        stopped), then let the monitor look at the cabinet."""
        if self.status.safe_state:
            pass
        elif self.status.running:
            await self._apply(self.strategy.decide(self.status), "control")
            if isinstance(self.strategy, EventSource):
                for event in self.strategy.take_events():
                    await self.events.emit(event.kind, event.severity, event.message, event.data)
        else:  # stopped: what the switch and the light button ask for, e.g. after the safe state
            await self._switch_to(self._wanted(), "stopped")
        if self.monitor is not None:
            for event in self.monitor.check(self.status):
                await self.events.emit(event.kind, event.severity, event.message, event.data)

    async def _apply(self, desired: Mapping[Relay, bool], reason: str) -> None:
        """What the strategy asked for (relays not listed stay), through the output rule."""
        self._desired.update(desired)
        await self._switch_to(self._wanted(), reason)

    def _wanted(self) -> dict[Relay, bool]:
        desired = dict(self._desired)
        if self.status.manual_light or self.status.camera_light:
            desired[Relay.LIGHT] = True
        if self.outputs is None:
            return desired
        return self.outputs.outputs(desired, self.status.inputs)

    async def set_manual_light(self, on: bool) -> None:
        """The light button: hold the light on, or give it back to the timer."""
        self.status.manual_light = on
        self.feed.status_changed()
        if not self.status.safe_state:
            await self._switch_to(self._wanted(), "light_button")

    async def set_camera_light(self, on: bool) -> None:
        """The light for a picture of the timelapse; off again, the light goes back to
        what the timer, the light button and the switch ask for (it stays on if it was)."""
        self.status.camera_light = on
        self.feed.status_changed()
        if not self.status.safe_state:
            await self._switch_to(self._wanted(), "timelapse")

    async def set_running(self, running: bool, source: str) -> None:
        """Start or stop the control (Pi-Ager ``status_pi_ager``); ``source`` says who."""
        if running == self.status.running:
            return
        self.status.running = running
        where = SOURCES.get(source, source)
        if running:
            if isinstance(self.strategy, Restartable):
                self.strategy.restart()
            logger.info("Control started (%s)", source)
            await self.events.emit(
                "control_started", "info", f"Regelung gestartet ({where}).", {"source": source}
            )
            return
        self._desired = dict.fromkeys(Relay, False)
        if not self.status.safe_state:
            await self._switch_to(self._wanted(), "stopped")
        if isinstance(self.strategy, Restartable):
            self.strategy.stop()
        if isinstance(self.strategy, EventSource):
            for event in self.strategy.take_events():
                await self.events.emit(event.kind, event.severity, event.message, event.data)
        logger.info("Control stopped (%s)", source)
        await self.events.emit(
            "control_stopped",
            "info",
            f"Regelung angehalten ({where}): Relais aus, Licht-Taste und Schalter wirken weiter.",
            {"source": source},
        )

    async def _switch_to(self, desired: Mapping[Relay, bool], reason: str) -> None:
        async with self._relay_lock:
            relays = self.hardware.relays
            changes = []
            for relay, on in desired.items():
                if relays.states()[relay] != on:
                    await relays.set(relay, on)
                    changes.append((relay, on))
            self.status.relays = dict(relays.states())
        await self._record_relay_changes(changes, reason)

    async def _switch_all_off(self, reason: str) -> None:
        self._desired = dict.fromkeys(Relay, False)
        async with self._relay_lock:
            relays = self.hardware.relays
            changes = [(relay, False) for relay, on in relays.states().items() if on]
            await relays.all_off()
            self.status.relays = dict(relays.states())
        await self._record_relay_changes(changes, reason)

    async def _record_relay_changes(self, changes: list[tuple[Relay, bool]], reason: str) -> None:
        if not changes:
            return
        self.feed.status_changed()
        for relay, on in changes:
            logger.info("Relay %s %s (%s)", relay, "on" if on else "off", reason)
        ts = int(time.time())

        def record(conn: sqlite3.Connection) -> None:
            for relay, on in changes:
                history.add_relay_change(conn, relay, on, reason, ts)

        try:
            await self.db.write(record)
        except Exception:
            logger.exception("Could not store relay changes %s", changes)

    # --- store --------------------------------------------------------------------------

    async def _store_loop(self) -> None:
        await self._first_measurement.wait()
        while True:
            await self.store_once()
            await asyncio.sleep(self.settings.store_interval_s)

    async def store_once(self) -> None:
        """Write the latest values to the database (raises if that fails) and hand them
        to the feed."""
        measurement = self.snapshot()
        if measurement is not None:
            await self.db.write(lambda conn: history.add_measurement(conn, measurement))
            self.feed.measurement(measurement)

    def snapshot(self) -> Measurement | None:
        status = self.status
        if status.measured_at is None:
            return None
        climate, external = status.climate, status.climate_external
        meat = (*status.meat, None, None, None, None)
        weights = (*status.weights, None, None)
        strategy = self.strategy
        setpoints, defrosting = None, None
        if isinstance(strategy, SetpointSource):
            setpoints = strategy.setpoints
            defrosting = 1.0 if strategy.defrosting else 0.0
        return Measurement(
            ts=int(status.measured_at),
            temperature=climate.temperature if climate else None,
            humidity=climate.humidity if climate else None,
            temperature_ext=external.temperature if external else None,
            humidity_ext=external.humidity if external else None,
            meat_1=meat[0],
            meat_2=meat[1],
            meat_3=meat[2],
            meat_4=meat[3],
            weight_1=weights[0],
            weight_2=weights[1],
            compressor_current=status.compressor_current,
            setpoint_temperature=setpoints[0] if setpoints else None,
            setpoint_humidity=setpoints[1] if setpoints else None,
            defrosting=defrosting,
        )
