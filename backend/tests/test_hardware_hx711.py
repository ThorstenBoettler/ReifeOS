# SPDX-License-Identifier: GPL-3.0-only
"""The scales against Pi-Ager's unchanged code (tests/piager_hx711_reference.py)."""

import importlib.util
import random
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import pytest

from reifeos.db._common import JsonValue
from reifeos.hardware import SensorError
from reifeos.hardware.hx711 import (
    BITS,
    READ_ATTEMPTS,
    Hx711,
    Hx711Error,
    Hx711Scale,
    ScaleCalibration,
    filtered_weight,
    reference_unit,
    scale_calibration,
)

REFERENCE = Path(__file__).with_name("piager_hx711_reference.py")
SAMPLE = Path(__file__).parent / "data" / "pi-ager-9caf293.sqlite3"
READY_DELAY_S = 0.0025
"""A conversion is ready this long after the HX711 woke up (three polls of 1 ms)."""


def load_reference() -> Any:
    spec = importlib.util.spec_from_file_location("piager_hx711_reference", REFERENCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def perf_counter(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeHx711:
    """An HX711 on two GPIO lines, simulated pulse by pulse.

    It answers with ``words`` (24 bit, unsigned), one per conversion. A conversion is
    ready :data:`READY_DELAY_S` after waking up. A clock pulse listed in ``slow`` (as
    ``(conversion, pulse)``, both counted from 1) takes 150 µs, which powers the chip
    down. Every call takes 1 µs of the simulated clock.
    """

    def __init__(
        self,
        clock: FakeClock,
        words: Iterable[int],
        slow: Iterable[tuple[int, int]] = (),
        ready_delay: float = READY_DELAY_S,
    ) -> None:
        self.clock = clock
        self.words: Iterator[int] = iter(words)
        self.slow = set(slow)
        self.ready_delay = ready_delay
        self.high = True
        self.rose_at = -1.0  # powered down, as after power-on with the clock high
        self.ready_at = float("inf")
        self.word: int | None = None
        self.conversions = 0
        self.shifted = 0
        self.pulses = 0
        self.released = False

    def _powered_down(self) -> bool:
        return self.high and self.clock.now - self.rose_at >= 60e-6

    def set_clock(self, high: bool) -> None:
        self.clock.now += 1e-6
        if high and not self.high:
            self.high, self.rose_at = True, self.clock.now
            self.pulses += 1
            if self.word is not None:
                self.shifted += 1
                if (self.conversions, self.shifted) in self.slow:
                    self.clock.now += 150e-6
        elif not high and self.high:
            powered_down = self._powered_down()
            self.high = False
            if powered_down or (self.word is not None and self.shifted > BITS):
                self.word = None  # woken up, or the conversion was read: start the next
                self.ready_at = self.clock.now + self.ready_delay

    def data(self) -> bool:
        self.clock.now += 1e-6
        if self._powered_down():
            return True
        if self.word is None:
            if self.clock.now < self.ready_at:
                return True
            self.word = next(self.words)
            self.conversions += 1
            self.shifted = 0
            return False
        if self.shifted == 0:
            return False
        if self.shifted <= BITS:
            return bool((self.word >> (BITS - self.shifted)) & 1)
        return True

    def release(self) -> None:
        self.released = True

    # as Pi-Ager's stand-in for RPi.GPIO calls it
    def set_sck(self, level: bool) -> None:
        self.set_clock(level)

    def dout(self) -> int:
        return int(self.data())


def unsigned(value: int) -> int:
    return value & 0xFFFFFF


def reifeos_hx711(words: Iterable[int], slow: Iterable[tuple[int, int]] = ()) -> Hx711:
    clock = FakeClock()
    chip = FakeHx711(clock, [unsigned(w) for w in words], slow)
    return Hx711(chip, clock=clock.perf_counter, sleep=clock.sleep)


def piager_scale(
    words: Iterable[int], slow: Iterable[tuple[int, int]] = ()
) -> tuple[Any, Any, FakeHx711]:
    """Pi-Ager's ``cl_scale`` on a simulated HX711 (it reads once to set the gain)."""
    ref = load_reference()
    ref.clock = FakeClock()
    ref.chip = FakeHx711(ref.clock, [unsigned(w) for w in words], slow)
    return ref, ref.cl_scale(dout=5, pd_sck=6), ref.chip


def noisy(rng: random.Random, base: int, count: int, spread: int, spikes: float) -> list[int]:
    words = []
    for _ in range(count):
        value = base + rng.randint(-spread, spread)
        if rng.random() < spikes:
            value += rng.choice([-1, 1]) * rng.randint(10_000, 2_000_000)
        words.append(max(-(1 << 23), min((1 << 23) - 2, value)))
    return words


def test_reading_bit_by_bit_like_piager() -> None:
    words = [0, 1, -2, 8_388_606, -8_388_608, 123_456, -654_321, 0xFFFFFF, 42, 7, 9, 11]
    slow = [(3, 5), (4, 24), (5, 25), (9, 1)]  # pulses in the data and in the gain part
    _, scale, ref_chip = piager_scale(words, slow)
    expected = [scale.read() for _ in range(6)]
    hx = reifeos_hx711(words, slow)
    chip = hx.lines
    assert isinstance(chip, FakeHx711)
    assert [hx.read() for _ in range(6)] == expected
    # conversion 1 sets the gain; 3, 4, 5 and 9 had a slow pulse, 8 was 0xFFFFFF (-1)
    assert expected == [1, 123_456, -654_321, 7, 9, 11]
    # the same pulses, but for one: RPi.GPIO starts the clock low, ReifeOS requests it high
    assert chip.pulses == ref_chip.pulses - 1
    assert chip.conversions == ref_chip.conversions == 12
    assert hx.retries == 5


def test_after_eleven_failures_piager_reads_0_and_reifeos_raises() -> None:
    words = [5] + [-1] * READ_ATTEMPTS  # 0xFFFFFF every time after the gain reading
    _, scale, _ = piager_scale(words)
    assert scale.read() == 0  # Pi-Ager: a weight of -offset
    hx = reifeos_hx711(words)
    with pytest.raises(Hx711Error, match="keine gültige Messung nach 11 Versuchen"):
        hx.read()


def test_a_missing_hx711_is_not_ready() -> None:
    clock = FakeClock()
    chip = FakeHx711(clock, [], ready_delay=10.0)
    hx = Hx711(chip, clock=clock.perf_counter, sleep=clock.sleep)
    with pytest.raises(Hx711Error, match="nicht bereit"):
        hx.read()
    assert 0.5 <= clock.now < 0.51 and chip.high  # waited 500 times 1 ms, powered down


@pytest.mark.parametrize("seed", range(30))
def test_weights_like_piager(seed: int) -> None:
    rng = random.Random(seed)
    base = rng.randint(-500_000, 500_000)
    words = noisy(rng, base, 200, rng.choice([0, 5, 300, 5000]), rng.choice([0.0, 0.05, 0.3]))
    calibration = ScaleCalibration(
        rng.choice([0.1, 1.0, 205.0, -48.7, 211.25]), rng.choice([0.0, 373.5, -12.25])
    )
    samples = rng.choice([1, 3, 4, 20])
    _, scale, _ = piager_scale(words)
    scale.setReferenceUnit(calibration.reference_unit)
    scale.setOffset(calibration.offset)
    scale.setSamples(samples)
    expected = [round(scale.getWeightFiltered(), 3) for _ in range(40)]

    ours = Hx711Scale(reifeos_hx711(words), "Waage 1", calibration, samples)
    assert [ours.read_blocking() for _ in range(40)] == expected


def test_the_filter() -> None:
    assert filtered_weight([5.0]) == 5.0
    assert filtered_weight([1.0, 3.0]) == 2.0  # mean within one standard deviation
    assert filtered_weight([1.0, 2.0, 3.0]) == 2.0
    assert filtered_weight([4.0, 4.0, 4.0, 4.0]) == 4.0  # no spread: all are valid
    assert filtered_weight([1000.0, 10.0, 11.0, 12.0, 10.5, -900.0]) == pytest.approx(10.75)


@pytest.mark.parametrize("seed", range(10))
def test_tare_like_piager(seed: int) -> None:
    rng = random.Random(seed)
    words = noisy(rng, rng.randint(-200_000, 200_000), 200, 400, 0.1)
    calibration = ScaleCalibration(rng.choice([205.0, 0.1, -98.5]), rng.choice([0.0, 373.5]))
    ref, scale, _ = piager_scale(words)
    ref.tables = {"scale1_settings": {"offset": calibration.offset}, "current_values": {}}
    scale.setReferenceUnit(calibration.reference_unit)
    scale.setOffset(calibration.offset)
    thread = ref.cl_scale_thread(0)
    thread.tara_scale(scale, "status_tara_scale1", "scale1_settings")
    expected_offset = ref.tables["scale1_settings"]["offset"]
    assert ref.tables["current_values"]["status_tara_scale1"] == 0
    expected = [round(scale.getWeightFiltered(), 3) for _ in range(10)]

    ours = Hx711Scale(reifeos_hx711(words), "Waage 1", calibration)
    assert ours.tare_blocking() == expected_offset
    assert ours.calibration == ScaleCalibration(calibration.reference_unit, expected_offset)
    assert [ours.read_blocking() for _ in range(10)] == expected


@pytest.mark.parametrize("seed", range(10))
def test_calibration_like_piager(seed: int) -> None:
    rng = random.Random(seed)
    empty, per_gram = rng.randint(-100_000, 100_000), rng.choice([205.0, -211.5, 48.25])
    weight = rng.choice([100, 500, 1000, 2500])
    spikes = rng.choice([0.0, 0.1])
    words = noisy(rng, empty, 22, 300, spikes)  # the gain reading and step 1
    words += noisy(rng, empty + round(weight * per_gram), 21, 300, spikes)  # step 2
    old = ScaleCalibration(rng.choice([1.0, 0.1, 205.0]), rng.choice([0.0, 373.5]))
    ref, scale, _ = piager_scale(words)
    table = {"referenceunit": old.reference_unit, "offset": old.offset}
    ref.tables = {"scale1_settings": table, "current_values": {"calibrate_weight": weight}}
    scale.setReferenceUnit(old.reference_unit)
    scale.setOffset(old.offset)
    thread = ref.cl_scale_thread(0)
    first = thread.get_first_calibrate_measure(scale, "scale1_settings", "calibrate_scale1")
    thread.calculate_reference_unit(scale, "calibrate_scale1", "scale1_settings", first)
    assert ref.tables["current_values"]["calibrate_scale1"] == 4  # done
    expected = ref.tables["scale1_settings"]["referenceunit"]

    ours = Hx711Scale(reifeos_hx711(words), "Waage 1", old)
    before = ours.reading_for_calibration()
    after = ours.reading_for_calibration()
    assert before == first
    assert reference_unit(before, after, weight, ours.reference_unit) == expected
    if not spikes:
        assert expected == pytest.approx(per_gram, rel=0.01)


def test_a_calibration_without_weight_fails_like_piager() -> None:
    ref, scale, _ = piager_scale([10] * 50)
    table = {"referenceunit": 1.0, "offset": 0.0}
    ref.tables = {"scale1_settings": table, "current_values": {"calibrate_weight": 500}}
    thread = ref.cl_scale_thread(0)
    first = thread.get_first_calibrate_measure(scale, "scale1_settings", "calibrate_scale1")
    thread.calculate_reference_unit(scale, "calibrate_scale1", "scale1_settings", first)
    assert ref.tables["current_values"]["calibrate_scale1"] == 5  # failed, old value kept
    assert reference_unit(first, first, 500, 1.0) == 0


def test_errors_are_sensor_errors() -> None:
    clock = FakeClock()
    chip = FakeHx711(clock, [], ready_delay=10.0)
    scale = Hx711Scale(Hx711(chip, clock=clock.perf_counter, sleep=clock.sleep), "Waage 2")
    with pytest.raises(SensorError, match="Waage 2: nicht bereit"):
        scale.read_blocking()

    class Broken:
        def set_clock(self, high: bool) -> None:
            raise OSError(5, "Input/output error")

        def data(self) -> bool:
            return False

        def release(self) -> None:
            pass

    with pytest.raises(SensorError, match="Waage 2: Input/output error"):
        Hx711Scale(Hx711(Broken()), "Waage 2").read_blocking()


def test_one_scale_does_one_thing_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    from reifeos.hardware import hx711

    monkeypatch.setattr(hx711, "LOCK_TIMEOUT_S", 0.01)
    scale = Hx711Scale(reifeos_hx711([1] * 10), "Waage 1")
    started, release = threading.Event(), threading.Event()

    def slow_read() -> int:
        started.set()
        release.wait(5)
        return 1

    monkeypatch.setattr(scale.hx, "read", slow_read)
    worker = threading.Thread(target=scale.tare_blocking)
    worker.start()
    started.wait(5)
    with pytest.raises(SensorError, match="belegt"):
        scale.read_blocking()
    release.set()
    worker.join(5)


async def test_async_read_and_tare_and_close() -> None:
    scale = Hx711Scale(reifeos_hx711([100] * 60), "Waage 1", ScaleCalibration(2.0, 0.0))
    assert await scale.read() == 50.0
    await scale.tare()
    assert scale.offset == 50.0 and await scale.read() == 0.0
    assert scale.last_raw == 100
    scale.close()
    assert isinstance(scale.hx.lines, FakeHx711) and scale.hx.lines.released


def test_calibrations_as_pi_ager_stores_them() -> None:
    conn = sqlite3.connect(f"file:{SAMPLE}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT key, value FROM scale1_settings").fetchall()
    finally:
        conn.close()
    stored: dict[str, JsonValue] = dict(rows)
    assert ScaleCalibration.from_stored(stored) == ScaleCalibration(0.1, 535.1)
    new = ScaleCalibration(205.0, 373.5).stored(stored)
    assert (new["referenceunit"], new["offset"], new["samples"]) == (205.0, 373.5, 20.0)
    assert ScaleCalibration(1.5, 2).stored() == {"referenceunit": 1.5, "offset": 2}

    assert scale_calibration(1, {"scale_1": stored}) == (ScaleCalibration(0.1, 535.1), None)
    assert scale_calibration(2, {}) == (
        ScaleCalibration(),
        "Waage 2 ist nicht kalibriert: reifeos scale calibrate 2 GRAMM",
    )
    calibration, problem = scale_calibration(1, {"scale_1": {"offset": 1}})
    assert calibration == ScaleCalibration()
    assert problem == (
        "Waage 1: Kalibrierung ungültig (referenceunit fehlt oder ist keine Zahl): "
        "reifeos scale calibrate 1 GRAMM"
    )


def test_a_reference_unit_of_0_counts_as_1_like_piager() -> None:
    _, scale, _ = piager_scale([10] * 10)
    scale.setReferenceUnit(0)
    ours = Hx711Scale(reifeos_hx711([10] * 10), "Waage 1", ScaleCalibration(0.0, 0.0))
    assert ours.reference_unit == scale.REFERENCE_UNIT == 1
