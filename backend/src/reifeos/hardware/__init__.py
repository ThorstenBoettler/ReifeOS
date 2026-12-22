# SPDX-License-Identifier: GPL-3.0-only
"""Hardware abstraction: interfaces, the simulator and the Raspberry Pi drivers."""

from reifeos.hardware.factory import create_hardware
from reifeos.hardware.interfaces import (
    Buzzer,
    Camera,
    CameraError,
    ClimateReading,
    ClimateSensor,
    CurrentSensor,
    Display,
    DisplayCabinet,
    DisplayValues,
    Hardware,
    HardwareUnavailableError,
    InputReading,
    Inputs,
    MeatProbes,
    Relay,
    RelayBoard,
    Scale,
    SensorError,
)

__all__ = [
    "Buzzer",
    "Camera",
    "CameraError",
    "ClimateReading",
    "ClimateSensor",
    "CurrentSensor",
    "Display",
    "DisplayCabinet",
    "DisplayValues",
    "Hardware",
    "HardwareUnavailableError",
    "InputReading",
    "Inputs",
    "MeatProbes",
    "Relay",
    "RelayBoard",
    "Scale",
    "SensorError",
    "create_hardware",
]
