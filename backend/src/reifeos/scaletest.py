# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos scale``: read, tare and calibrate the scales by hand (step 2.9).

It talks to the HX711 directly on the GPIOs, whatever ``backend`` says. While the
service runs with the real hardware, it holds those lines; then it has to be stopped
first. Tare and calibration follow Pi-Ager's scale wizard: a reading without and one
with a known weight give the reference unit, then the empty scale is tared.
"""

import time
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import TextIO

from reifeos.hardware.hx711 import Hx711Scale, ScaleCalibration, reference_unit
from reifeos.hardware.interfaces import SensorError


def _comma(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def describe_calibration(calibration: ScaleCalibration) -> str:
    return (
        f"Referenzwert {_comma(calibration.reference_unit, 3)}, "
        f"Nullpunkt {_comma(calibration.offset, 3)} g"
    )


def read_line(number: int, scale: Hx711Scale) -> tuple[str, bool]:
    """One line for a scale, and whether it answered."""
    try:
        weight = scale.read_blocking()
    except SensorError as exc:
        return f"Waage {number}  Fehler: {exc}", False
    line = f"Waage {number}  {_comma(weight, 1):>9} g  (Rohwert {scale.last_raw}"
    if scale.hx.retries:
        line += f", {scale.hx.retries}-mal wiederholt"
    return line + ")", True


def read_all(scales: Sequence[tuple[int, Hx711Scale]], out: TextIO) -> bool:
    ok = True
    for number, scale in scales:
        line, answered = read_line(number, scale)
        ok = ok and answered
        print(line, file=out)
    return ok


def run(
    scales: Sequence[tuple[int, Hx711Scale]],
    *,
    interval: float | None,
    out: TextIO,
    sleep: Callable[[float], None] = time.sleep,
    rounds: int | None = None,
) -> bool:
    """Read once, or every ``interval`` seconds until Ctrl+C (``rounds`` limits it for tests).

    The scales keep their history between rounds, so the filter works as in the service.
    Returns whether the last round reached every scale.
    """
    try:
        if interval is None:
            return read_all(scales, out)
        print(f"Lese alle {interval:g} s, Ende mit Ctrl+C.", file=out)
        done, ok = 0, True
        try:
            while True:
                print(datetime.now().strftime("%H:%M:%S"), file=out)
                ok = read_all(scales, out)
                done += 1
                if rounds is not None and done >= rounds:
                    return ok
                sleep(interval)
        except KeyboardInterrupt:
            print(file=out)
            return ok
    finally:
        for _, scale in scales:
            scale.close()


def tare(scale: Hx711Scale, out: TextIO) -> ScaleCalibration:
    """Take the current load as zero; raises :class:`SensorError`."""
    print(f"Tara läuft, {2 * (scale.samples + 1)} Messungen ...", file=out)
    scale.tare_blocking()
    return scale.calibration


class CalibrationError(Exception):
    """The calibration measured no difference; nothing is changed."""


def calibrate(
    scale: Hx711Scale, weight: float, *, ask: Callable[[str], str], out: TextIO
) -> ScaleCalibration:
    """Pi-Ager's scale wizard: without and with ``weight`` grams, then tare.

    Raises :class:`SensorError`, :class:`CalibrationError`, or whatever ``ask`` raises
    when the user aborts (``KeyboardInterrupt``, ``EOFError``).
    """
    ask("1. Waage entlasten (nur was immer dranhängt, z. B. der Haken), dann Enter: ")
    print("   messe ...", file=out)
    first = scale.reading_for_calibration()
    grams = f"{weight:g}".replace(".", ",")
    ask(f"2. Jetzt {grams} g auflegen, dann Enter: ")
    print("   messe ...", file=out)
    after = scale.reading_for_calibration()
    new = reference_unit(first, after, weight, scale.reference_unit)
    if new == 0:
        raise CalibrationError(
            "Mit und ohne Gewicht kam dasselbe heraus. Lag das Gewicht auf? Nichts geändert."
        )
    scale.calibrate(ScaleCalibration(new, scale.offset))
    ask("3. Gewicht wieder abnehmen, dann Enter: ")
    print("   Tara ...", file=out)
    scale.tare_blocking()
    return scale.calibration
