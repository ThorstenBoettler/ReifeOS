# SPDX-License-Identifier: GPL-3.0-only
"""A simulated aging cabinet.

Good enough to develop and test the control logic without a Raspberry Pi, not a
physical model of a real fridge. Each quantity follows a first-order equation whose
inputs are the relay states:

* temperature drifts towards the room temperature, the running compressor pulls it
  towards the evaporator temperature, the heater adds a constant rate, the exhaust fan
  exchanges air with the room;
* relative humidity rises through moisture released by the meat and the humidifier,
  falls through the dehumidifier and condensation while the compressor runs, and the
  exhaust fan and leaks pull it towards the room humidity;
* core temperatures of the meat follow the cabinet temperature with a delay;
* the meat on the scales loses weight faster the drier the air is;
* the current sensor measures the running compressor; a fault
  (:class:`~reifeos.config.CompressorFault`) lets it not start or not stop;
* switch, UPS and power monitor, a broken humidifier and the compressor fault can be
  changed while the service runs (:mod:`reifeos.hardware.simulator_control`).

Between two relay changes the inputs are constant, so every step uses the exact
solution of the linear equations; sub-steps of at most a minute keep the coupling
between temperature, meat and weight accurate. Time can run faster than real time
(``speed``) for quick runs of whole aging programs.
"""

import asyncio
import logging
import math
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from types import MappingProxyType

from reifeos.config import CompressorFault
from reifeos.hardware.interfaces import (
    CameraError,
    ClimateReading,
    DisplayCabinet,
    DisplayValues,
    Hardware,
    InputReading,
    Relay,
    SensorError,
)
from reifeos.hardware.simulator_control import SimulatorControlError, read_control

logger = logging.getLogger(__name__)

MAX_STEP_S = 60.0


@dataclass(frozen=True, slots=True)
class CabinetParameters:
    ambient_temperature: float = 20.0
    ambient_humidity: float = 55.0
    evaporator_temperature: float = -15.0
    tau_leak_s: float = 2 * 3600
    """Time constant of the temperature drift towards the room."""
    tau_cooling_s: float = 3600
    heating_rate: float = 0.3 / 60
    """Kelvin per second while the heater is on."""
    tau_exhaust_s: float = 30 * 60
    tau_humidity_leak_s: float = 4 * 3600
    meat_moisture_rate: float = 2.0 / 3600
    """Percent RH per second released by the meat."""
    humidifier_rate: float = 0.5 / 60
    dehumidifier_rate: float = 0.3 / 60
    condensation_rate: float = 0.2 / 60
    """Percent RH per second removed at the evaporator while the compressor runs."""
    tau_meat_s: float = 1.5 * 3600
    weight_loss_per_hour: float = 0.004
    """Relative weight loss per hour in completely dry air."""
    initial_weights: tuple[float, ...] = (1500.0, 2500.0)
    temperature_noise: float = 0.05
    humidity_noise: float = 0.3
    weight_noise: float = 0.5
    compressor_current: float = 1.4
    """Amperes while the compressor runs."""
    current_noise: float = 0.02


@dataclass(slots=True)
class CabinetState:
    temperature: float
    humidity: float
    meat: list[float]
    weights: list[float]


def _relax(value: float, target: float, rate: float, dt: float) -> float:
    """Exact solution of dx/dt = rate * (target - x) after dt seconds."""
    return target + (value - target) * math.exp(-rate * dt)


@dataclass
class SimulatedCabinet:
    """The physical state of the simulated cabinet and its simulated devices."""

    parameters: CabinetParameters = field(default_factory=CabinetParameters)
    meat_probe_count: int = 4
    scale_count: int = 2
    noise: bool = False
    seed: int | None = None
    speed: float = 1.0
    clock: Callable[[], float] = time.monotonic
    started_at: float = field(default_factory=time.time)
    """Unix time at the start of the simulation, the base of :meth:`wall_time`."""
    compressor_fault: CompressorFault = CompressorFault.NONE
    humidifier_fault: bool = False
    """The humidifier relay switches, but no moisture comes out."""
    control_file: Path | None = None
    """Inputs and faults to change while running (``reifeos simulate``)."""

    def __post_init__(self) -> None:
        p = self.parameters
        self.state = CabinetState(
            temperature=p.ambient_temperature,
            humidity=p.ambient_humidity,
            meat=[p.ambient_temperature] * self.meat_probe_count,
            weights=[
                p.initial_weights[i % len(p.initial_weights)] for i in range(self.scale_count)
            ],
        )
        self.relays: dict[Relay, bool] = dict.fromkeys(Relay, False)
        self.elapsed_s = 0.0
        self._random = random.Random(self.seed)
        self._failed: set[str] = set()
        self.tare_offsets = [0.0] * self.scale_count
        self._last_clock = self.clock()
        self.inputs = InputReading()
        self.buzzer_on = False
        self.beeps = 0
        """How often the buzzer was switched on."""
        self._configured_fault = self.compressor_fault
        self._control_stamp: tuple[int, int, int] | None = None

    # --- time ----------------------------------------------------------------

    def update(self) -> None:
        """Advance the model to "now" according to the clock and the speed factor."""
        now = self.clock()
        self.advance((now - self._last_clock) * self.speed)
        self._last_clock = now

    def now(self) -> float:
        """Simulated seconds since the start (follows ``speed`` and :meth:`advance`)."""
        self.update()
        return self.elapsed_s

    def wall_time(self) -> float:
        """Unix time in the simulation: the start plus the simulated seconds since then."""
        return self.started_at + self.now()

    def advance(self, seconds: float) -> None:
        """Advance the model by ``seconds`` of simulated time with the current relays."""
        remaining = max(0.0, seconds)
        while remaining > 0:
            dt = min(remaining, MAX_STEP_S)
            self._step(dt)
            remaining -= dt
            self.elapsed_s += dt

    def compressor_running(self) -> bool:
        """Whether the compressor runs: its relay, unless it is faulty."""
        match self.compressor_fault:
            case CompressorFault.NO_START:
                return False
            case CompressorFault.NO_STOP:
                return True
        return self.relays[Relay.COOLING]

    def _step(self, dt: float) -> None:
        p, s, on = self.parameters, self.state, self.relays
        cooling, heating = self.compressor_running(), on[Relay.HEATING]
        exhaust = on[Relay.EXHAUST_FAN]

        # temperature: dT/dt = sum of rate_i * (target_i - T) + heating
        rate = 1 / p.tau_leak_s
        weighted = p.ambient_temperature / p.tau_leak_s
        if cooling:
            rate += 1 / p.tau_cooling_s
            weighted += p.evaporator_temperature / p.tau_cooling_s
        if exhaust:
            rate += 1 / p.tau_exhaust_s
            weighted += p.ambient_temperature / p.tau_exhaust_s
        if heating:
            weighted += p.heating_rate
        previous_temperature = s.temperature
        s.temperature = _relax(s.temperature, weighted / rate, rate, dt)

        # humidity: same form, sources and sinks as constant rates
        rate = 1 / p.tau_humidity_leak_s
        weighted = p.ambient_humidity / p.tau_humidity_leak_s + p.meat_moisture_rate
        if exhaust:
            rate += 1 / p.tau_exhaust_s
            weighted += p.ambient_humidity / p.tau_exhaust_s
        if on[Relay.HUMIDIFIER] and not self.humidifier_fault:
            weighted += p.humidifier_rate
        if on[Relay.DEHUMIDIFIER]:
            weighted -= p.dehumidifier_rate
        if cooling:
            weighted -= p.condensation_rate
        s.humidity = min(100.0, max(0.0, _relax(s.humidity, weighted / rate, rate, dt)))

        # meat follows the mean cabinet temperature of this step
        mean_temperature = (previous_temperature + s.temperature) / 2
        s.meat = [_relax(m, mean_temperature, 1 / p.tau_meat_s, dt) for m in s.meat]

        dryness = 1 - s.humidity / 100
        factor = math.exp(-p.weight_loss_per_hour * dryness * dt / 3600)
        s.weights = [w * factor for w in s.weights]

    # --- inputs and faults changed while running -------------------------------------

    def poll_control(self) -> None:
        """Take over a changed control file (cheap if it did not change)."""
        if self.control_file is None:
            return
        try:
            info = self.control_file.stat()
        except FileNotFoundError:
            stamp = None
        except OSError as exc:
            logger.warning("Simulator control file %s: %s", self.control_file, exc)
            return
        else:
            stamp = (info.st_ino, info.st_mtime_ns, info.st_size)  # a new file per write
        if stamp == self._control_stamp:
            return
        self._control_stamp = stamp  # a broken file is reported once, not on every poll
        try:
            control = read_control(self.control_file)
        except SimulatorControlError as exc:
            logger.warning("Simulator control file ignored: %s", exc)
            return
        self.update()  # what happened until now happened with the old faults
        self.inputs = InputReading(
            switch_closed=control.switch_closed,
            battery_low=control.battery_low,
            power_failed=control.power_failed,
        )
        self.humidifier_fault = control.humidifier_broken
        fault = control.compressor_fault
        self.compressor_fault = self._configured_fault if fault is None else fault
        logger.info(
            "Simulator: switch %s, UPS battery %s, power %s, humidifier %s, compressor %s",
            "closed" if control.switch_closed else "open",
            "low" if control.battery_low else "ok",
            "failed" if control.power_failed else "ok",
            "broken" if control.humidifier_broken else "ok",
            self.compressor_fault,
        )

    # --- failures -----------------------------------------------------------------

    def fail(self, device: str) -> None:
        """Let a device fail, e.g. ``"climate"``, ``"scale_1"`` or ``"display"``."""
        self._failed.add(device)

    def repair(self, device: str) -> None:
        self._failed.discard(device)

    def check(self, device: str) -> None:
        if device in self._failed:
            raise SensorError(f"simulated failure of {device}")

    def jitter(self, value: float, sigma: float) -> float:
        return value + self._random.gauss(0, sigma) if self.noise else value


class SimClimateSensor:
    def __init__(self, cabinet: SimulatedCabinet, *, external: bool = False) -> None:
        self._cabinet = cabinet
        self._external = external
        self._device = "climate_external" if external else "climate"

    async def read(self) -> ClimateReading:
        cab = self._cabinet
        cab.check(self._device)
        cab.update()
        p = cab.parameters
        if self._external:
            temperature, humidity = p.ambient_temperature, p.ambient_humidity
        else:
            temperature, humidity = cab.state.temperature, cab.state.humidity
        return ClimateReading(
            temperature=round(cab.jitter(temperature, p.temperature_noise), 2),
            humidity=round(min(100.0, max(0.0, cab.jitter(humidity, p.humidity_noise))), 1),
        )


class SimRelayBoard:
    def __init__(self, cabinet: SimulatedCabinet) -> None:
        self._cabinet = cabinet

    async def set(self, relay: Relay, on: bool) -> None:
        # integrate up to now with the old state before switching
        self._cabinet.update()
        self._cabinet.relays[relay] = on

    def states(self) -> Mapping[Relay, bool]:
        return MappingProxyType(self._cabinet.relays)

    async def all_off(self) -> None:
        for relay in Relay:
            await self.set(relay, False)


class SimMeatProbes:
    def __init__(self, cabinet: SimulatedCabinet) -> None:
        self._cabinet = cabinet

    @property
    def channels(self) -> int:
        return self._cabinet.meat_probe_count

    async def read(self) -> tuple[float | None, ...]:
        cab = self._cabinet
        cab.check("meat_probes")
        cab.update()
        sigma = cab.parameters.temperature_noise
        return tuple(round(cab.jitter(m, sigma), 1) for m in cab.state.meat)


class SimScale:
    def __init__(self, cabinet: SimulatedCabinet, index: int) -> None:
        self._cabinet = cabinet
        self._index = index

    async def read(self) -> float:
        cab = self._cabinet
        cab.check(f"scale_{self._index + 1}")
        cab.update()
        raw = cab.jitter(cab.state.weights[self._index], cab.parameters.weight_noise)
        return round(raw - cab.tare_offsets[self._index], 1)

    async def tare(self) -> None:
        cab = self._cabinet
        cab.check(f"scale_{self._index + 1}")
        cab.update()
        cab.tare_offsets[self._index] = cab.state.weights[self._index]


class SimDisplay:
    """Looks at the values every ``refresh_s`` like the real display; has no buttons."""

    def __init__(self, cabinet: SimulatedCabinet, refresh_s: float = 3.0) -> None:
        self._cabinet = cabinet
        self.refresh_s = refresh_s
        self.last: DisplayValues | None = None

    async def run(self, cabinet: DisplayCabinet) -> None:
        while True:
            self._cabinet.check("display")
            self.last = cabinet.display_values()
            await asyncio.sleep(self.refresh_s)


class SimCurrentSensor:
    def __init__(self, cabinet: SimulatedCabinet) -> None:
        self._cabinet = cabinet

    async def read(self) -> float:
        cab = self._cabinet
        cab.check("current_sensor")
        cab.update()
        p = cab.parameters
        current = p.compressor_current if cab.compressor_running() else 0.0
        return round(abs(cab.jitter(current, p.current_noise)), 2)


class SimInputs:
    def __init__(self, cabinet: SimulatedCabinet) -> None:
        self._cabinet = cabinet

    async def read(self) -> InputReading:
        self._cabinet.check("inputs")
        self._cabinet.poll_control()
        return self._cabinet.inputs


class SimBuzzer:
    def __init__(self, cabinet: SimulatedCabinet) -> None:
        self._cabinet = cabinet

    async def set(self, on: bool) -> None:
        cab = self._cabinet
        if on and not cab.buzzer_on:
            cab.beeps += 1
        cab.buzzer_on = on


class SimCamera:
    def __init__(self, cabinet: SimulatedCabinet) -> None:
        self._cabinet = cabinet

    async def snapshot(self, *, fresh: bool = False) -> bytes:
        try:
            self._cabinet.check("camera")
        except SensorError as exc:
            raise CameraError("Die simulierte Webcam ist ausgefallen.") from exc
        return (resources.files("reifeos.hardware") / "simulator_camera.jpg").read_bytes()


def build_simulated_hardware(
    cabinet: SimulatedCabinet,
    *,
    external_sensor: bool = True,
    display: bool = True,
    camera: bool = True,
    current_sensor: bool = True,
    inputs: bool = True,
    buzzer: bool = True,
) -> Hardware:
    """Wire up simulated devices around ``cabinet``."""
    return Hardware(
        climate=SimClimateSensor(cabinet),
        relays=SimRelayBoard(cabinet),
        climate_external=SimClimateSensor(cabinet, external=True) if external_sensor else None,
        meat_probes=SimMeatProbes(cabinet) if cabinet.meat_probe_count else None,
        scales=tuple(SimScale(cabinet, i) for i in range(cabinet.scale_count)),
        display=SimDisplay(cabinet) if display else None,
        camera=SimCamera(cabinet) if camera else None,
        current_sensor=SimCurrentSensor(cabinet) if current_sensor else None,
        inputs=SimInputs(cabinet) if inputs else None,
        buzzer=SimBuzzer(cabinet) if buzzer else None,
        clock=cabinet.now,
        wall_clock=cabinet.wall_time,
    )
