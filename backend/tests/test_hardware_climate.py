# SPDX-License-Identifier: GPL-3.0-only
# Die Referenzfunktionen _piager_* sind aus Pi-Ager (https://github.com/Tronje-the-Falconer/
# Pi-Ager, Commit 9caf293) abgeschrieben, Dateien opt/pi-ager/sensors/pi_ager_cl_sensor_sht.py,
# pi_ager_cl_sensor_sht4.py, pi_ager_cl_sensor_aht.py und pi_ager_cl_sensor_aht1x.py.
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
import asyncio
import contextlib
import errno
import random
import threading
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from pathlib import Path

import pytest

from reifeos.config import ClimateSensorType, CoreSettings
from reifeos.core import Core, Supervisor
from reifeos.db import Database, history
from reifeos.hardware import Hardware, SensorError, climate
from reifeos.hardware.climate import (
    I2CClimateSensor,
    crc8,
    parse_aht,
    parse_sht,
    sht3x_humidity,
    sht4x_humidity,
)
from reifeos.hardware.gpio import GpioRelayBoard
from reifeos.hardware.i2c import I2CBus, describe_error

# --- Pi-Ager's formulas as reference (copied, only the I2C and logging parts left out) ---


def _piager_crc(data: list[int], length: int) -> int:
    crc = 0xFF
    for byte in range(length):
        crc ^= data[byte]
        for _ in range(8):
            if (crc & 0x80) != 0:  # noqa: SIM108 - kept as in Pi-Ager
                crc = (crc << 1) ^ 0x31
            else:
                crc = crc << 1
    return crc & 0xFF


def _piager_sht(buf: list[int], sht4: bool) -> tuple[float, float]:
    hum_buf = buf[3:6]
    humidity_raw = (hum_buf[0] << 8) | hum_buf[1]
    if sht4:  # noqa: SIM108 - SHT4x branch of pi_ager_cl_sensor_sht4.py
        humidity_s = humidity_raw / 65535.0 * 125.0 - 6.0
    else:
        humidity_s = humidity_raw / 65535.0 * 100.0
    humidity_s += 0.0  # hum_offset
    if humidity_s > 100.0:
        humidity_s = 100.0
    if humidity_s < 0.0:
        humidity_s = 0.0
    temperature_raw = (buf[0] << 8) | buf[1]
    temperature_s = 175.0 * temperature_raw / 65535.0 - 45.0
    return temperature_s, humidity_s


def _piager_aht(buf: list[int]) -> tuple[float, float]:
    humidity_raw = ((buf[1]) << 16) | ((buf[2]) << 8) | buf[3]
    humidity_raw = (humidity_raw) >> 4
    humidity_s = humidity_raw / 1048576.0 * 100.0
    humidity_s += 0.0  # hum_offset
    if humidity_s > 100.0:
        humidity_s = 100.0
    if humidity_s < 0.0:
        humidity_s = 0.0
    temperature_raw = ((buf[3]) << 16) | ((buf[4]) << 8) | buf[5]
    temperature_raw = temperature_raw & 0xFFFFF
    temperature_s = temperature_raw / 1048576.0 * 200.0 - 50.0
    return temperature_s, humidity_s


def sht_bytes(temperature_raw: int, humidity_raw: int) -> bytes:
    t, h = temperature_raw.to_bytes(2), humidity_raw.to_bytes(2)
    return t + bytes((crc8(t),)) + h + bytes((crc8(h),))


def aht_bytes(humidity_raw: int, temperature_raw: int, *, status: int = 0x1C) -> bytes:
    """Status byte, 20 bit humidity and 20 bit temperature, then the CRC."""
    packed = (humidity_raw << 20 | temperature_raw).to_bytes(5)
    data = bytes((status,)) + packed
    return data + bytes((crc8(data),))


def test_crc_matches_sensirion_example_and_pi_ager() -> None:
    assert crc8(bytes((0xBE, 0xEF))) == 0x92  # example from the SHT3x datasheet
    rng = random.Random(1)
    for _ in range(500):
        data = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 7)))
        assert crc8(data) == _piager_crc(list(data), len(data))


@pytest.mark.parametrize("sht4", [False, True])
def test_sht_conversion_matches_pi_ager(sht4: bool) -> None:
    rng = random.Random(2)
    raws = [0, 1, 65534, 65535] + [rng.randrange(65536) for _ in range(500)]
    for t_raw, h_raw in zip(raws, reversed(raws), strict=True):
        data = sht_bytes(t_raw, h_raw)
        reading = parse_sht(data, sht4x_humidity if sht4 else sht3x_humidity)
        assert (reading.temperature, reading.humidity) == _piager_sht(list(data), sht4)


def test_sht_conversion_known_values() -> None:
    reading = parse_sht(sht_bytes(0x6666, 0x8000), sht3x_humidity)
    assert reading.temperature == pytest.approx(25.0, abs=0.01)
    assert reading.humidity == pytest.approx(50.0, abs=0.01)
    # SHT4x: -6 % to 119 % before cropping, as in the datasheet
    assert sht4x_humidity(0) == 0.0
    assert sht4x_humidity(65535) == 100.0


def test_sht_checksum_error() -> None:
    data = bytearray(sht_bytes(0x6666, 0x8000))
    data[4] ^= 0x01
    with pytest.raises(SensorError, match="Prüfsumme"):
        parse_sht(bytes(data), sht3x_humidity)


def test_aht_conversion_matches_pi_ager() -> None:
    rng = random.Random(3)
    for _ in range(500):
        data = aht_bytes(rng.randrange(1, 2**20), rng.randrange(2**20))
        reading = parse_aht(data, checksum=True)
        assert (reading.temperature, reading.humidity) == _piager_aht(list(data))
        reading = parse_aht(data[:6], checksum=False)
        assert (reading.temperature, reading.humidity) == _piager_aht(list(data))


def test_aht_busy_checksum_and_zeros() -> None:
    good = aht_bytes(2**19, 2**18)
    with pytest.raises(SensorError, match="nicht fertig"):
        parse_aht(bytes((0x9C,)) + good[1:], checksum=True)
    with pytest.raises(SensorError, match="Prüfsumme"):
        parse_aht(good[:6] + bytes(((good[6] + 1) % 256,)), checksum=True)
    with pytest.raises(SensorError, match="Nullen"):
        parse_aht(bytes(6), checksum=False)


# --- fake sensors on a fake bus -----------------------------------------------------------


class FakeDevice:
    """Answers like a sensor; records the commands it gets."""

    def __init__(self, answer: Callable[[bytes, int], bytes]) -> None:
        self.answer = answer
        self.commands: list[bytes] = []
        self.unplugged = False
        self.closed = 0
        self.hang: threading.Event | None = None
        self._last = b""

    def write(self, data: bytes) -> None:
        self._check()
        self.commands.append(data)
        self._last = data

    def read(self, length: int) -> bytes:
        self._check()
        if self.hang is not None:
            self.hang.wait(5)
        return self.answer(self._last, length)

    def close(self) -> None:
        self.closed += 1

    def _check(self) -> None:
        if self.unplugged:
            raise OSError(121, "Remote I/O error")


class FakeSht:
    """SHT3x/SHT85/SHT4x: status register, measurement, optional broken checksums."""

    def __init__(self, *, sht4: bool = False, status: int = 0x0000) -> None:
        self.sht4 = sht4
        self.status = status
        self.bad_checksums = 0
        self.measurement = sht_bytes(0x6666, 0x8000)  # 25.0 °C, 50 %
        self.device = FakeDevice(self.answer)

    def answer(self, command: bytes, length: int) -> bytes:
        if command == bytes((0xF3, 0x2D)):
            word = self.status.to_bytes(2)
            return word + bytes((crc8(word),))
        if command == bytes((0x30, 0xA2)):
            raise AssertionError("no read after a soft reset")
        assert command == (bytes((0xFD,)) if self.sht4 else bytes((0x2C, 0x06)))
        assert length == 6
        if self.bad_checksums:
            self.bad_checksums -= 1
            return self.measurement[:2] + bytes(((self.measurement[2] + 1) % 256,)) + b"\0\0\0"
        return self.measurement


class FakeAht:
    def __init__(self, *, aht1x: bool = False, status: int = 0x1C) -> None:
        self.aht1x = aht1x
        self.status = status
        self.busy_reads = 0
        self.device = FakeDevice(self.answer)

    def answer(self, command: bytes, length: int) -> bytes:
        if length == 1:
            return bytes((self.status,))
        assert command == bytes((0xAC, 0x33, 0x00))
        assert length == (6 if self.aht1x else 7)
        data = aht_bytes(2**19, 393216)  # 50 %, 25 °C
        if self.busy_reads:
            self.busy_reads -= 1
            return bytes((0x9C,)) + data[1:length]
        return data[:length]

    def write_init(self) -> None:
        self.status |= 0x18


def no_sleep(_: float) -> None:
    pass


def sensor(
    sensor_type: ClimateSensorType, fake: FakeSht | FakeAht, address: int | None = None
) -> I2CClimateSensor:
    return I2CClimateSensor(sensor_type, I2CBus(3), address, transport=fake.device, sleep=no_sleep)


async def test_sht3x_reads_and_sets_up_once() -> None:
    fake = FakeSht()
    sht = sensor(ClimateSensorType.SHT3X, fake)
    first = await sht.read()
    assert first.temperature == pytest.approx(25.0, abs=0.01)
    assert first.humidity == pytest.approx(50.0, abs=0.01)
    await sht.read()
    status, measure = bytes((0xF3, 0x2D)), bytes((0x2C, 0x06))
    assert fake.device.commands == [status, measure, measure]
    assert sht.name == "SHT3x an 0x44 (I2C-Bus 3)"


def test_sht3x_soft_reset_when_status_shows_an_error() -> None:
    fake = FakeSht(status=0x0002)
    real_answer = fake.answer

    def answer(command: bytes, length: int) -> bytes:
        data = real_answer(command, length)
        if command == bytes((0xF3, 0x2D)):
            fake.status = 0x0000  # the reset helped
        return data

    fake.device.answer = answer
    sensor(ClimateSensorType.SHT3X, fake).read_blocking()
    assert bytes((0x30, 0xA2)) in fake.device.commands


def test_sht3x_status_error_is_a_failed_read_and_retried_next_time() -> None:
    fake = FakeSht(status=0x0003)
    sht = sensor(ClimateSensorType.SHT85, fake)
    with pytest.raises(SensorError, match=r"SHT85 an 0x44 \(I2C-Bus 3\): .*Statusregister"):
        sht.read_blocking()
    fake.status = 0
    assert sht.read_blocking().temperature == pytest.approx(25.0, abs=0.01)


def test_checksum_errors_are_retried_up_to_three_measurements() -> None:
    fake = FakeSht()
    fake.bad_checksums = 2
    sht = sensor(ClimateSensorType.SHT3X, fake)
    assert sht.read_blocking().humidity == pytest.approx(50.0, abs=0.01)
    assert fake.device.commands.count(bytes((0x2C, 0x06))) == 3

    fake.bad_checksums = 3
    with pytest.raises(SensorError, match=r"Prüfsumme falsch .*3 Versuche"):
        sht.read_blocking()


def test_unplugged_sensor_fails_and_works_again_when_back() -> None:
    fake = FakeSht()
    sht = sensor(ClimateSensorType.SHT3X, fake)
    sht.read_blocking()
    fake.device.unplugged = True
    with pytest.raises(SensorError, match=r"SHT3x an 0x44 \(I2C-Bus 3\) antwortet nicht"):
        sht.read_blocking()
    assert fake.device.closed == 1
    fake.device.unplugged = False
    fake.device.commands.clear()
    sht.read_blocking()
    # set up again after the error (the sensor may have been powered off)
    assert fake.device.commands[0] == bytes((0xF3, 0x2D))


def test_sht4x_resets_and_measures() -> None:
    fake = FakeSht(sht4=True)
    fake.measurement = sht_bytes(0x6666, 0xFFFF)
    reading = sensor(ClimateSensorType.SHT4X, fake, 0x46).read_blocking()
    assert reading.humidity == 100.0
    assert fake.device.commands == [bytes((0x94,)), bytes((0xFD,))]


@pytest.mark.parametrize(
    ("sensor_type", "init"),
    [
        (ClimateSensorType.AHT2X, bytes((0xBE, 0x08, 0x00))),
        (ClimateSensorType.AHT30, bytes((0xBE, 0x08, 0x00))),
        (ClimateSensorType.AHT1X, bytes((0xE1, 0x08, 0x00))),
    ],
)
def test_aht_initialises_when_not_ready(sensor_type: ClimateSensorType, init: bytes) -> None:
    fake = FakeAht(aht1x=sensor_type is ClimateSensorType.AHT1X, status=0x00)
    real_write = fake.device.write

    def write(data: bytes) -> None:
        real_write(data)
        if data == init:
            fake.write_init()

    fake.device.write = write  # type: ignore[method-assign]
    reading = sensor(sensor_type, fake).read_blocking()
    assert reading.temperature == pytest.approx(25.0, abs=0.01)
    assert reading.humidity == pytest.approx(50.0, abs=0.01)
    assert fake.device.commands == [init, bytes((0xAC, 0x33, 0x00))]


def test_aht_that_never_gets_ready_fails() -> None:
    fake = FakeAht(status=0x08)
    with pytest.raises(SensorError, match=r"AHT2x an 0x38 .*nicht initialisieren"):
        sensor(ClimateSensorType.AHT2X, fake).read_blocking()


def test_busy_aht_is_measured_again() -> None:
    fake = FakeAht()
    fake.busy_reads = 2
    aht = sensor(ClimateSensorType.AHT2X, fake)
    aht.read_blocking()
    fake.busy_reads = 3
    with pytest.raises(SensorError, match="nicht fertig, 3 Versuche"):
        aht.read_blocking()


def test_read_while_the_previous_one_hangs_fails_at_once() -> None:
    fake = FakeSht()
    sht = sensor(ClimateSensorType.SHT3X, fake)
    fake.device.hang = threading.Event()

    def hanging_read() -> None:
        sht.read_blocking()

    first = threading.Thread(target=hanging_read)
    first.start()
    try:
        for _ in range(500):
            if sht._busy.locked():
                break
            threading.Event().wait(0.002)
        with pytest.raises(SensorError, match="vorige Messung hängt noch"):
            sht.read_blocking()
    finally:
        fake.device.hang.set()
        first.join(5)


def test_two_sensors_on_one_bus_share_its_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = I2CBus(3)
    inner, outer = FakeSht(), FakeSht()
    a = I2CClimateSensor(ClimateSensorType.SHT3X, bus, transport=inner.device, sleep=no_sleep)
    b = I2CClimateSensor(ClimateSensorType.SHT3X, bus, 0x45, transport=outer.device, sleep=no_sleep)
    monkeypatch.setattr(climate, "BUS_LOCK_TIMEOUT_S", 0.01)
    with bus.lock, pytest.raises(SensorError, match="I2C-Bus ist belegt"):
        # the bus is busy: give up after the timeout instead of interleaving transfers
        b.read_blocking()
    a.read_blocking()
    b.read_blocking()
    assert b.name == "SHT3x an 0x45 (I2C-Bus 3)"


# --- i2c-dev --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (errno.ENOENT, "I2C-Bus 3 fehlt (/dev/i2c-3). Steht in /boot/firmware/config.txt"),
        (errno.EACCES, "Gruppe i2c"),
        (errno.EBUSY, "von einem Kerneltreiber belegt"),
        (121, "SHT3x an 0x44 (I2C-Bus 3) antwortet nicht"),
        (errno.ENXIO, "antwortet nicht"),
        (errno.ETIMEDOUT, "Zeitüberschreitung"),
        (errno.EINVAL, "SHT3x an 0x44 (I2C-Bus 3): kaputt"),
    ],
)
def test_i2c_error_messages(error: int, expected: str) -> None:
    message = describe_error(OSError(error, "kaputt"), name="SHT3x", bus=3, address=0x44)
    assert expected in message


def test_i2c_device_missing_bus(tmp_path: Path) -> None:
    device = I2CBus(3, dev_dir=tmp_path).device(0x44)
    with pytest.raises(FileNotFoundError):
        device.write(b"\x00")
    device.close()  # nothing open: no error


def test_i2c_device_closes_file_when_address_cannot_be_set(tmp_path: Path) -> None:
    (tmp_path / "i2c-3").write_bytes(b"")  # a plain file: the ioctl fails
    device = I2CBus(3, dev_dir=tmp_path).device(0x44)
    with pytest.raises(OSError, match=r"ioctl|Inappropriate|not supported") as exc:
        device.read(1)
    assert exc.value.errno in (errno.ENOTTY, errno.EINVAL, errno.EOPNOTSUPP)
    assert device._fd is None


# --- in the core: an unplugged sensor is an alarm, not a crash ------------------------------


class Lines:
    def __init__(self) -> None:
        self.values: dict[int, bool] = {}

    def set_values(self, values: Mapping[int, bool]) -> None:
        self.values.update(values)

    def release(self) -> None:
        pass


@contextlib.asynccontextmanager
async def running(core: Core) -> AsyncIterator[None]:
    stop = asyncio.Event()
    task = asyncio.create_task(core.run(stop))
    try:
        yield
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=2)


async def wait_until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(3):
        while not condition():  # noqa: ASYNC110 - polling state of the code under test
            await asyncio.sleep(0.005)


async def events(db: Database) -> list[history.Event]:
    return await db.read(lambda c: history.events(c, limit=100))


@pytest.fixture
def fast_core_settings() -> Iterator[CoreSettings]:
    yield CoreSettings(
        measure_interval_s=0.01,
        store_interval_s=0.05,
        sensor_timeout_s=0.5,
        sensor_failure_threshold=3,
    )


async def test_unplugged_sensor_raises_alarm_and_recovers(
    db: Database, fast_core_settings: CoreSettings
) -> None:
    fake = FakeSht()
    hardware = Hardware(
        climate=sensor(ClimateSensorType.SHT3X, fake), relays=GpioRelayBoard(Lines())
    )
    supervisor = Supervisor(on_crash=None, min_backoff_s=0.01)
    core = Core(fast_core_settings, hardware, db, supervisor=supervisor)

    async with running(core):
        await wait_until(lambda: core.status.climate is not None)
        assert core.status.climate is not None
        assert core.status.climate.temperature == pytest.approx(25.0, abs=0.01)
        fake.device.unplugged = True
        await wait_until(lambda: core.status.safe_state)
        fake.device.unplugged = False
        async with asyncio.timeout(3):
            while "safe_state_left" not in [e.kind for e in await events(db)]:  # noqa: ASYNC110
                await asyncio.sleep(0.005)

    events_ = await events(db)
    failed = next(e for e in events_ if e.kind == "sensor_failed")
    assert failed.severity == "alarm"
    assert "SHT3x an 0x44 (I2C-Bus 3) antwortet nicht" in failed.message
    assert {"safe_state_entered", "sensor_recovered"} <= {e.kind for e in events_}
