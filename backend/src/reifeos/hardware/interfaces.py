# SPDX-License-Identifier: GPL-3.0-only
"""Interfaces between the core and the hardware.

The core only talks to these protocols. There are two implementations:

* :mod:`reifeos.hardware.simulator`: a simulated cabinet for the PC, CI and tests,
* the real drivers for the Raspberry Pi: relays, inputs and buzzer in
  :mod:`reifeos.hardware.gpio`, climate sensors in :mod:`reifeos.hardware.climate` and,
  over Bluetooth, :mod:`reifeos.hardware.mithermometer`, meat
  probes and current sensor in :mod:`reifeos.hardware.mcp3204`, scales in
  :mod:`reifeos.hardware.hx711`, the display in :mod:`reifeos.display` with
  :mod:`reifeos.hardware.nextion`, the webcam in :mod:`reifeos.hardware.webcam` with
  :mod:`reifeos.hardware.v4l2`.

All methods are ``async``: real drivers do blocking I/O (I2C, SPI, HX711 bit-banging)
and run it in a worker thread, so the event loop never stalls. Switching a GPIO line is
a single ioctl of a few microseconds and runs directly.

A failing sensor raises :class:`SensorError`. It never returns made-up values; the core
decides what to do (see step 1.5: safe state and alarm after repeated failures).
"""

import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol


class SensorError(Exception):
    """A sensor could not be read (missing, bus error, checksum error, implausible value)."""


class SensorWaitingError(SensorError):
    """No value right now, but that is no failure yet: the core leaves the value empty and
    does not count it (the MiThermometer while nothing was received for less than the time
    set for the warning)."""


class SensorStartingError(SensorWaitingError):
    """No value yet, the sensor is still starting up (the MiThermometer in its first
    minutes after the start of the service)."""


class HardwareUnavailableError(RuntimeError):
    """The configured hardware cannot be used (not on a Pi, missing device, no access)."""


class CameraError(Exception):
    """The webcam gave no picture (the text is for people, in German)."""


class Relay(StrEnum):
    """The switchable outputs of the cabinet, named like their function."""

    COOLING = "cooling"
    HEATING = "heating"
    HUMIDIFIER = "humidifier"
    DEHUMIDIFIER = "dehumidifier"
    CIRCULATION_FAN = "circulation_fan"
    EXHAUST_FAN = "exhaust_fan"
    LIGHT = "light"
    UV = "uv"


@dataclass(frozen=True, slots=True)
class ClimateReading:
    temperature: float
    """Degrees Celsius."""
    humidity: float
    """Relative humidity in percent."""
    battery_v: float | None = None
    """Battery voltage of a wireless sensor (the MiThermometer), else ``None``."""


class ClimateSensor(Protocol):
    """Temperature and humidity sensor (SHT3x, SHT4x, SHT85, AHT, MiThermometer)."""

    async def read(self) -> ClimateReading: ...


class RelayBoard(Protocol):
    """All relays of the cabinet."""

    async def set(self, relay: Relay, on: bool) -> None: ...

    def states(self) -> Mapping[Relay, bool]:
        """Current state of every relay."""
        ...

    async def all_off(self) -> None:
        """Switch everything off: the safe state of the cabinet."""
        ...


@dataclass(frozen=True, slots=True)
class InputReading:
    """The three inputs Pi-Ager watches, each by what it means (step 2.7)."""

    switch_closed: bool = False
    """The manual switch, usually a door contact: closed connects the input to ground."""
    battery_low: bool = False
    """The UPS reports a low battery."""
    power_failed: bool = False
    """The power monitor reports that the mains supply failed."""


class Inputs(Protocol):
    """Switch, UPS and power monitor (GPIO 22, 11 and 26 in Pi-Ager)."""

    async def read(self) -> InputReading: ...


class Buzzer(Protocol):
    """The piezo buzzer for alarms (GPIO 13 in Pi-Ager)."""

    async def set(self, on: bool) -> None: ...


class CurrentSensor(Protocol):
    """Current transducer on the compressor's supply line (LEM HO 6-P in Pi-Ager, on the
    fourth channel of the meat probes' MCP3204)."""

    async def read(self) -> float:
        """Current through the compressor in amperes (RMS)."""
        ...


class MeatProbes(Protocol):
    """Up to four core temperature probes (MCP3204 with NTCs in the original)."""

    @property
    def channels(self) -> int: ...

    async def read(self) -> tuple[float | None, ...]:
        """Temperature per channel in degrees Celsius, ``None`` where nothing is plugged in."""
        ...


class Scale(Protocol):
    """A load cell with HX711."""

    async def read(self) -> float:
        """Weight in grams."""
        ...

    async def tare(self) -> None: ...


@dataclass(frozen=True, slots=True)
class DisplayProgram:
    """The running aging program, as the display shows it."""

    name: str
    day: int
    """From 1."""
    days: int


@dataclass(frozen=True, slots=True)
class DisplayProblem:
    """Something the person at the cabinet should know now (ReifeOS' own pages)."""

    kind: str
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class DisplayOptions:
    """When the display goes dark (ReifeOS' own pages)."""

    dark_after_s: int = 60
    """Seconds without a touch, 0 for never."""


@dataclass(frozen=True, slots=True)
class DisplayValues:
    """What the display shows, as the service sees it right now (step 2.10)."""

    running: bool = True
    """The control runs (Pi-Ager ``status_pi_ager``); stopped, Pi-Ager shows ``--.-``."""
    temperature: float | None = None
    """Mean temperature in the cabinet, as Pi-Ager shows it (``temperature_avg``)."""
    humidity: float | None = None
    """Mean humidity in the cabinet (Pi-Ager ``humidity_avg``)."""
    humidity_abs: float | None = None
    """Absolute humidity of the means, g/m³ (Pi-Ager ``humidity_abs_avg``)."""
    temperature_setpoint: float | None = None
    humidity_setpoint: float | None = None
    mode: int | None = None
    """Mode of the climate control, 0 to 4 as in Pi-Ager."""
    external_sensor: bool = False
    """An external climate sensor is configured (Pi-Ager ``secondsensortype`` > 0)."""
    temperature_external: float | None = None
    humidity_external: float | None = None
    humidity_abs_external: float | None = None
    meat: tuple[float | None, ...] = ()
    """Meat probes 1 to 4, ``None`` where there is none or it failed."""
    weights: tuple[float | None, ...] = ()
    """One per configured scale, grams; ``None`` if it failed."""
    relays: Mapping[Relay, bool] = field(default_factory=dict)
    light: bool = False
    """The light is held on by hand, here or in the browser."""
    program: DisplayProgram | None = None
    """The running aging program (only ReifeOS' own pages show it)."""
    problem: DisplayProblem | None = None
    """What needs attention, the most urgent first (only on ReifeOS' own pages)."""


class DisplayCabinet(Protocol):
    """What the display may see and do in the running service."""

    def display_values(self) -> DisplayValues: ...

    async def set_light(self, on: bool) -> None:
        """The light button: on, or back to the timer."""
        ...

    async def set_running(self, running: bool) -> None:
        """Start or stop the control; stopping also stops an aging program."""
        ...

    async def program_running(self) -> bool:
        """An aging program runs (then the display does not change the setpoints)."""
        ...

    async def save_setpoints(self, temperature: float, humidity: float, mode: int) -> bool:
        """New setpoints and mode; ``False`` (nothing saved) while a program runs."""
        ...

    async def display_options(self) -> DisplayOptions:
        """When the display goes dark, as stored."""
        ...

    async def save_display_options(self, options: DisplayOptions) -> None: ...


class Display(Protocol):
    """The touch display in the cabinet door (Nextion, as in Pi-Ager)."""

    async def run(self, cabinet: DisplayCabinet) -> None:
        """Show the cabinet and react to the buttons until cancelled."""
        ...


class Camera(Protocol):
    async def snapshot(self, *, fresh: bool = False) -> bytes:
        """A current picture as JPEG; raises :class:`CameraError`.

        It may be one that another caller is waiting for already, begun a moment ago; with
        ``fresh`` it is begun now, for instance because the light was just turned on.
        """
        ...


@dataclass(frozen=True, slots=True)
class Hardware:
    """Everything the core can talk to. Optional parts are ``None`` or empty."""

    climate: ClimateSensor
    relays: RelayBoard
    climate_external: ClimateSensor | None = None
    meat_probes: MeatProbes | None = None
    scales: tuple[Scale, ...] = ()
    display: Display | None = None
    camera: Camera | None = None
    current_sensor: CurrentSensor | None = None
    """Tells whether the compressor really runs (step 2.5)."""
    inputs: Inputs | None = None
    buzzer: Buzzer | None = None
    jobs: Mapping[str, Callable[[], Awaitable[None]]] = field(default_factory=dict)
    """Work a driver needs done all the time, by name, run by the service next to the
    core: the Bluetooth scan for the MiThermometer (step 2.11)."""
    clock: Callable[[], float] = time.monotonic
    """Seconds in the cabinet's time, for the timers of the control: real time on the
    Pi, simulated time with the simulator (which can run in time-lapse)."""
    wall_clock: Callable[[], float] = time.time
    """Unix time in the cabinet's time, for the timers that switch at a time of day
    (light and UV light); with the simulator it runs in time-lapse as well."""
