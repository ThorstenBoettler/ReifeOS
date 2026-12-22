# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos sensor``: read the climate sensors by hand, for wiring and testing on the Pi.

It reads the sensors set in ``[hardware]`` (``sensor_type``, ``external_sensor`` ...)
directly on the I2C bus, whatever ``backend`` says, so a sensor can be checked before
the service is switched to the real hardware. A MiThermometer is received over Bluetooth
by a scan in a thread of its own; that works next to the running service, BlueZ hands
the packets to both.
"""

import asyncio
import concurrent.futures
import contextlib
import threading
import time
from collections.abc import Awaitable, Callable, Iterator, Sequence
from datetime import datetime
from typing import Final, TextIO

from reifeos.config import Settings
from reifeos.hardware import factory
from reifeos.hardware.climate import I2CClimateSensor
from reifeos.hardware.interfaces import ClimateReading, SensorError
from reifeos.hardware.mithermometer import MiThermometer

type HandSensor = I2CClimateSensor | MiThermometer

FIRST_PACKET_WAIT_S: Final = 15.0
"""How long to wait for the MiThermometer's first packet before the first reading."""
POLL_S: Final = 0.1
STOP_TIMEOUT_S: Final = 5.0


def format_reading(reading: ClimateReading) -> str:
    """E.g. ``18,4 °C  72,1 %`` (German decimal comma, like the rest of the user texts)."""
    temperature = f"{reading.temperature:5.1f}".replace(".", ",")
    humidity = f"{reading.humidity:5.1f}".replace(".", ",")
    return f"{temperature} °C  {humidity} %"


def configured_sensors(settings: Settings) -> list[tuple[str, HandSensor]]:
    internal, external = factory.create_climate_sensors(settings)
    sensors: list[tuple[str, HandSensor]] = [("Innen", internal)]
    if external is not None:
        sensors.append(("Außen", external))
    return sensors


def read_all(sensors: Sequence[tuple[str, HandSensor]], out: TextIO) -> bool:
    """Read every sensor once and print one line each. ``True`` if all of them answered."""
    ok = True
    for label, sensor in sensors:
        try:
            value = format_reading(sensor.read_blocking())
        except SensorError as exc:
            ok = False
            value = f"Fehler: {exc}"
        else:
            if isinstance(sensor, MiThermometer):
                value = f"{value}  ({sensor.details()})"
        print(f"{label:<6} {sensor.name}: {value}", file=out)
    return ok


@contextlib.contextmanager
def running_in_background(jobs: Sequence[Callable[[], Awaitable[None]]]) -> Iterator[None]:
    """Run ``jobs`` (the Bluetooth scan) in an event loop of their own thread meanwhile."""
    if not jobs:
        yield
        return
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, name="reifeos-sensor", daemon=True)
    thread.start()

    async def job_task(job: Callable[[], Awaitable[None]]) -> None:
        await job()

    futures = [asyncio.run_coroutine_threadsafe(job_task(job), loop) for job in jobs]
    try:
        yield
    finally:
        for future in futures:
            future.cancel()  # the scan stops itself on the way out
        concurrent.futures.wait(futures, timeout=STOP_TIMEOUT_S)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(STOP_TIMEOUT_S)
        if not thread.is_alive():
            loop.close()


def wait_for_packets(
    thermometers: Sequence[MiThermometer], out: TextIO, sleep: Callable[[float], None]
) -> None:
    """Wait until every MiThermometer has sent a packet, at most :data:`FIRST_PACKET_WAIT_S`.

    A scan that cannot start (no Bluetooth) ends the wait at once: the reading tells why.
    """
    if not thermometers:
        return
    print(f"Warte bis zu {FIRST_PACKET_WAIT_S:g} s auf das MiThermometer …", file=out)
    for _ in range(round(FIRST_PACKET_WAIT_S / POLL_S)):
        if all(t.has_data or t.bluetooth_problem for t in thermometers):
            return
        sleep(POLL_S)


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
    thermometers = [sensor for _, sensor in sensors if isinstance(sensor, MiThermometer)]
    with running_in_background([thermometer.run for thermometer in thermometers]):
        try:
            wait_for_packets(thermometers, out, sleep)
            if interval is None:
                return read_all(sensors, out)
            return _watch(sensors, interval, out, sleep, rounds)
        except KeyboardInterrupt:
            print(file=out)
            return False


def _watch(
    sensors: Sequence[tuple[str, HandSensor]],
    interval: float,
    out: TextIO,
    sleep: Callable[[float], None],
    rounds: int | None,
) -> bool:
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
