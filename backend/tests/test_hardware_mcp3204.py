# SPDX-License-Identifier: GPL-3.0-only
"""Meat probes and current sensor on the MCP3204 against Pi-Ager's code (step 2.8)."""

import ctypes
import errno
import importlib
import random
import sqlite3
import struct
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from reifeos.db._common import JsonValue
from reifeos.hardware import SensorError, spi
from reifeos.hardware.mcp3204 import (
    PROBE_TYPES,
    CurrentType,
    Mcp3204,
    Mcp3204CurrentSensor,
    Mcp3204MeatProbes,
    NtcType,
    ProbeSetup,
    find_type,
    ntc_resistance,
    probe_calibration,
    probe_from_calibration,
    probe_setup,
)

SAMPLE = Path(__file__).parent / "data" / "pi-ager-9caf293.sqlite3"
NTC_TYPES = {n: t for n, t in PROBE_TYPES.items() if isinstance(t, NtcType)}
CURRENT_TYPES = {n: t for n, t in PROBE_TYPES.items() if isinstance(t, CurrentType)}

type RawSource = Callable[[int], int]


def load_reference() -> Any:
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        sys.modules.pop("piager_mcp3204_reference", None)
        return importlib.import_module("piager_mcp3204_reference")
    finally:
        sys.path.pop(0)


class FakeConverter:
    """An MCP3204 on the bus: answers each transfer with what ``raw`` says."""

    def __init__(self, raw: RawSource) -> None:
        self.raw = raw
        self.transfers: list[list[int]] = []
        self.closed = 0

    def transfer(self, data: bytes) -> bytes:
        self.transfers.append(list(data))
        channel = ((data[0] & 1) << 2) | (data[1] >> 6)
        value = self.raw(channel)
        return bytes([0, (value >> 8) & 15, value & 255])

    def close(self) -> None:
        self.closed += 1


def sequence(values: list[int]) -> RawSource:
    items: Iterator[int] = iter(values)
    return lambda channel: next(items)


def piager_config(number: int) -> dict[str, object]:
    """The row of Pi-Ager's table ``meat_sensortypes``, as ``getValue`` gets it."""
    conn = sqlite3.connect(f"file:{SAMPLE}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM meat_sensortypes WHERE id = ?", (number,)).fetchone()
    finally:
        conn.close()
    return dict(row)


def test_the_probe_types_are_pi_agers() -> None:
    conn = sqlite3.connect(f"file:{SAMPLE}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT id, name, a, b, c, Rn, Mode, RefVoltage, Sensitivity, Turns, nAverage "
        "FROM meat_sensortypes WHERE id > 0 ORDER BY id"
    ).fetchall()
    conn.close()
    assert [row[0] for row in rows] == list(PROBE_TYPES)
    for number, name, a, b, c, rn, mode, ref, sensitivity, turns, samples in rows:
        expected = (
            NtcType(name, a, b, c, rn)
            if mode is None
            else CurrentType(name, mode == "AC", ref, sensitivity, turns, samples)
        )
        assert PROBE_TYPES[number] == expected
    assert find_type("fantast") == (1, PROBE_TYPES[1])
    assert find_type(" 18 ") == (18, PROBE_TYPES[18])
    with pytest.raises(KeyError):
        find_type("Bratenthermometer")


@pytest.mark.parametrize("channel", range(4))
def test_commands_and_replies_as_pi_ager(channel: int) -> None:
    ref = load_reference()
    rnd = random.Random(channel)
    values = [rnd.randint(0, 4095) for _ in range(50)]
    ref.raw_values = sequence(values)
    mcp = ref.MCP3204(spi_device=1, spi_channel=0)
    expected = [mcp.read(channel) for _ in values]
    fake = FakeConverter(sequence(values))
    adc = Mcp3204(fake)
    assert [adc.read(channel) for _ in values] == expected == values
    assert fake.transfers == ref.transfers
    assert ref.opened[0] == (1, 0, 100_000)  # /dev/spidev1.0 at 100 kHz, like ReifeOS


@pytest.mark.parametrize("number", list(NTC_TYPES))
def test_temperatures_as_pi_ager(number: int) -> None:
    ref = load_reference()
    convert = ref.CONVERT_MCP()
    config = piager_config(number)
    rnd = random.Random(number)
    means = [*range(0, 4096, 9), 14, 15, 16, 4079, 4080, 4081, 4095]
    for mean in means:
        for spread in (0, 3, 40):
            values = [min(4095, max(0, mean + rnd.randint(-spread, spread))) for _ in range(10)]
            ref.raw_values = sequence(values)
            expected, unit = convert.getValue(config, number % 4)
            adc = Mcp3204(FakeConverter(sequence(values)))
            assert adc.temperature(number % 4, NTC_TYPES[number]) == expected, values
            assert unit == "T"


@pytest.mark.parametrize("seed", range(40))
def test_currents_as_pi_ager(seed: int) -> None:
    ref = load_reference()
    convert = ref.CONVERT_MCP()
    rnd = random.Random(seed)
    for number, probe in CURRENT_TYPES.items():
        config = piager_config(number)
        centre = round(probe.ref_voltage / 3.3 * 4095)
        amplitude = rnd.choice([0, 3, 60, 400, 2100])
        values = [
            min(4095, max(0, centre + round(amplitude * rnd.uniform(-1, 1))))
            for _ in range(probe.samples)
        ]
        if rnd.random() < 0.2:
            values[rnd.randrange(len(values))] = rnd.choice([0, 7, 4088, 4095])
        ref.raw_values = sequence(values)
        ref.transfers.clear()
        expected, unit = convert.getValue(config, 3)
        fake = FakeConverter(sequence(values))
        assert Mcp3204(fake).current(3, probe) == expected, (number, values)
        assert unit == "A"
        assert len(fake.transfers) == len(ref.transfers)  # stops at the same reading


async def test_meat_probes_read_every_configured_channel() -> None:
    raws = {0: 2000, 1: 4095, 2: 1500, 3: 1000}
    fake = FakeConverter(lambda channel: raws[channel])
    probes = Mcp3204MeatProbes(Mcp3204(fake), [PROBE_TYPES[1], PROBE_TYPES[1], None])  # type: ignore[list-item]
    assert probes.channels == 3
    first, unplugged, no_type = await probes.read()
    assert first == pytest.approx(27.5, abs=0.01)
    assert (unplugged, no_type) == (None, None)
    assert {t[1] >> 6 for t in fake.transfers} == {0, 1}  # channel 3 without a type: not read
    assert ntc_resistance(2000) == pytest.approx(44.9, abs=0.1)


async def test_current_sensor_reads_channel_4() -> None:
    probe = CURRENT_TYPES[18]
    centre = round(probe.ref_voltage / 3.3 * 4095)
    wave = [centre + round(500 * (-1) ** i) for i in range(probe.samples)]
    fake = FakeConverter(sequence(wave))
    sensor = Mcp3204CurrentSensor(Mcp3204(fake), probe)
    assert await sensor.read() == pytest.approx(500 * 3.3 / 4095 / 82.9 / 3 * 1000, abs=0.01)
    assert {(t[0], t[1]) for t in fake.transfers} == {(6, 0xC0)}  # channel 4 = index 3
    with pytest.raises(SensorError, match="ist er angeschlossen"):
        await Mcp3204CurrentSensor(Mcp3204(FakeConverter(lambda c: 0)), probe).read()


async def test_bus_errors_become_sensor_errors(tmp_path: Path) -> None:
    class Broken(FakeConverter):
        def transfer(self, data: bytes) -> bytes:
            raise OSError(errno.EIO, "Input/output error")

    broken = Broken(lambda c: 0)
    with pytest.raises(SensorError, match="Fleischfühler: Input/output error"):
        await Mcp3204MeatProbes(Mcp3204(broken), [PROBE_TYPES[3]]).read()  # type: ignore[list-item]
    assert broken.closed == 1  # opened again on the next reading

    missing = spi.SpiDevice(1, dev_dir=tmp_path)
    with pytest.raises(SensorError, match="dtoverlay=spi1-1cs,cs0_pin=16"):
        Mcp3204MeatProbes(Mcp3204(missing), [PROBE_TYPES[3]]).read_blocking()  # type: ignore[list-item]

    adc = Mcp3204(FakeConverter(lambda c: 2000))
    adc.lock.acquire()
    sensor = Mcp3204CurrentSensor(adc, CURRENT_TYPES[18])
    monkey_timeout = pytest.MonkeyPatch()
    monkey_timeout.setattr("reifeos.hardware.mcp3204.LOCK_TIMEOUT_S", 0.01)
    try:
        with pytest.raises(SensorError, match="Wandler \\(MCP3204\\) ist belegt"):
            sensor.read_blocking()
    finally:
        monkey_timeout.undo()
        adc.lock.release()


def test_spi_errors_say_what_to_check() -> None:
    path = Path("/dev/spidev1.0")
    assert "Gruppe spi" in spi.describe_error(OSError(errno.EACCES, "x"), path=path, bus=1)
    assert spi.describe_error(OSError(errno.EIO, "kaputt"), path=path, bus=1) == (
        "/dev/spidev1.0: kaputt"
    )


def test_spi_transfer_hands_the_kernel_one_message(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[int, bytes]] = []

    def ioctl(fd: int, request: int, arg: bytes) -> bytes:
        calls.append((request, bytes(arg)))
        if request == spi.SPI_IOC_MESSAGE_1:  # what the kernel does: answer into rx_buf
            tx, rx, length, *_ = struct.unpack("=QQIIHBBBBBB", arg)
            sent = ctypes.string_at(tx, length)
            ctypes.memmove(rx, bytes(b ^ 0xFF for b in sent), length)
        return arg

    monkeypatch.setattr("reifeos.hardware.spi.os.open", lambda path, flags: 99)
    monkeypatch.setattr("reifeos.hardware.spi.os.close", lambda fd: None)
    monkeypatch.setattr("reifeos.hardware.spi.fcntl.ioctl", ioctl)
    device = spi.SpiDevice(1, speed_hz=100_000)
    assert device.transfer(b"\x06\x40\x00") == b"\xf9\xbf\xff"
    assert device.transfer(b"\x07") == b"\xf8"  # opened once
    mode, speed, message, _ = calls
    assert mode == (spi.SPI_IOC_WR_MODE, b"\x00")
    assert speed == (spi.SPI_IOC_WR_MAX_SPEED_HZ, struct.pack("=I", 100_000))
    assert len(message[1]) == 32
    assert struct.unpack("=QQIIHBBBBBB", message[1])[2:] == (3, 100_000, 0, 8, 0, 0, 0, 0, 0)
    device.close()
    device.close()


def test_probe_types_are_stored_as_calibrations() -> None:
    for number, probe in PROBE_TYPES.items():
        stored = probe_calibration(number, probe)
        assert stored["type_id"] == number
        assert probe_from_calibration(stored) == probe
    imported: dict[str, JsonValue] = {  # as the Pi-Ager import stores Thorsten's probe 1
        "type_id": 1,
        "name": "Fantast",
        "a": 0.003355834,
        "b": 0.00025698192,
        "c": 1.6391056e-06,
        "rn": 50.08,
    }
    assert probe_from_calibration(imported) == PROBE_TYPES[1]
    cases: list[tuple[dict[str, JsonValue], str]] = [
        ({"name": "x", "a": 1, "b": 1, "c": 1}, "rn fehlt"),
        ({"name": "x", "a": 1, "b": 1, "c": 1, "rn": 0}, "rn muss größer als 0"),
        ({"name": "x", "a": True, "b": 1, "c": 1, "rn": 1}, "a fehlt oder ist keine Zahl"),
        ({"mode": "XY"}, "AC oder DC"),
        (
            {"mode": "AC", "ref_voltage": 1, "sensitivity": 0, "turns": 1, "n_average": 1},
            "nicht 0 sein",
        ),
    ]
    for broken, message in cases:
        with pytest.raises(ValueError, match=message):
            probe_from_calibration(broken)


def test_probe_setup_from_the_calibrations() -> None:
    fantast = probe_calibration(1, PROBE_TYPES[1])
    lem_dc = probe_calibration(19, PROBE_TYPES[19])
    setup = probe_setup(2, True, {"meat_probe_1": fantast, "meat_probe_4": lem_dc})
    assert setup.meat == (PROBE_TYPES[1], None)
    assert setup.current == PROBE_TYPES[19]  # Pi-Ager's probe 4 as current sensor
    assert setup.problems == (
        "Fühler 2 hat keinen Typ und zeigt nichts an: reifeos probes set 2 TYP",
    )

    setup = probe_setup(
        4, False, {f"meat_probe_{n}": fantast for n in (1, 2, 3)} | {"meat_probe_4": lem_dc}
    )
    assert setup.meat == (PROBE_TYPES[1],) * 3 + (None,) and setup.current is None
    assert "Fühler 4 ist als Stromsensor eingestellt (LEM-HO6P-DC)" in setup.problems[0]

    setup = probe_setup(0, True, {"meat_probe_4": fantast, "meat_probe_2": {"name": "kaputt"}})
    assert setup.meat == () and setup.current == PROBE_TYPES[18]
    assert setup.problems == (
        "Fühler 2: gespeicherter Typ ungültig (a fehlt oder ist keine Zahl)",
        "Kanal 4 ist als Fühler Fantast eingestellt, mit current_sensor misst er aber den "
        "Strom; es gilt LEM-HO6P-AC",
    )
    assert probe_setup(0, False, {}) == ProbeSetup()
