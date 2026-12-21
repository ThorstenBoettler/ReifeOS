# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import io
from collections.abc import Callable
from pathlib import Path

import pytest

from reifeos import scaletest
from reifeos.cli import EXIT_FAILURE, main
from reifeos.db import Database, calibrations
from reifeos.db._common import JsonValue
from reifeos.db.database import connect
from reifeos.hardware import HardwareUnavailableError, hx711
from reifeos.hardware.hx711 import Hx711Scale, ScaleCalibration
from test_hardware_hx711 import reifeos_hx711

PER_GRAM = 205.0
EMPTY = 76_567  # Thorsten's scale 1: offset 373.5 g at 205 per gram


def scale(words: list[int], calibration: ScaleCalibration | None = None) -> Hx711Scale:
    return Hx711Scale(reifeos_hx711(words), "Waage 1", calibration or ScaleCalibration())


def calibration_words(weight: float) -> list[int]:
    """The gain reading, step 1, step 2 with ``weight`` grams, the tare."""
    loaded = EMPTY + round(weight * PER_GRAM)
    return [EMPTY] * 22 + [loaded] * 21 + [EMPTY] * 42


def answers(*texts: str) -> tuple[list[str], Callable[[str], str]]:
    asked: list[str] = []
    replies = iter(texts)

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return next(replies)

    return asked, ask


def test_reading_lines() -> None:
    one = scale([100] * 10, ScaleCalibration(2.0, 10.0))
    assert scaletest.read_line(1, one) == ("Waage 1       40,0 g  (Rohwert 100)", True)
    one.hx.retries = 3
    assert scaletest.read_line(1, one)[0].endswith("(Rohwert 100, 3-mal wiederholt)")

    def broken() -> int:
        raise hx711.Hx711Error("nicht bereit, ist der HX711 angeschlossen?")

    two = scale([])
    two.hx.read = broken  # type: ignore[method-assign]
    assert scaletest.read_line(2, two) == (
        "Waage 2  Fehler: Waage 1: nicht bereit, ist der HX711 angeschlossen?",
        False,
    )


def test_reading_once_and_watching() -> None:
    scales = [(1, scale([100] * 20)), (2, scale([-50] * 20, ScaleCalibration(-1.0, 0.0)))]
    out = io.StringIO()
    assert scaletest.run(scales, interval=None, out=out)
    assert out.getvalue().splitlines() == [
        "Waage 1      100,0 g  (Rohwert 100)",
        "Waage 2       50,0 g  (Rohwert -50)",
    ]
    assert all(s.hx.lines.released for _, s in scales)  # type: ignore[attr-defined]

    waits: list[float] = []
    out = io.StringIO()
    scales = [(1, scale([100] * 20))]
    assert scaletest.run(scales, interval=2.0, out=out, sleep=waits.append, rounds=3)
    assert waits == [2.0, 2.0] and out.getvalue().count("Waage 1") == 3


def test_tare_and_calibration_like_the_wizard() -> None:
    out = io.StringIO()
    tared = scaletest.tare(scale([EMPTY] * 50, ScaleCalibration(PER_GRAM, 0.0)), out)
    assert tared == ScaleCalibration(PER_GRAM, EMPTY / PER_GRAM)
    assert out.getvalue() == "Tara läuft, 42 Messungen ...\n"

    asked, ask = answers("", "", "")
    one = scale(calibration_words(500))
    new = scaletest.calibrate(one, 500.0, ask=ask, out=io.StringIO())
    assert new.reference_unit == PER_GRAM and new.offset == EMPTY / PER_GRAM
    assert asked[1] == "2. Jetzt 500 g auflegen, dann Enter: "
    assert scaletest.describe_calibration(new) == "Referenzwert 205,000, Nullpunkt 373,498 g"

    asked, ask = answers("", "")
    with pytest.raises(scaletest.CalibrationError, match="Lag das Gewicht auf"):
        scaletest.calibrate(scale([EMPTY] * 50), 250.5, ask=ask, out=io.StringIO())
    assert asked[1] == "2. Jetzt 250,5 g auflegen, dann Enter: "


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "reifeos.toml"
    path.write_text(f'data_dir = "{tmp_path}"\n[hardware]\nscales = 1\n', encoding="utf-8")
    return path


def create_database(tmp_path: Path, stored: dict[str, JsonValue] | None = None) -> None:
    async def create() -> None:
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            if stored is not None:
                await db.write(lambda conn: calibrations.save(conn, "scale_1", stored))

    asyncio.run(create())


def stored_scale(tmp_path: Path) -> dict[str, JsonValue] | None:
    conn = connect(tmp_path / "reifeos.sqlite3", read_only=True)
    try:
        return calibrations.get(conn, "scale_1")
    finally:
        conn.close()


def fake_open(monkeypatch: pytest.MonkeyPatch, words: list[int]) -> list[ScaleCalibration]:
    opened: list[ScaleCalibration] = []

    def open_scale(number: int, calibration: ScaleCalibration, *, chip: object = None) -> object:
        opened.append(calibration)
        return Hx711Scale(reifeos_hx711(words), f"Waage {number}", calibration)

    monkeypatch.setattr(hx711, "open_scale", open_scale)
    return opened


def test_scale_command_reads(
    tmp_path: Path,
    config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    opened = fake_open(monkeypatch, [EMPTY] * 10)
    assert main(["--config", str(config), "scale"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Hinweis: Kalibrierung nicht lesbar, nur Rohwerte. Keine Datenbank")
    assert out.endswith(f"Waage 1    76567,0 g  (Rohwert {EMPTY})\n")
    assert opened == [ScaleCalibration()]

    pi_ager: dict[str, JsonValue] = {
        "samples": 20.0,
        "referenceunit": PER_GRAM,
        "offset": EMPTY / PER_GRAM,
    }
    create_database(tmp_path, pi_ager)
    assert main(["--config", str(config), "scale"]) == 0
    assert capsys.readouterr().out == f"Waage 1        0,0 g  (Rohwert {EMPTY})\n"
    assert opened[-1] == ScaleCalibration(PER_GRAM, EMPTY / PER_GRAM)

    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")  # no scales: both
    assert main(["--config", str(config), "scale"]) == 0
    out = capsys.readouterr().out
    assert "Hinweis: Waage 2 ist nicht kalibriert" in out and out.count("Rohwert") == 2


def test_scale_command_tares_and_calibrates(
    tmp_path: Path,
    config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base = ["--config", str(config), "scale"]
    assert main([*base, "tare", "1"]) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    pi_ager: dict[str, JsonValue] = {"samples": 20.0, "referenceunit": PER_GRAM, "offset": 0.0}
    create_database(tmp_path, pi_ager)
    fake_open(monkeypatch, [EMPTY + 2050] * 50)  # 10 g hang on it
    assert main([*base, "tare", "1"]) == 0
    out = capsys.readouterr().out
    assert "Waage 1 gespeichert: Referenzwert 205,000, Nullpunkt 383,498 g." in out
    assert "sudo systemctl restart reifeos" in out
    assert stored_scale(tmp_path) == {**pi_ager, "offset": (EMPTY + 2050) / PER_GRAM}

    fake_open(monkeypatch, calibration_words(1000))
    replies = iter(["", "", ""])
    monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
    assert main([*base, "calibrate", "1", "1000"]) == 0
    assert "Referenzwert 205,000, Nullpunkt 373,498 g" in capsys.readouterr().out
    assert stored_scale(tmp_path) == {**pi_ager, "offset": EMPTY / PER_GRAM}

    def abort(prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", abort)
    assert main([*base, "calibrate", "1", "1000"]) == EXIT_FAILURE
    assert "Abgebrochen, nichts gespeichert." in capsys.readouterr().err
    fake_open(monkeypatch, [EMPTY] * 100)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert main([*base, "calibrate", "1", "500"]) == EXIT_FAILURE
    assert "Lag das Gewicht auf? Nichts geändert. Nichts gespeichert." in capsys.readouterr().err
    assert stored_scale(tmp_path) == {**pi_ager, "offset": EMPTY / PER_GRAM}

    def busy(number: int, calibration: ScaleCalibration, *, chip: object = None) -> object:
        raise HardwareUnavailableError("Die GPIOs für Waage 1 auf /dev/gpiochip0 sind belegt.")

    monkeypatch.setattr(hx711, "open_scale", busy)
    assert main([*base, "tare", "1"]) == EXIT_FAILURE
    assert "sind belegt" in capsys.readouterr().err
    assert main([*base]) == EXIT_FAILURE
    assert "sind belegt" in capsys.readouterr().err

    with pytest.raises(SystemExit):
        main([*base, "calibrate", "1", "0"])
    assert "mehr als 0 Gramm" in capsys.readouterr().err
