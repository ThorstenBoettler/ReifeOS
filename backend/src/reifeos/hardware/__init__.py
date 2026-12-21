# SPDX-License-Identifier: GPL-3.0-only
"""Hardware abstraction: interfaces, the simulator and (from phase 2) the Pi drivers."""

from reifeos.hardware.factory import HardwareUnavailableError, create_hardware
from reifeos.hardware.interfaces import (
    Camera,
    ClimateReading,
    ClimateSensor,
    Display,
    DisplayState,
    Hardware,
    MeatProbes,
    Relay,
    RelayBoard,
    Scale,
    SensorError,
)

__all__ = [
    "Camera",
    "ClimateReading",
    "ClimateSensor",
    "Display",
    "DisplayState",
    "Hardware",
    "HardwareUnavailableError",
    "MeatProbes",
    "Relay",
    "RelayBoard",
    "Scale",
    "SensorError",
    "create_hardware",
]
