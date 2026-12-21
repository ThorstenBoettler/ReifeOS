# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos sensor``: read the climate sensors by hand, for wiring and testing on the Pi.

It reads the sensors set in ``[hardware]`` (``sensor_type``, ``external_sensor`` ...)
directly on the I2C bus, whatever ``backend`` says, so a sensor can be checked before
the service is switched to the real hardware.
"""

import time
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import TextIO

from reifeos.config import Settings
from reifeos.hardware import factory
from reifeos.hardware.climate import I2CClimateSensor
from reifeos.hardware.interfaces import ClimateReading, SensorError


def format_reading(reading: ClimateReading) -> str:
    """E.g. ``18,4 °C  72,1 %`` (German decimal comma, like the rest of the user texts)."""
    temperature = f"{reading.temperature:5.1f}".replace(".", ",")
    humidity = f"{reading.humidity:5.1f}".replace(".", ",")
    return f"{temperature} °C  {humidity} %"


def configured_sensors(settings: Settings) -> list[tuple[str, I2CClimateSensor]]:
    internal, external = factory.create_climate_sensors(settings)
    sensors = [("Innen", internal)]
    if external is not None:
        sensors.append(("Außen", external))
    return sensors


def read_all(sensors: Sequence[tuple[str, I2CClimateSensor]], out: TextIO) -> bool:
    """Read every sensor once and print one line each. ``True`` if all of them answered."""
    ok = True
    for label, sensor in sensors:
        try:
            value = format_reading(sensor.read_blocking())
        except SensorError as exc:
            ok = False
            value = f"Fehler: {exc}"
        print(f"{label:<6} {sensor.name}: {value}", file=out)
    return ok


def run(
    settings: Settings,
    *,
    interval: float | None,
    out: TextIO,
    sleep: Callable[[float], None] = time.sleep,
    rounds: int | None = None,
) -> bool:
    """Read once, or every ``interval`` seconds until Ctrl+C (``rounds`` limits it for tests).

    Returns whether the last round reached every sensor.
    """
    sensors = configured_sensors(settings)
    if interval is None:
        return read_all(sensors, out)
    print(f"Lese alle {interval:g} s, Ende mit Ctrl+C.", file=out)
    done, ok = 0, True
    try:
        while True:
            print(datetime.now().strftime("%H:%M:%S"), file=out)
            ok = read_all(sensors, out)
            done += 1
            if rounds is not None and done >= rounds:
                return ok
            sleep(interval)
    except KeyboardInterrupt:
        print(file=out)
        return ok
