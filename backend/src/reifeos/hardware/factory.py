# SPDX-License-Identifier: GPL-3.0-only
"""Builds the hardware described by the configuration."""

from reifeos.config import HardwareBackend, Settings
from reifeos.hardware.interfaces import Hardware, HardwareUnavailableError
from reifeos.hardware.simulator import (
    CabinetParameters,
    SimulatedCabinet,
    build_simulated_hardware,
)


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
    )
    hardware = build_simulated_hardware(
        cabinet,
        external_sensor=hw.external_sensor,
        display=hw.display,
        camera=hw.camera,
    )
    return hardware, cabinet


def create_hardware(settings: Settings) -> Hardware:
    match settings.hardware.backend:
        case HardwareBackend.SIMULATOR:
            return create_simulator(settings)[0]
        case HardwareBackend.RASPBERRY_PI:
            raise HardwareUnavailableError(
                "Die Sensortreiber für den Raspberry Pi kommen ab Schritt 2.2. "
                'Bis dahin bitte hardware.backend = "simulator" verwenden; '
                "die Relais lassen sich schon mit `reifeos relay` testen."
            )
