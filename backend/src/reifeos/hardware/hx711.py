# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Dateien opt/pi-ager/sensors/pi_ager_cl_sensor_hx711.py und opt/pi-ager/pi_ager_cl_scale.py,
# Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""The scales: load cells with an HX711 each (step 2.9).

The HX711 is a 24-bit converter with its own two-wire protocol: it pulls its data line
low when a conversion is ready, and every pulse on the clock line shifts out one bit,
most significant first. One to three more pulses choose channel and gain of the next
conversion (Pi-Ager: one, channel A with gain 128). A clock line held high for more than
60 µs powers the chip down; Pi-Ager does that after every reading and checks that no
pulse took 100 µs or longer, otherwise it reads again.

Everything follows Pi-Ager (``cl_sensor_hx711``, ``cl_scale`` and the tare and
calibration steps of ``cl_scale_thread``): the weight is ``raw / reference_unit -
offset``, filtered over the last 20 readings (without the smallest and the largest, then
the mean of those within one standard deviation). Tare and calibration take 20 fresh
readings each. The tests compare it with Pi-Ager's unchanged code.

Different on purpose: a reading that fails eleven times raises :class:`SensorError`
(Pi-Ager returns 0, i.e. a weight of ``-offset``), and an HX711 that is not ready
within 0.5 s fails at once (Pi-Ager reads the bits anyway).

The reference unit and the offset are the calibration ``scale_1`` or ``scale_2`` (keys
``referenceunit`` and ``offset``, as Pi-Ager's tables ``scale1_settings`` and
``scale2_settings``, which the import takes over).
"""

import asyncio
import statistics
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from reifeos.db._common import JsonValue
from reifeos.hardware.interfaces import SensorError

BITS: Final = 24
GAIN_PULSES: Final[Mapping[int, int]] = {128: 1, 64: 3, 32: 2}
"""Extra clock pulses after the bits: channel and gain of the next conversion."""
GAIN: Final = 128
"""Pi-Ager's scale thread always uses channel A with gain 128."""
READ_ATTEMPTS: Final = 11
READY_POLLS: Final = 500
READY_POLL_S: Final = 0.001
"""Wait up to 500 times 1 ms for the HX711 to be ready (Pi-Ager's ``waitForReady``)."""
POWER_DOWN_S: Final = 0.0001
MAX_PULSE_S: Final = 0.0001
"""A pulse that took this long may have powered the HX711 down (Pi-Ager: 100 µs)."""
SAMPLES: Final = 20
"""Readings in the filter, and per tare or calibration step (Pi-Ager's default; the
``samples`` in its settings table is not used)."""
LOCK_TIMEOUT_S: Final = 5.0


class ScaleLines(Protocol):
    """Clock and data line of one HX711."""

    def set_clock(self, high: bool) -> None: ...

    def data(self) -> bool:
        """``True`` while the data line is high."""
        ...

    def release(self) -> None: ...


class ScaleCalibrationError(Exception):
    """A calibration measured nothing usable; nothing is changed."""


class Hx711Error(Exception):
    """No valid reading; the message says why (German, for the user)."""


class Hx711:
    """The converter (``cl_sensor_hx711``). Blocks; meant for a worker thread."""

    def __init__(
        self,
        lines: ScaleLines,
        *,
        gain: int = GAIN,
        clock: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.lines = lines
        self._pulses = GAIN_PULSES[gain]
        self._clock = clock
        self._sleep = sleep
        self._started = False
        self.retries = 0
        """Readings repeated so far because of a slow pulse or an all-ones result."""

    def power_down(self) -> None:
        self.lines.set_clock(True)
        self._sleep(POWER_DOWN_S)

    def _wait_ready(self) -> bool:
        for _ in range(READY_POLLS):
            if not self.lines.data():
                return True
            self._sleep(READY_POLL_S)
        return not self.lines.data()

    def _pulse(self) -> tuple[int, bool]:
        """One clock pulse: the bit after it, and whether the pulse was too slow."""
        start = self._clock()
        self.lines.set_clock(True)
        self.lines.set_clock(False)
        slow = self._clock() - start >= MAX_PULSE_S
        return int(self.lines.data()), slow

    def _start(self) -> None:
        """Like Pi-Ager's constructor: power down, then one reading to set the gain."""
        self.power_down()
        self._started = True
        self.lines.set_clock(False)
        self.read()

    def read(self) -> int:
        """One conversion, signed (``cl_sensor_hx711.read``)."""
        if not self._started:
            self._start()
        for _ in range(READ_ATTEMPTS):
            self.lines.set_clock(False)  # leave power down
            if not self._wait_ready():
                self.power_down()
                raise Hx711Error("nicht bereit, ist der HX711 angeschlossen?")
            value, slow = 0, False
            for _ in range(BITS):
                bit, too_slow = self._pulse()
                slow = slow or too_slow
                value = (value << 1) | bit
            if not slow:
                for _ in range(self._pulses):
                    slow = self._pulse()[1] or slow
            if value >= 1 << (BITS - 1):
                value -= 1 << BITS
            self.power_down()
            if slow or value == -1:  # -1: sometimes the HX711 answers 0xFFFFFF
                self.retries += 1
                continue
            return value
        raise Hx711Error(f"keine gültige Messung nach {READ_ATTEMPTS} Versuchen")


def filtered_weight(history: Sequence[float]) -> float:
    """Pi-Ager's filter (``cl_scale.getWeightFiltered``) over at least one reading."""
    values = sorted(history)[1:-1] if len(history) > 3 else list(history)
    average = statistics.mean(values)
    if len(values) < 2:
        return average
    sigma = statistics.stdev(values)
    valid = [value for value in values if abs(value - average) <= sigma]
    return statistics.mean(valid) if valid else average


@dataclass(frozen=True, slots=True)
class ScaleCalibration:
    """``weight = raw / reference_unit - offset`` (offset in grams)."""

    reference_unit: float = 1.0
    offset: float = 0.0

    @classmethod
    def from_stored(cls, value: Mapping[str, JsonValue]) -> "ScaleCalibration":
        """From the calibration ``scale_N``; :class:`ValueError` says what is wrong."""
        numbers = []
        for key in ("referenceunit", "offset"):
            item = value.get(key)
            if isinstance(item, bool) or not isinstance(item, int | float):
                raise ValueError(f"{key} fehlt oder ist keine Zahl")
            numbers.append(float(item))
        return cls(*numbers)

    def stored(self, previous: Mapping[str, JsonValue] | None = None) -> dict[str, JsonValue]:
        """As calibration ``scale_N``, keeping the other keys of ``previous`` (Pi-Ager's)."""
        return {**(previous or {}), "referenceunit": self.reference_unit, "offset": self.offset}


def scale_calibration(
    number: int, stored: Mapping[str, Mapping[str, JsonValue]]
) -> tuple[ScaleCalibration, str | None]:
    """The calibration of scale ``number`` and, if it is missing or broken, why."""
    value = stored.get(f"scale_{number}")
    hint = f"reifeos scale calibrate {number} GRAMM"
    if value is None:
        return ScaleCalibration(), f"Waage {number} ist nicht kalibriert: {hint}"
    try:
        return ScaleCalibration.from_stored(value), None
    except ValueError as exc:
        return ScaleCalibration(), f"Waage {number}: Kalibrierung ungültig ({exc}): {hint}"


def reference_unit(first: float, after: float, weight: float, old_reference_unit: float) -> float:
    """The new reference unit from a calibration (``calculate_reference_unit``).

    ``first`` and ``after`` are filtered readings without and with ``weight`` grams,
    taken with ``old_reference_unit``.
    """
    return (after - first) / weight * old_reference_unit


class Hx711Scale:
    """A scale with its HX711 (implements ``Scale``), like Pi-Ager's ``cl_scale``."""

    def __init__(
        self,
        hx: Hx711,
        name: str,
        calibration: ScaleCalibration = ScaleCalibration(),
        samples: int = SAMPLES,
    ) -> None:
        self.hx = hx
        self.name = name
        self.samples = samples
        self.reference_unit = 1.0
        self.offset = 0.0
        self.calibrate(calibration)
        self.history: list[float] = []
        self.last_raw: int | None = None
        self._lock = threading.Lock()

    @property
    def calibration(self) -> ScaleCalibration:
        return ScaleCalibration(self.reference_unit, self.offset)

    def calibrate(self, calibration: ScaleCalibration) -> None:
        # Pi-Ager's setReferenceUnit: 0 would divide by zero, it counts as 1
        self.reference_unit = calibration.reference_unit or 1.0
        self.offset = calibration.offset

    # --- cl_scale, step by step -----------------------------------------------------

    def _weight(self) -> float:
        raw = self.hx.read()
        self.last_raw = raw
        value: float = raw
        value /= self.reference_unit
        value -= self.offset
        return value

    def _filtered(self) -> float:
        while len(self.history) < 3:
            self.history.append(self._weight())
        self.history.append(self._weight())
        self.history = self.history[-self.samples :]
        return filtered_weight(self.history)

    def _filtered_fresh(self) -> float:
        """``getWeightFilteredFlushingHistory``: forget the history, take new readings."""
        self.history = []
        for _ in range(self.samples):
            self.history.append(self._weight())
        return self._filtered()

    def _tare(self) -> float:
        self.offset = 0.0
        offset = self._filtered_fresh()
        self.offset = offset
        self._filtered_fresh()  # fill the history again, with the new offset
        return offset

    def _locked[T](self, action: Callable[[], T]) -> T:
        if not self._lock.acquire(timeout=LOCK_TIMEOUT_S):
            raise SensorError(f"{self.name}: belegt (Tara oder Kalibrierung läuft).")
        try:
            return action()
        except Hx711Error as exc:
            raise SensorError(f"{self.name}: {exc}") from exc
        except OSError as exc:
            raise SensorError(f"{self.name}: {exc.strerror or exc}") from exc
        finally:
            self._lock.release()

    # --- what the core and the commands use ---------------------------------------------

    def read_blocking(self) -> float:
        """Grams, filtered over the last readings, one new reading per call."""
        return self._locked(lambda: round(self._filtered(), 3))

    async def read(self) -> float:
        return await asyncio.to_thread(self.read_blocking)

    def tare_blocking(self) -> float:
        """Set the current load as zero (``tara_scale``); returns the new offset."""
        return self._locked(self._tare)

    async def tare(self) -> None:
        await asyncio.to_thread(self.tare_blocking)

    def reading_for_calibration(self) -> float:
        """A filtered reading from fresh readings, for a calibration step."""
        return self._locked(self._filtered_fresh)

    # --- through the API (step 3.2), not in Pi-Ager --------------------------------------

    def recalibrate(self, calibration: ScaleCalibration) -> None:
        """Use another calibration from now on; the filter forgets the old readings."""

        def change() -> None:
            self.calibrate(calibration)
            self.history = []

        self._locked(change)

    def calibrate_with_weight(self, weight: float) -> ScaleCalibration:
        """The second step of a calibration through the API; the first was the tare.

        The scale was tared empty, now ``weight`` grams lie on it. Like Pi-Ager's wizard
        (:func:`reference_unit` with 0 for the empty scale, as it is tared), only the
        zero point is converted to the new reference unit instead of taring once more
        without the weight: that gives the same zero point.
        """

        def calibrate() -> ScaleCalibration:
            after = self._filtered_fresh()
            new = reference_unit(0.0, after, weight, self.reference_unit)
            if new == 0:
                raise ScaleCalibrationError(
                    "Mit und ohne Gewicht kam dasselbe heraus. Lag das Gewicht auf? "
                    "Nichts geändert."
                )
            self.offset = self.offset * self.reference_unit / new
            self.reference_unit = new
            self._filtered_fresh()
            return self.calibration

        return self._locked(calibrate)

    def close(self) -> None:
        self.hx.lines.release()


def open_scale(
    number: int, calibration: ScaleCalibration, *, chip: str | None = None
) -> Hx711Scale:
    """Scale 1 or 2 on Pi-Ager's GPIOs; the HX711 is woken up by the first reading."""
    from reifeos.hardware import gpio

    data_pin, clock_pin = gpio.SCALE_PINS[number]
    lines = gpio.open_scale_lines(number, chip=chip)
    name = f"Waage {number} (HX711, Daten GPIO {data_pin}, Takt GPIO {clock_pin})"
    return Hx711Scale(Hx711(lines), name, calibration)
