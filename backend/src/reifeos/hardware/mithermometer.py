# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Dateien opt/ATC_MiThermometer/ATC_xxxxxx.py und
# opt/pi-ager/sensors/pi_ager_cl_sensor_MiThermometer.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""The Xiaomi MiThermometer 2 (LYWSD03MMC) over Bluetooth, as the external sensor.

The thermometer runs the custom firmware ("ATC_MiThermometer" by pvvx) and sends its
readings every few seconds as Bluetooth advertising packets in the format "Custom", to
whoever listens. There is no connection and no pairing. Pi-Ager listens with bluepy in a
process of its own (``ATC_xxxxxx.py``), writes every packet into its table ``atc_data``
and the sensor class reads it from there. ReifeOS listens with bleak through BlueZ, the
Bluetooth service of the system, inside the service, and keeps the last packet in
memory:

* :func:`parse_custom` decodes a packet like ``ScanPrint.handleDiscovery``;
* :class:`MiThermometer` is the sensor the core reads (``ClimateSensor``). A packet
  counts for :data:`STALE_AFTER_S` (120 s, Pi-Ager's ``Mi_Timeout``); after that a read
  fails and the core leaves its values empty. Once nothing came for
  :attr:`MiThermometer.warn_after_s` (a setting, 120 s by default), it also warns that
  the sensor failed, as Pi-Ager does with ``Mi_Sensor_failed``. When packets come again,
  it recovers. Until the first packet it counts as starting for the same time, at least
  :data:`STARTUP_GRACE_S`, unless Bluetooth is out of order or the thermometer sends in
  another format;
* :meth:`MiThermometer.run` keeps the scan going: if BlueZ is not running, Bluetooth is
  switched off or the adapter is missing, it tries again after 2 s, doubling up to
  60 s. If no packet came for :data:`RESCAN_AFTER_S`, it starts the scan anew, because
  BlueZ does not tell when its own restart or an adapter reset ended the scan.

Deviations from Pi-Ager (README, "MiThermometer über Bluetooth"): the time until the
warning is a setting, BlueZ scans actively (passive scanning needs BlueZ's experimental
features), the packets are not written to the database, and a packet in another format is
reported instead of being decoded into wrong values.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol

from reifeos.hardware.interfaces import (
    ClimateReading,
    SensorError,
    SensorStartingError,
    SensorWaitingError,
)

if TYPE_CHECKING:
    from bleak.backends.device import BLEDevice
    from bleak.backends.scanner import AdvertisementData

logger = logging.getLogger(__name__)

SERVICE_DATA_UUID: Final = "0000181a-0000-1000-8000-00805f9b34fb"
"""Environmental Sensing: the firmware sends its readings as service data of this UUID."""
CUSTOM_LENGTH: Final = 15
"""Bytes of service data in the format "Custom" (pvvx)."""
ATC1441_LENGTH: Final = 13
"""Bytes of service data in the older format "atc1441" (same UUID, other layout)."""
STALE_AFTER_S: Final = 120.0
"""A packet counts this long, as Pi-Ager's ``Mi_Timeout``: the control never works with
older values, however late the warning is set."""
RESCAN_AFTER_S: Final = 60.0
"""Start the scan anew if no packet came for this long."""
STARTUP_GRACE_S: Final = 120.0
"""Without a first packet this long after the start, the thermometer counts as failed
(not in Pi-Ager; longer if the warning is set to come later). Before that it is still
starting: on the Pi Zero 2 W of the cabinet the first packet came only after about two
minutes (23.12.2026), and every restart of the service sent "Sensor ausgefallen" to the
phone."""
CHECK_INTERVAL_S: Final = 5.0
RETRY_MIN_S: Final = 2.0
RETRY_MAX_S: Final = 60.0
BLUEZ_TIMEOUT_S: Final = 20.0
"""Starting or stopping the scan taking longer than this counts as a Bluetooth problem."""
NO_RSSI: Final = -127
"""bleak's signal strength when BlueZ reports none. BlueZ sends one with every packet it
receives; without one, a property of the device changed (BlueZ drops the signal strength
when Bluetooth is switched off), and the readings are the ones it kept from before."""

FORMAT_HINT: Final = (
    "In der Firmware des MiThermometers (Telink Flasher, Advertising type) bitte "
    "„Custom“ einstellen, wie für Pi-Ager."
)


class BluetoothError(Exception):
    """Bluetooth cannot be used right now; the message says why, for the user."""


class PacketFormatError(ValueError):
    """A packet of the thermometer is not in the format "Custom"."""


@dataclass(frozen=True, slots=True)
class MiPacket:
    """The readings of one packet."""

    temperature: float
    """Degrees Celsius."""
    humidity: float
    """Relative humidity in percent, without Pi-Ager's humidity offset (the core adds it)."""
    battery_v: float
    battery_percent: int


def parse_custom(data: bytes) -> MiPacket:
    """Decode the service data of a packet in the format "Custom".

    Layout, little endian: address (6 bytes, reversed), temperature (int16, 0.01 °C),
    humidity (uint16, 0.01 %), battery (uint16, mV), battery (uint8, %), counter, flags.
    Pi-Ager takes the same bytes from the hex text of bluepy, which starts with the
    UUID: its ``advertise_data[16:20]`` is the temperature, bytes 6 and 7 here.
    """
    if len(data) == ATC1441_LENGTH:
        raise PacketFormatError(f"Das MiThermometer sendet im Format „atc1441“. {FORMAT_HINT}")
    if len(data) != CUSTOM_LENGTH:
        raise PacketFormatError(
            f"Das MiThermometer sendet ein unbekanntes Format ({len(data)} Byte). {FORMAT_HINT}"
        )
    return MiPacket(
        temperature=int.from_bytes(data[6:8], byteorder="little", signed=True) / 100.0,
        humidity=int.from_bytes(data[8:10], byteorder="little", signed=False) / 100.0,
        battery_v=int.from_bytes(data[10:12], byteorder="little", signed=False) / 1000.0,
        battery_percent=data[12],
    )


# --- the scan -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Advertisement:
    """One advertising packet as the scanner reports it."""

    address: str
    service_data: Mapping[str, bytes]
    """Service data by the UUID in lower case, as bleak gives it."""
    rssi: int | None = None
    """Signal strength in dBm."""


type AdvertisementCallback = Callable[[Advertisement], None]


class Scanner(Protocol):
    """A Bluetooth scan that reports every packet it receives to a callback."""

    async def start(self) -> None: ...

    async def stop(self) -> None: ...


type ScannerFactory = Callable[[AdvertisementCallback], Scanner]


def describe_error(exc: BaseException) -> str:
    """What a Bluetooth error means, for the user, with what helps."""
    dbus_error = getattr(exc, "dbus_error", None)
    if dbus_error == "org.freedesktop.DBus.Error.ServiceUnknown":
        return "Der Bluetooth-Dienst läuft nicht (sudo systemctl enable --now bluetooth)."
    if dbus_error == "org.freedesktop.DBus.Error.AccessDenied":
        return (
            "Kein Zugriff auf den Bluetooth-Dienst. Der Benutzer braucht die Gruppe "
            "bluetooth (für den Dienst trägt deploy/install.sh sie ein)."
        )
    if dbus_error == "org.bluez.Error.NotReady":
        return "Bluetooth ist ausgeschaltet (sudo rfkill unblock bluetooth)."
    reason = getattr(getattr(exc, "reason", None), "name", None)
    if reason in {"NO_BLUETOOTH", "NO_BLE_CENTRAL_ROLE"}:
        return (
            "Kein Bluetooth-Adapter gefunden (bluetoothctl list). In /boot/firmware/"
            "config.txt darf dtoverlay=disable-bt nicht stehen."
        )
    if reason == "POWERED_OFF":
        return "Bluetooth ist ausgeschaltet (sudo rfkill unblock bluetooth)."
    if reason is not None:
        return f"Kein Zugriff auf Bluetooth: {exc.args[0] if exc.args else reason}"
    if isinstance(exc, TimeoutError):
        return "Der Bluetooth-Dienst antwortet nicht."
    if isinstance(exc, OSError):
        return f"Der Systembus (D-Bus) ist nicht erreichbar: {exc.strerror or exc}"
    return f"Bluetooth-Fehler: {exc or type(exc).__name__}"


class BlueZScanner:
    """The scan through BlueZ with bleak (only Linux; implements :class:`Scanner`)."""

    def __init__(self, callback: AdvertisementCallback) -> None:
        try:
            # costs a few MB of memory: only imported when a MiThermometer is configured
            from bleak import BleakScanner as Bleak
        except ImportError as exc:
            raise BluetoothError(
                "Das Paket bleak fehlt, Bluetooth geht nur auf dem Raspberry Pi (Linux)."
            ) from exc

        def detected(device: "BLEDevice", advertisement: "AdvertisementData") -> None:
            if advertisement.rssi == NO_RSSI:
                return  # no packet, only the old values again: must not count as fresh
            callback(Advertisement(device.address, advertisement.service_data, advertisement.rssi))

        self._scanner = Bleak(detection_callback=detected)

    async def start(self) -> None:
        await _bluez(self._scanner.start)

    async def stop(self) -> None:
        await _bluez(self._scanner.stop)


async def _bluez(action: Callable[[], Awaitable[None]]) -> None:
    try:
        async with asyncio.timeout(BLUEZ_TIMEOUT_S):
            await action()
    except Exception as exc:  # whatever bleak or D-Bus raise: Bluetooth is not usable
        raise BluetoothError(describe_error(exc)) from exc


# --- the sensor ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Received:
    packet: MiPacket
    at: float
    rssi: int | None


def _duration(seconds: float) -> str:
    """``141 s``, from ten minutes on ``31 min``."""
    return f"{seconds:.0f} s" if seconds < 600 else f"{seconds / 60:.0f} min"


class MiThermometer:
    """The MiThermometer as a climate sensor (implements ``ClimateSensor``).

    :meth:`run` has to run alongside (the service starts it as a job of the hardware);
    :meth:`read` only hands out the last packet. ``clock`` is real time, also with the
    time-lapse simulator: a packet gets old in seconds of the thermometer.
    """

    def __init__(
        self,
        address: str,
        *,
        scanner_factory: ScannerFactory = BlueZScanner,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.address = address.upper()
        self.warn_after_s = STALE_AFTER_S
        """Without a packet this long, the thermometer counts as failed. The service sets it
        from the settings (:class:`~reifeos.control.monitoring_settings.
        MiThermometerSettings`), also while it runs."""
        self._scanner_factory = scanner_factory
        self._clock = clock
        self._started: float | None = None
        """When the scan or the reading began: the start-up grace counts from here."""
        self._received: _Received | None = None
        self._heard_at: float | None = None
        """Last packet of the thermometer, also one in another format."""
        self._silent = False
        """The scan was started anew for want of packets, none came since."""
        self.bluetooth_problem: str | None = None
        """Why the scan does not run, if it does not."""
        self.format_problem: str | None = None
        """Why the last packet could not be decoded, if it could not."""

    @property
    def name(self) -> str:
        """E.g. ``MiThermometer A4:C1:38:80:0B:F3 (Bluetooth)``."""
        return f"MiThermometer {self.address} (Bluetooth)"

    @property
    def has_data(self) -> bool:
        """A packet came since the start."""
        return self._received is not None

    async def read(self) -> ClimateReading:
        return self.read_blocking()

    def read_blocking(self) -> ClimateReading:
        """The last packet, as :meth:`read`; also from another thread (``reifeos sensor``)."""
        received = self._received
        problem = self.bluetooth_problem or self.format_problem
        hint = f" {problem}" if problem else ""
        if received is None:
            message = f"{self.name}: Noch keine Daten empfangen.{hint}"
            grace = max(STARTUP_GRACE_S, self.warn_after_s)
            if problem is None and self._clock() - self._began() < grace:
                raise SensorStartingError(message)
            raise SensorError(message)
        age = self._clock() - received.at
        if age > min(STALE_AFTER_S, self.warn_after_s):
            message = (
                f"{self.name}: Seit {_duration(age)} keine Daten (außer Reichweite, Batterie "
                f"leer oder Bluetooth gestört).{hint}"
            )
            raise SensorError(message) if age > self.warn_after_s else SensorWaitingError(message)
        packet = received.packet
        return ClimateReading(packet.temperature, packet.humidity, battery_v=packet.battery_v)

    def _began(self) -> float:
        if self._started is None:
            self._started = self._clock()
        return self._started

    def details(self) -> str:
        """Battery, signal and age of the last packet, e.g. for ``reifeos sensor``."""
        received = self._received
        if received is None:
            return ""
        packet = received.packet
        battery = f"{packet.battery_v:.2f}".replace(".", ",")
        parts = [f"Batterie {battery} V ({packet.battery_percent} %)"]
        if received.rssi is not None:
            parts.append(f"Empfang {received.rssi} dBm")
        parts.append(f"vor {self._clock() - received.at:.0f} s")
        return ", ".join(parts)

    def on_advertisement(self, advertisement: Advertisement) -> None:
        """Take a packet the scan received (from any device)."""
        if advertisement.address.upper() != self.address:
            return
        now = self._clock()
        self._heard_at = now
        self._silent = False
        data = advertisement.service_data.get(SERVICE_DATA_UUID)
        try:
            if data is None:
                raise PacketFormatError(
                    f"Das MiThermometer sendet nicht im Format „Custom“. {FORMAT_HINT}"
                )
            packet = parse_custom(data)
        except PacketFormatError as exc:
            if str(exc) != self.format_problem:
                logger.warning("%s: %s", self.name, exc)
                self.format_problem = str(exc)
            return
        if self.format_problem is not None:
            logger.info("%s: packets in the format Custom again", self.name)
            self.format_problem = None
        self._received = _Received(packet, now, advertisement.rssi)

    async def run(self) -> None:
        """Listen for the thermometer until cancelled. Bluetooth problems never end it."""
        self._began()
        delay = RETRY_MIN_S
        while True:
            try:
                await self._scan_until_silent()
            except BluetoothError as exc:
                if str(exc) != self.bluetooth_problem:
                    logger.warning(
                        "Bluetooth scan for the %s failed, trying again: %s", self.name, exc
                    )
                    self.bluetooth_problem = str(exc)
                await asyncio.sleep(delay)
                delay = min(delay * 2, RETRY_MAX_S)
            else:
                delay = RETRY_MIN_S

    async def _scan_until_silent(self) -> None:
        scanner = self._scanner_factory(self.on_advertisement)
        await scanner.start()
        started = self._clock()
        if self.bluetooth_problem is not None:
            logger.info("Bluetooth scan for the %s runs again", self.name)
            self.bluetooth_problem = None
        else:
            logger.debug("Bluetooth scan for the %s started", self.name)
        try:
            while True:
                await asyncio.sleep(CHECK_INTERVAL_S)
                silence = self._clock() - max(started, self._heard_at or started)
                if silence > RESCAN_AFTER_S:
                    # once per silence, not every minute while the thermometer is away
                    level = logging.DEBUG if self._silent else logging.INFO
                    logger.log(
                        level, "No packet from the %s for %.0f s, scanning anew", self.name, silence
                    )
                    self._silent = True
                    return
        finally:
            with contextlib.suppress(BluetoothError):
                await scanner.stop()
