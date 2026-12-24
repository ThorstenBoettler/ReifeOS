# SPDX-License-Identifier: GPL-3.0-only
"""The MiThermometer against Pi-Ager's unchanged code (tests/piager_mithermometer_reference.py)."""

import asyncio
import enum
import importlib.util
import logging
import random
import re
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest

from conftest import VirtualTime
from reifeos.hardware import SensorError, SensorStartingError, SensorWaitingError
from reifeos.hardware.mithermometer import (
    BLUEZ_TIMEOUT_S,
    FORMAT_HINT,
    NO_RSSI,
    RESCAN_AFTER_S,
    SERVICE_DATA_UUID,
    STALE_AFTER_S,
    STARTUP_GRACE_S,
    Advertisement,
    AdvertisementCallback,
    BluetoothError,
    BlueZScanner,
    MiPacket,
    MiThermometer,
    PacketFormatError,
    describe_error,
    parse_custom,
)

REFERENCE = Path(__file__).with_name("piager_mithermometer_reference.py")
ADDRESS = "A4:C1:38:80:0B:F3"
"""The thermometer of the tests, Pi-Ager's name for it is ATC_800BF3."""


def load_reference() -> Any:
    spec = importlib.util.spec_from_file_location("piager_mithermometer_reference", REFERENCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def custom_packet(
    temperature: int, humidity: int, battery_mv: int, percent: int, counter: int = 0
) -> bytes:
    """Service data in the format "Custom"; temperature and humidity in hundredths."""
    reversed_address = bytes.fromhex(ADDRESS.replace(":", ""))[::-1]
    return (
        reversed_address
        + temperature.to_bytes(2, "little", signed=True)
        + humidity.to_bytes(2, "little")
        + battery_mv.to_bytes(2, "little")
        + bytes((percent, counter, 0x05))
    )


def atc1441_packet(temperature: int, humidity: int, percent: int, battery_mv: int) -> bytes:
    """The older format of the firmware: big endian, temperature in tenths."""
    return (
        bytes.fromhex(ADDRESS.replace(":", ""))
        + temperature.to_bytes(2, "big", signed=True)
        + bytes((humidity, percent))
        + battery_mv.to_bytes(2, "big")
        + bytes((7,))
    )


def bluepy_entry(data: bytes, address: str = ADDRESS) -> types.SimpleNamespace:
    """What bluepy hands Pi-Ager's ``ScanPrint`` for a packet of a passive scan."""
    service_data = "1a18" + data.hex()  # bluepy's text starts with the UUID, little endian
    return types.SimpleNamespace(
        addr=address.lower(),
        rssi=-70,
        getScanData=lambda: [(1, "Flags", "06"), (22, "16b Service Data", service_data)],
    )


def piager_receives(ref: Any, data: bytes, at: int, address: str = ADDRESS) -> None:
    ref.clock = lambda: at
    opts = types.SimpleNamespace(new=False, all=False, sensitivity=-128)
    ref.ScanPrint(opts).handleDiscovery(bluepy_entry(data, address), True, False)


def advertisement(data: bytes | None, address: str = ADDRESS, rssi: int = -70) -> Advertisement:
    service_data = {} if data is None else {SERVICE_DATA_UUID: data}
    return Advertisement(address, service_data, rssi)


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def no_scanner(callback: AdvertisementCallback) -> BlueZScanner:
    raise AssertionError("these tests feed the packets by hand")


# --- decoding -------------------------------------------------------------------------------


def test_decodes_like_pi_ager() -> None:
    ref = load_reference()
    rng = random.Random(211)
    samples = [
        (-4000, 0, 0, 0),
        (32767, 9999, 3300, 100),
        (-1, 1, 2999, 99),
        (1781, 5994, 2448, 35),
    ]
    samples += [
        (
            rng.randint(-4000, 6000),
            rng.randint(0, 9999),
            rng.randint(1800, 3300),
            rng.randint(0, 100),
        )
        for _ in range(300)
    ]
    for temperature, humidity, battery, percent in samples:
        ref.reset()
        data = custom_packet(temperature, humidity, battery, percent, rng.randint(0, 255))
        piager_receives(ref, data, at=1000)
        row = ref.tables["atc_data"]
        packet = parse_custom(data)
        assert packet == MiPacket(
            row["temperature"], row["humidity"], row["battvolt"], row["battpercent"]
        )


def test_thorstens_last_values() -> None:
    # the row in atc_data of Thorsten's Pi-Ager: 17.81 °C, 59.94 %, 2.448 V, 35 %
    assert parse_custom(custom_packet(1781, 5994, 2448, 35)) == MiPacket(17.81, 59.94, 2.448, 35)


def test_only_the_configured_thermometer_counts() -> None:
    ref = load_reference()
    other = "A4:C1:38:11:22:33"
    piager_receives(ref, custom_packet(2000, 5000, 3000, 90), at=1000, address=other)
    assert "atc_data" not in ref.tables
    thermometer = MiThermometer(ADDRESS.lower(), scanner_factory=no_scanner, clock=Clock())
    thermometer.on_advertisement(advertisement(custom_packet(2000, 5000, 3000, 90), other))
    assert not thermometer.has_data
    thermometer.on_advertisement(advertisement(custom_packet(2000, 5000, 3000, 90), ADDRESS))
    assert thermometer.read_blocking().temperature == 20.0


def test_atc1441_format_is_reported_where_pi_ager_decodes_nonsense() -> None:
    data = atc1441_packet(215, 55, 80, 2900)  # 21.5 °C and 55 %
    ref = load_reference()
    piager_receives(ref, data, at=1000)
    assert ref.tables["atc_data"]["temperature"] != 21.5  # Pi-Ager reads the wrong bytes
    with pytest.raises(PacketFormatError, match="Format „atc1441“"):
        parse_custom(data)
    with pytest.raises(PacketFormatError, match=r"unbekanntes Format \(10 Byte\)"):
        parse_custom(bytes(10))


# --- the sensor -----------------------------------------------------------------------------


@pytest.mark.parametrize("age", [0, 1, 60, 119, 120, 121, 300])
def test_a_packet_counts_120_s_like_pi_ager(age: int) -> None:
    data = custom_packet(1781, 5994, 2448, 35)
    ref = load_reference()
    piager_receives(ref, data, at=1000)
    ref.clock = lambda: 1000 + age
    expected = ref.cl_sensor_MiThermometer(14, "SECOND").get_current_data()

    clock = Clock(1000)
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=clock)
    thermometer.on_advertisement(advertisement(data))
    clock.now = 1000 + age
    if expected[0] is None:
        assert age > STALE_AFTER_S
        assert ref.events == ["Mi_Sensor_failed"]  # the core warns: sensor_failed
        with pytest.raises(SensorError, match=rf"Seit {age} s keine Daten \(außer Reichweite"):
            thermometer.read_blocking()
    else:
        reading = thermometer.read_blocking()
        # the humidity offset Pi-Ager's sensor class adds is added by the core in ReifeOS
        assert (reading.temperature, reading.humidity) == expected[:2]
        assert reading.battery_v == ref.tables["current_values"]["MiSensor_battery"]


async def test_read_without_any_packet_fails() -> None:
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=Clock())
    assert thermometer.name == "MiThermometer A4:C1:38:80:0B:F3 (Bluetooth)"
    with pytest.raises(SensorError, match=r"\(Bluetooth\): Noch keine Daten empfangen\.$"):
        await thermometer.read()
    assert thermometer.details() == ""


def test_without_a_first_packet_it_is_starting_for_two_minutes() -> None:
    """Not in Pi-Ager: at the cabinet the first packet came after about two minutes."""
    clock = Clock(1000)
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=clock)
    for age in (0, 60, 119):
        clock.now = 1000 + age
        with pytest.raises(SensorStartingError, match=r"Noch keine Daten empfangen\.$"):
            thermometer.read_blocking()
    clock.now = 1000 + STARTUP_GRACE_S
    with pytest.raises(SensorError, match=r"Noch keine Daten empfangen\.$") as failed:
        thermometer.read_blocking()
    assert type(failed.value) is SensorError  # a failure now


def test_the_time_until_the_warning_can_be_set() -> None:
    """The values still count for two minutes only; the failure comes later."""
    clock = Clock(1000)
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=clock)
    thermometer.warn_after_s = 1800
    thermometer.on_advertisement(advertisement(custom_packet(1781, 5994, 2448, 35)))
    clock.now = 1000 + STALE_AFTER_S
    assert thermometer.read_blocking().temperature == 17.81
    for age, text in ((121, "Seit 121 s keine"), (1800, "Seit 30 min keine")):
        clock.now = 1000 + age
        with pytest.raises(SensorWaitingError, match=text):  # no value, but no failure yet
            thermometer.read_blocking()
    clock.now = 1000 + 1801
    with pytest.raises(SensorError, match="Seit 30 min keine Daten") as failed:
        thermometer.read_blocking()
    assert type(failed.value) is SensorError

    thermometer.warn_after_s = 3600  # changed while it runs: waits again
    with pytest.raises(SensorWaitingError):
        thermometer.read_blocking()


def test_a_warning_before_two_minutes_also_ends_the_values() -> None:
    clock = Clock(1000)
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=clock)
    thermometer.warn_after_s = 60
    clock.now = 1000 + 100
    with pytest.raises(SensorStartingError):  # the start-up grace does not get shorter
        thermometer.read_blocking()
    thermometer.on_advertisement(advertisement(custom_packet(1781, 5994, 2448, 35)))
    clock.now += 60
    assert thermometer.read_blocking().temperature == 17.81
    clock.now += 1
    with pytest.raises(SensorError, match="Seit 61 s keine Daten") as failed:
        thermometer.read_blocking()
    assert type(failed.value) is SensorError


def test_a_later_warning_also_applies_to_the_first_packet() -> None:
    clock = Clock(1000)
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=clock)
    thermometer.warn_after_s = 1800
    for age in (0, 1799):
        clock.now = 1000 + age
        with pytest.raises(SensorStartingError):
            thermometer.read_blocking()
    clock.now = 1000 + 1800
    with pytest.raises(SensorError, match=r"Noch keine Daten empfangen\.$") as failed:
        thermometer.read_blocking()
    assert type(failed.value) is SensorError


@pytest.mark.parametrize("problem", ["bluetooth", "format"])
def test_a_known_problem_is_a_failure_also_while_starting(problem: str) -> None:
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=Clock())
    if problem == "bluetooth":
        thermometer.bluetooth_problem = "Bluetooth ist ausgeschaltet."
    else:
        thermometer.on_advertisement(advertisement(atc1441_packet(215, 55, 80, 2900)))
    with pytest.raises(SensorError) as failed:
        thermometer.read_blocking()
    assert type(failed.value) is SensorError


async def test_read_and_details() -> None:
    clock = Clock()
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=clock)
    thermometer.on_advertisement(advertisement(custom_packet(-125, 9000, 2448, 35), rssi=-71))
    clock.now += 3
    reading = await thermometer.read()
    assert (reading.temperature, reading.humidity, reading.battery_v) == (-1.25, 90.0, 2.448)
    assert thermometer.details() == "Batterie 2,45 V (35 %), Empfang -71 dBm, vor 3 s"


def format_problem(thermometer: MiThermometer) -> str:
    assert thermometer.format_problem is not None
    return thermometer.format_problem


def test_packets_in_other_formats_are_reported_once(caplog: pytest.LogCaptureFixture) -> None:
    clock = Clock()
    thermometer = MiThermometer(ADDRESS, scanner_factory=no_scanner, clock=clock)
    thermometer.on_advertisement(advertisement(atc1441_packet(215, 55, 80, 2900)))
    thermometer.on_advertisement(advertisement(atc1441_packet(216, 55, 80, 2900)))
    assert format_problem(thermometer).endswith(FORMAT_HINT)
    with pytest.raises(SensorError, match=r"Noch keine Daten empfangen\. Das MiThermometer sendet"):
        thermometer.read_blocking()
    thermometer.on_advertisement(advertisement(None))  # e.g. BTHome: no data under 0x181A
    assert "nicht im Format „Custom“" in format_problem(thermometer)
    warnings = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2

    caplog.set_level(logging.INFO)
    thermometer.on_advertisement(advertisement(custom_packet(2150, 5500, 2900, 80)))
    assert thermometer.format_problem is None
    assert thermometer.read_blocking().temperature == 21.5
    assert "packets in the format Custom again" in caplog.text


# --- the scan -------------------------------------------------------------------------------


class FakeBluetooth:
    """BlueZ for the tests: a scan can fail to start, packets are sent by hand."""

    def __init__(self) -> None:
        self.start_errors: list[str] = []
        self.stop_error: str | None = None
        self.starts: list[float] = []
        self.stops = 0
        self.callback: AdvertisementCallback | None = None

    def factory(self, callback: AdvertisementCallback) -> "FakeScanner":
        return FakeScanner(self, callback)

    def send(self, data: bytes) -> None:
        if self.callback is not None:
            self.callback(advertisement(data))


class FakeScanner:
    def __init__(self, bluetooth: FakeBluetooth, callback: AdvertisementCallback) -> None:
        self.bluetooth = bluetooth
        self.on_packet = callback

    async def start(self) -> None:
        self.bluetooth.starts.append(asyncio.get_running_loop().time())
        if self.bluetooth.start_errors:
            raise BluetoothError(self.bluetooth.start_errors.pop(0))
        self.bluetooth.callback = self.on_packet

    async def stop(self) -> None:
        self.bluetooth.stops += 1
        self.bluetooth.callback = None
        if self.bluetooth.stop_error is not None:
            raise BluetoothError(self.bluetooth.stop_error)


def loop_time() -> float:
    return asyncio.get_running_loop().time()


async def sleep_until(moment: float) -> None:
    await asyncio.sleep(moment - loop_time())


def test_bluetooth_problems_are_retried_with_growing_pauses(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    bluetooth = FakeBluetooth()
    bluetooth.start_errors = ["Der Bluetooth-Dienst läuft nicht."] * 6
    thermometer = MiThermometer(ADDRESS, scanner_factory=bluetooth.factory, clock=loop_time)

    async def scenario() -> None:
        task = asyncio.create_task(thermometer.run())
        await sleep_until(100)
        assert thermometer.bluetooth_problem == "Der Bluetooth-Dienst läuft nicht."
        with pytest.raises(SensorError, match=r"Noch keine Daten empfangen\. Der Bluetooth-Dienst"):
            await thermometer.read()
        await sleep_until(130)
        bluetooth.send(custom_packet(1781, 5994, 2448, 35))
        assert (await thermometer.read()).temperature == 17.81
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    virtual_time.run(scenario())
    # 2 s, then doubling up to 60 s
    assert bluetooth.starts == [0, 2, 6, 14, 30, 62, 122]
    assert thermometer.bluetooth_problem is None
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "trying again: Der Bluetooth-Dienst läuft nicht." in warnings[0].getMessage()
    assert "Bluetooth scan for the MiThermometer A4:C1:38:80:0B:F3 (Bluetooth) runs again" in (
        caplog.text
    )
    assert bluetooth.stops == 1  # the scan that ran is stopped when the task ends


def test_scan_starts_anew_when_no_packet_comes(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    bluetooth = FakeBluetooth()
    bluetooth.stop_error = "Bluetooth ist ausgeschaltet."  # ignored when stopping
    thermometer = MiThermometer(ADDRESS, scanner_factory=bluetooth.factory, clock=loop_time)

    async def scenario() -> None:
        task = asyncio.create_task(thermometer.run())
        await sleep_until(1)
        bluetooth.send(custom_packet(1781, 5994, 2448, 35))
        await sleep_until(140)  # BlueZ was restarted at 1 s: no packet any more
        with pytest.raises(SensorError, match="Seit 139 s keine Daten"):
            await thermometer.read()
        bluetooth.send(custom_packet(1790, 5994, 2448, 35))  # the new scan receives again
        assert (await thermometer.read()).temperature == 17.9
        await sleep_until(300)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    virtual_time.run(scenario())
    # checks every 5 s; more than 60 s after the last packet (or the start) a new scan
    assert bluetooth.starts == [0, 65, 130, 205, 270]
    assert bluetooth.stops == 5
    silences = [r for r in caplog.records if "No packet from" in r.getMessage()]
    assert [r.levelno for r in silences] == [
        logging.INFO,
        logging.DEBUG,  # still silent: not again in the log
        logging.INFO,  # after the packet at 140 s
        logging.DEBUG,
    ]
    assert RESCAN_AFTER_S < STALE_AFTER_S  # a lost scan is found before the values get old


# --- bleak ----------------------------------------------------------------------------------


class Reason(enum.Enum):
    NO_BLUETOOTH = enum.auto()
    NO_BLE_CENTRAL_ROLE = enum.auto()
    POWERED_OFF = enum.auto()
    DENIED_BY_SYSTEM = enum.auto()


class FakeDBusError(Exception):
    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.dbus_error = name


class FakeNotAvailableError(Exception):
    def __init__(self, message: str, reason: Reason) -> None:
        super().__init__(message, reason)
        self.reason = reason


@pytest.mark.parametrize(
    ("exc", "text"),
    [
        (
            FakeDBusError("org.freedesktop.DBus.Error.ServiceUnknown"),
            "Bluetooth-Dienst läuft nicht",
        ),
        (FakeDBusError("org.freedesktop.DBus.Error.AccessDenied"), "Gruppe bluetooth"),
        (FakeDBusError("org.bluez.Error.NotReady"), "rfkill unblock bluetooth"),
        (FakeNotAvailableError("No Bluetooth adapters found.", Reason.NO_BLUETOOTH), "disable-bt"),
        (FakeNotAvailableError("no central", Reason.NO_BLE_CENTRAL_ROLE), "Kein Bluetooth-Adapter"),
        (FakeNotAvailableError("off", Reason.POWERED_OFF), "ausgeschaltet"),
        (
            FakeNotAvailableError("not allowed", Reason.DENIED_BY_SYSTEM),
            "Kein Zugriff.*not allowed",
        ),
        (TimeoutError(), "antwortet nicht"),
        (FileNotFoundError(2, "No such file or directory"), "D-Bus.*No such file"),
        (RuntimeError("kaputt"), "Bluetooth-Fehler: kaputt"),
    ],
)
def test_bluetooth_errors_in_words(exc: BaseException, text: str) -> None:
    assert re.search(text, describe_error(exc))


def test_without_bleak_the_scan_reports_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "bleak", None)
    with pytest.raises(BluetoothError, match="Das Paket bleak fehlt"):
        BlueZScanner(lambda _: None)


class FakeBleak:
    """Stands in for ``bleak.BleakScanner``."""

    instances: ClassVar[list["FakeBleak"]] = []
    start_error: ClassVar[BaseException | None] = None
    hang: ClassVar[bool] = False

    def __init__(self, detection_callback: Callable[[Any, Any], None]) -> None:
        self.detection_callback = detection_callback
        self.started = False
        FakeBleak.instances.append(self)

    async def start(self) -> None:
        if FakeBleak.hang:
            await asyncio.Event().wait()
        if FakeBleak.start_error is not None:
            raise FakeBleak.start_error
        self.started = True

    async def stop(self) -> None:
        self.started = False


@pytest.fixture
def fake_bleak(monkeypatch: pytest.MonkeyPatch) -> type[FakeBleak]:
    bleak = pytest.importorskip("bleak")
    monkeypatch.setattr(bleak, "BleakScanner", FakeBleak)
    FakeBleak.instances = []
    FakeBleak.start_error = None
    FakeBleak.hang = False
    return FakeBleak


async def test_bleak_packets_reach_the_callback(fake_bleak: type[FakeBleak]) -> None:
    received: list[Advertisement] = []
    scanner = BlueZScanner(received.append)
    await scanner.start()
    (bleak,) = fake_bleak.instances
    assert bleak.started
    device = types.SimpleNamespace(address=ADDRESS)
    data = types.SimpleNamespace(service_data={SERVICE_DATA_UUID: b"\x01"}, rssi=-60)
    bleak.detection_callback(device, data)
    assert received == [Advertisement(ADDRESS, {SERVICE_DATA_UUID: b"\x01"}, -60)]
    # seen on the test Pi after "rfkill block bluetooth": BlueZ drops the signal strength,
    # bleak reports the device again with -127 dBm and the old service data
    stale = types.SimpleNamespace(service_data={SERVICE_DATA_UUID: b"\x01"}, rssi=NO_RSSI)
    bleak.detection_callback(device, stale)
    assert len(received) == 1
    await scanner.stop()
    assert not bleak.started


async def test_bleak_errors_become_bluetooth_errors(fake_bleak: type[FakeBleak]) -> None:
    from bleak.exc import (
        BleakBluetoothNotAvailableError,
        BleakBluetoothNotAvailableReason,
        BleakDBusError,
    )

    scanner = BlueZScanner(lambda _: None)
    fake_bleak.start_error = BleakDBusError("org.freedesktop.DBus.Error.AccessDenied", [])
    with pytest.raises(BluetoothError, match="Gruppe bluetooth"):
        await scanner.start()
    fake_bleak.start_error = BleakBluetoothNotAvailableError(
        "No Bluetooth adapters found.", BleakBluetoothNotAvailableReason.NO_BLUETOOTH
    )
    with pytest.raises(BluetoothError, match="Kein Bluetooth-Adapter gefunden"):
        await scanner.start()


def test_a_hanging_bluez_counts_as_a_problem(
    fake_bleak: type[FakeBleak], virtual_time: VirtualTime
) -> None:
    fake_bleak.hang = True

    async def scenario() -> float:
        scanner = BlueZScanner(lambda _: None)
        with pytest.raises(BluetoothError, match="antwortet nicht"):
            await scanner.start()
        return loop_time()

    assert virtual_time.run(scenario()) == BLUEZ_TIMEOUT_S
