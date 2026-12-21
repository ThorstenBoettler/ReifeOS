# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/sensors/pi_ager_cl_sensor_sht.py, pi_ager_cl_sensor_sht4.py,
# pi_ager_cl_sensor_aht.py und pi_ager_cl_sensor_aht1x.py.
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
"""Climate sensors on the I2C bus: SHT3x, SHT85, SHT4x, AHT1x, AHT2x and AHT30.

Commands, waiting times, checksums and conversions are Pi-Ager's. What changes:

* A driver is a small object without globals or database access. The humidity offset
  that Pi-Ager adds inside the driver (table ``humidity_offset``) is a calibration; it
  is left to the core, which gets it with the control logic in step 2.3.
* After any error the sensor is set up again on the next read, so a sensor that was
  unplugged works again as soon as it is back. Pi-Ager keeps the old object.
* Pi-Ager calls a method ``soft_reset`` for the SHT3x that does not exist; here the
  soft reset is sent as intended.
* A read never blocks the event loop and never waits for a previous one that hangs:
  it fails at once, and the core counts it as a failed read.
"""

import asyncio
import threading
import time
from collections.abc import Callable
from typing import Final, Protocol

from reifeos.config import ClimateSensorType, sensor_address
from reifeos.hardware.i2c import I2CBus, I2CTransport, describe_error
from reifeos.hardware.interfaces import ClimateReading, SensorError

Sleep = Callable[[float], None]

ATTEMPTS: Final = 3
"""Measurements per read before a checksum error or a busy sensor counts as a failure."""
RETRY_DELAY_S: Final = 0.02
BUS_LOCK_TIMEOUT_S: Final = 2.0


class ChecksumError(SensorError):
    """The checksum of the received data does not match."""


class SensorBusyError(SensorError):
    """The sensor has not finished its measurement yet."""


# --- checksum and conversions -----------------------------------------------------------


def crc8(data: bytes) -> int:
    """Sensirion CRC-8 (polynomial x^8 + x^5 + x^4 + 1, start 0xFF), also used by AHT2x/30.

    Pi-Ager: ``sht_calc_crc`` and ``a_aht_calc_crc``.
    """
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) if crc & 0x80 else crc << 1
    return crc & 0xFF


def clamp_humidity(value: float) -> float:
    return min(max(value, 0.0), 100.0)


def sht_temperature(raw: int) -> float:
    """SHT3x, SHT85 and SHT4x: 16-bit raw value to degrees Celsius."""
    return 175.0 * raw / 65535.0 - 45.0


def sht3x_humidity(raw: int) -> float:
    return clamp_humidity(raw / 65535.0 * 100.0)


def sht4x_humidity(raw: int) -> float:
    return clamp_humidity(raw / 65535.0 * 125.0 - 6.0)


def parse_sht(data: bytes, humidity: Callable[[int], float]) -> ClimateReading:
    """Six bytes from an SHT: temperature word, CRC, humidity word, CRC."""
    for word in (data[0:3], data[3:6]):
        if crc8(word[:2]) != word[2]:
            raise ChecksumError(f"Prüfsumme falsch ({data.hex(' ')})")
    return ClimateReading(
        temperature=sht_temperature(int.from_bytes(data[0:2])),
        humidity=humidity(int.from_bytes(data[3:5])),
    )


def parse_aht(data: bytes, *, checksum: bool) -> ClimateReading:
    """Six bytes from an AHT (status, 20 bit humidity, 20 bit temperature), AHT2x/30 + CRC."""
    if data[0] & 0x80:
        raise SensorBusyError("Messung noch nicht fertig")
    if checksum and crc8(data[:6]) != data[6]:
        raise ChecksumError(f"Prüfsumme falsch ({data.hex(' ')})")
    if not any(data[1:6]):
        # the AHT1x has no checksum; only zeros mean a broken line, not a measurement
        raise SensorError("liefert nur Nullen")
    humidity_raw = int.from_bytes(data[1:4]) >> 4
    temperature_raw = int.from_bytes(data[3:6]) & 0xFFFFF
    return ClimateReading(
        temperature=temperature_raw / 1048576.0 * 200.0 - 50.0,
        humidity=clamp_humidity(humidity_raw / 1048576.0 * 100.0),
    )


# --- drivers (blocking, run in a worker thread) ------------------------------------------


class Driver(Protocol):
    def start(self, device: I2CTransport, sleep: Sleep) -> None:
        """Bring the sensor into a state where it measures (after power-on or an error)."""
        ...

    def measure(self, device: I2CTransport, sleep: Sleep) -> ClimateReading: ...


class Sht3xDriver:
    """SHT3x and SHT85 (same commands)."""

    CMD_SOFT_RESET: Final = bytes((0x30, 0xA2))
    CMD_MEASURE: Final = bytes((0x2C, 0x06))  # single shot, high repeatability
    CMD_STATUS: Final = bytes((0xF3, 0x2D))

    def start(self, device: I2CTransport, sleep: Sleep) -> None:
        if self._status(device, sleep) & 0x0003:
            device.write(self.CMD_SOFT_RESET)
            sleep(0.02)
            if self._status(device, sleep) & 0x0003:
                raise SensorError("meldet nach dem Neustart einen Fehler im Statusregister")

    def measure(self, device: I2CTransport, sleep: Sleep) -> ClimateReading:
        device.write(self.CMD_MEASURE)
        sleep(0.02)
        return parse_sht(device.read(6), sht3x_humidity)

    def _status(self, device: I2CTransport, sleep: Sleep) -> int:
        device.write(self.CMD_STATUS)
        sleep(0.01)
        data = device.read(3)
        sleep(0.01)
        if crc8(data[:2]) != data[2]:
            raise ChecksumError(f"Prüfsumme des Statusregisters falsch ({data.hex(' ')})")
        return int.from_bytes(data[:2])


class Sht4xDriver:
    CMD_SOFT_RESET: Final = bytes((0x94,))
    CMD_MEASURE: Final = bytes((0xFD,))  # high precision

    def start(self, device: I2CTransport, sleep: Sleep) -> None:
        device.write(self.CMD_SOFT_RESET)
        sleep(0.02)

    def measure(self, device: I2CTransport, sleep: Sleep) -> ClimateReading:
        device.write(self.CMD_MEASURE)
        sleep(0.02)
        return parse_sht(device.read(6), sht4x_humidity)


class AhtDriver:
    """AHT1x (AHT10, AHT15) and AHT2x/AHT30 (AHT20, AHT21, AHT25, AHT30)."""

    CMD_INIT_AHT1X: Final = bytes((0xE1, 0x08, 0x00))
    CMD_INIT_AHT2X: Final = bytes((0xBE, 0x08, 0x00))
    CMD_MEASURE: Final = bytes((0xAC, 0x33, 0x00))

    def __init__(self, *, aht1x: bool) -> None:
        self.aht1x = aht1x
        # status bits that must be set after power-on: calibrated (AHT1x), plus "ready"
        self._ready_mask = 0x08 if aht1x else 0x18
        self._init = self.CMD_INIT_AHT1X if aht1x else self.CMD_INIT_AHT2X

    def start(self, device: I2CTransport, sleep: Sleep) -> None:
        if not self._ready(device, sleep):
            device.write(self._init)
            sleep(0.02)
            if not self._ready(device, sleep):
                raise SensorError("lässt sich nicht initialisieren")

    def measure(self, device: I2CTransport, sleep: Sleep) -> ClimateReading:
        device.write(self.CMD_MEASURE)
        sleep(0.08)
        return parse_aht(device.read(6 if self.aht1x else 7), checksum=not self.aht1x)

    def _ready(self, device: I2CTransport, sleep: Sleep) -> bool:
        status = device.read(1)[0]
        sleep(0.01)
        return status & self._ready_mask == self._ready_mask


def driver_for(sensor_type: ClimateSensorType) -> Driver:
    match sensor_type:
        case ClimateSensorType.SHT3X | ClimateSensorType.SHT85:
            return Sht3xDriver()
        case ClimateSensorType.SHT4X:
            return Sht4xDriver()
        case ClimateSensorType.AHT1X:
            return AhtDriver(aht1x=True)
        case ClimateSensorType.AHT2X | ClimateSensorType.AHT30:
            return AhtDriver(aht1x=False)


# --- the sensor as the core sees it ------------------------------------------------------


class I2CClimateSensor:
    """A climate sensor on an I2C bus (implements ``ClimateSensor``)."""

    def __init__(
        self,
        sensor_type: ClimateSensorType,
        bus: I2CBus,
        address: int | None = None,
        *,
        transport: I2CTransport | None = None,
        sleep: Sleep = time.sleep,
    ) -> None:
        self.sensor_type = sensor_type
        self.bus = bus
        self.address = sensor_address(sensor_type, address)
        self._driver = driver_for(sensor_type)
        self._device = transport or bus.device(self.address)
        self._sleep = sleep
        self._started = False
        self._busy = threading.Lock()

    @property
    def name(self) -> str:
        """E.g. ``SHT3x an 0x44 (I2C-Bus 3)``."""
        return f"{self.sensor_type.label} an {self.address:#04x} (I2C-Bus {self.bus.number})"

    async def read(self) -> ClimateReading:
        return await asyncio.to_thread(self.read_blocking)

    def read_blocking(self) -> ClimateReading:
        if not self._busy.acquire(blocking=False):
            raise SensorError(f"{self.name}: Die vorige Messung hängt noch.")
        try:
            if not self.bus.lock.acquire(timeout=BUS_LOCK_TIMEOUT_S):
                raise SensorError(f"{self.name}: Der I2C-Bus ist belegt.")
            try:
                return self._read()
            finally:
                self.bus.lock.release()
        finally:
            self._busy.release()

    def _read(self) -> ClimateReading:
        try:
            if not self._started:
                self._driver.start(self._device, self._sleep)
                self._started = True
            return self._measure()
        except OSError as exc:
            self._fail()
            raise SensorError(
                describe_error(
                    exc, name=self.sensor_type.label, bus=self.bus.number, address=self.address
                )
            ) from exc
        except SensorError as exc:
            self._fail()
            raise SensorError(f"{self.name}: {exc}") from exc

    def _measure(self) -> ClimateReading:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._driver.measure(self._device, self._sleep)
            except (ChecksumError, SensorBusyError) as exc:
                if attempt == ATTEMPTS:
                    raise SensorError(f"{exc}, {ATTEMPTS} Versuche") from exc
                self._sleep(RETRY_DELAY_S)
        raise AssertionError("unreachable")  # pragma: no cover

    def _fail(self) -> None:
        """Start from scratch on the next read: reopen the device, set the sensor up again."""
        self._started = False
        self._device.close()
