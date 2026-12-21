# SPDX-License-Identifier: GPL-3.0-only
"""Builds the hardware described by the configuration."""

import dataclasses
import logging
from collections.abc import Mapping

from reifeos import __version__
from reifeos.config import HardwareBackend, Settings
from reifeos.db._common import JsonValue
from reifeos.hardware import gpio
from reifeos.hardware.climate import I2CClimateSensor
from reifeos.hardware.hx711 import Hx711Scale, open_scale, scale_calibration
from reifeos.hardware.i2c import I2CBus
from reifeos.hardware.interfaces import Buzzer, Display, Hardware, Relay, RelayBoard
from reifeos.hardware.mcp3204 import (
    Mcp3204CurrentSensor,
    Mcp3204MeatProbes,
    open_mcp3204,
    probe_setup,
)
from reifeos.hardware.simulator import (
    CabinetParameters,
    SimulatedCabinet,
    build_simulated_hardware,
)
from reifeos.hardware.simulator_control import CONTROL_FILENAME

logger = logging.getLogger(__name__)

type Calibrations = Mapping[str, Mapping[str, JsonValue]]
"""The stored calibrations (``meat_probe_1``, ``scale_1`` ...), as ``calibrations.get_all``."""


class MirroredRelays:
    """Relays that switch a second board along with the first one.

    The simulator with ``gpio_relays``: the simulated cabinet reacts to the relays, and
    the real ones on the GPIO header click along (the buzzer beeps along as well). The
    states are the first board's.
    """

    def __init__(self, primary: RelayBoard, mirror: RelayBoard) -> None:
        self.primary = primary
        self.mirror = mirror

    async def set(self, relay: Relay, on: bool) -> None:
        await self.primary.set(relay, on)
        await self.mirror.set(relay, on)

    def states(self) -> Mapping[Relay, bool]:
        return self.primary.states()

    async def all_off(self) -> None:
        await self.primary.all_off()
        await self.mirror.all_off()


class MirroredBuzzer:
    """A buzzer that switches a second one along, like :class:`MirroredRelays`."""

    def __init__(self, primary: Buzzer, mirror: Buzzer) -> None:
        self.primary = primary
        self.mirror = mirror

    async def set(self, on: bool) -> None:
        await self.primary.set(on)
        await self.mirror.set(on)


def create_simulator(settings: Settings) -> tuple[Hardware, SimulatedCabinet]:
    """The simulated cabinet as configured, plus the cabinet itself for tests."""
    hw, sim = settings.hardware, settings.simulator
    cabinet = SimulatedCabinet(
        parameters=CabinetParameters(
            ambient_temperature=sim.ambient_temperature,
            ambient_humidity=sim.ambient_humidity,
        ),
        meat_probe_count=hw.meat_probes,
        scale_count=hw.scales,
        noise=sim.noise,
        speed=sim.speed,
        compressor_fault=sim.compressor_fault,
        control_file=settings.data_dir / CONTROL_FILENAME,
    )
    hardware = build_simulated_hardware(
        cabinet,
        external_sensor=hw.external_sensor,
        display=hw.display,
        camera=hw.camera,
        current_sensor=hw.current_sensor,
    )
    if sim.real_display:
        hardware = dataclasses.replace(hardware, display=nextion_display(settings))
    if sim.gpio_relays:
        real = gpio.open_gpio_relays(active_low=hw.relays_active_low)
        assert hardware.buzzer is not None
        buzzer = MirroredBuzzer(hardware.buzzer, gpio.open_gpio_buzzer())
        hardware = dataclasses.replace(
            hardware, relays=MirroredRelays(hardware.relays, real), buzzer=buzzer
        )
    return hardware, cabinet


def nextion_display(settings: Settings) -> Display:
    """The Nextion display on the UART (``display_port``)."""
    # the pages use the control's settings, which need this package: import late
    from reifeos.display import NextionDisplay

    hw = settings.hardware
    return NextionDisplay(hw.display_port, hw.display_baudrate, version=__version__)


def create_climate_sensors(settings: Settings) -> tuple[I2CClimateSensor, I2CClimateSensor | None]:
    """The climate sensor in the cabinet and, if configured, the one outside.

    Nothing is opened yet: a missing sensor shows up on the first read, as a failed read
    and an alarm, not as a service that does not start.
    """
    hw = settings.hardware
    bus = I2CBus(hw.i2c_bus)
    internal = I2CClimateSensor(hw.sensor_type, bus, hw.sensor_address)
    external = (
        I2CClimateSensor(hw.external_sensor_type, bus, hw.external_sensor_address)
        if hw.external_sensor
        else None
    )
    return internal, external


def create_raspberry_pi(settings: Settings, calibrations: Calibrations | None = None) -> Hardware:
    """Real sensors, relays and display. Parts without a driver yet are refused by the config.

    ``calibrations`` give the types of the meat probes and the current sensor and the
    calibration of the scales. Without them every probe reads nothing, the current sensor
    is a LEM-HO6P-AC and the scales show raw values. What is missing is logged.
    """
    hw = settings.hardware
    stored = calibrations or {}
    problems: list[str] = []
    climate, external = create_climate_sensors(settings)
    meat_probes: Mcp3204MeatProbes | None = None
    current_sensor: Mcp3204CurrentSensor | None = None
    if hw.meat_probes or hw.current_sensor:
        probes = probe_setup(hw.meat_probes, hw.current_sensor, stored)
        problems.extend(probes.problems)
        adc = open_mcp3204(hw.spi_bus)  # opened on the first reading, like the I2C sensors
        if hw.meat_probes:
            meat_probes = Mcp3204MeatProbes(adc, probes.meat)
        if probes.current is not None:
            current_sensor = Mcp3204CurrentSensor(adc, probes.current)
    scales: list[Hx711Scale] = []
    for number in range(1, hw.scales + 1):
        calibration, problem = scale_calibration(number, stored)
        if problem is not None:
            problems.append(problem)
        scales.append(open_scale(number, calibration))
    relays = gpio.open_gpio_relays(active_low=hw.relays_active_low)
    for problem in problems:
        logger.warning("%s", problem)
    return Hardware(
        climate=climate,
        relays=relays,
        climate_external=external,
        meat_probes=meat_probes,
        scales=tuple(scales),
        display=nextion_display(settings) if hw.display else None,
        current_sensor=current_sensor,
        inputs=gpio.open_gpio_inputs(),
        buzzer=gpio.open_gpio_buzzer(),
    )


def create_hardware(settings: Settings, calibrations: Calibrations | None = None) -> Hardware:
    """The hardware of ``settings.hardware.backend``; ``calibrations`` only matter on the Pi."""
    match settings.hardware.backend:
        case HardwareBackend.SIMULATOR:
            return create_simulator(settings)[0]
        case HardwareBackend.RASPBERRY_PI:
            return create_raspberry_pi(settings, calibrations)
