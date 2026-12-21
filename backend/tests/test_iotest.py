# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import io
import json
import logging
import signal
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from reifeos import iotest, systemd
from reifeos.cli import EXIT_FAILURE, main
from reifeos.control import settings as control_settings
from reifeos.control.alarms import BeepPattern
from reifeos.control.monitoring_settings import BeepPatternSettings, BuzzerSettings
from reifeos.db import Database
from reifeos.hardware import HardwareUnavailableError, gpio
from reifeos.hardware.gpio import BUZZER_PIN, INPUT_PINS, SWITCH_PIN, GpioBuzzer, GpioInputs
from reifeos.hardware.simulator_control import CONTROL_FILENAME, read_control


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "reifeos.toml"
    path.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    return path


# --- reifeos simulate ----------------------------------------------------------------------


def test_simulate_changes_one_thing_at_a_time(
    tmp_path: Path, config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--config", str(config), "simulate"]
    control = tmp_path / CONTROL_FILENAME
    assert main(base) == 0
    out = capsys.readouterr().out
    assert out.startswith("Simulierter Schrank:\n  Schalter:   offen\n")
    assert "Kompressor: läuft normal (wie compressor_fault in der Konfiguration)" in out
    assert not control.exists()

    assert main([*base, "switch", "closed"]) == 0
    assert main([*base, "battery", "low"]) == 0
    assert main([*base, "compressor", "no_stop"]) == 0
    out = capsys.readouterr().out
    assert "  Schalter:   geschlossen\n  USV-Akku:   schwach\n" in out
    assert "Kompressor: geht nicht aus\n" in out
    assert "übernimmt es in unter einer Sekunde" in out
    assert json.loads(control.read_text(encoding="utf-8")) == {
        "switch_closed": True,
        "battery_low": True,
        "compressor_fault": "no_stop",
    }
    assert main([*base, "battery", "ok"]) == 0
    assert main([*base, "power", "failed"]) == 0
    assert main([*base, "humidifier", "broken"]) == 0
    state = read_control(control)
    assert (state.battery_low, state.power_failed, state.humidifier_broken) == (False, True, True)

    assert main([*base, "reset"]) == 0
    assert "Strom:      da" in capsys.readouterr().out
    assert not control.exists()


def test_simulate_explains_problems(
    tmp_path: Path,
    config: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = ["--config", str(config), "simulate"]
    (tmp_path / CONTROL_FILENAME).write_text('{"tür": true}', encoding="utf-8")
    assert main(base) == EXIT_FAILURE
    assert "unbekannte Schlüssel tür" in capsys.readouterr().err
    (tmp_path / CONTROL_FILENAME).unlink()

    def denied(path: Path, control: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(iotest, "write_control", denied)
    assert main([*base, "switch", "closed"]) == EXIT_FAILURE
    assert "sudo -u reifeos reifeos simulate" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main([*base, "switch", "zu"])
    capsys.readouterr()


def test_simulate_with_real_hardware_says_it_has_no_effect(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "reifeos.toml"
    config.write_text(
        f'data_dir = "{tmp_path}"\n[hardware]\nbackend = "raspberry_pi"\n', encoding="utf-8"
    )
    assert main(["--config", str(config), "simulate", "power", "failed"]) == 0
    assert "das gilt erst im Simulator" in capsys.readouterr().out


# --- reifeos inputs ------------------------------------------------------------------------


@dataclass
class FakeInputLines:
    levels: dict[int, bool] = field(default_factory=lambda: dict.fromkeys(INPUT_PINS, True))
    released: bool = False
    changes: list[dict[int, bool]] = field(default_factory=list)

    def get_values(self, pins: Sequence[int]) -> list[bool]:
        if self.changes:
            self.levels.update(self.changes.pop(0))
        return [self.levels[pin] for pin in pins]

    def release(self) -> None:
        self.released = True


@pytest.fixture
def input_lines(monkeypatch: pytest.MonkeyPatch) -> FakeInputLines:
    fake = FakeInputLines()
    monkeypatch.setattr(gpio, "open_gpio_inputs", lambda chip=None: GpioInputs(fake))
    return fake


def test_inputs_are_read_once(
    config: Path, input_lines: FakeInputLines, capsys: pytest.CaptureFixture[str]
) -> None:
    input_lines.levels[SWITCH_PIN] = False
    assert main(["--config", str(config), "inputs"]) == 0
    assert capsys.readouterr().out == (
        "Schalter (GPIO 22): geschlossen, USV-Akku (GPIO 11): in Ordnung, Strom (GPIO 26): da\n"
    )
    assert input_lines.released


def test_watching_the_inputs_shows_only_changes(input_lines: FakeInputLines) -> None:
    input_lines.changes = [{}, {}, {SWITCH_PIN: False}, {}, {gpio.POWER_MONITOR_PIN: False}]
    out = io.StringIO()
    pauses: list[float] = []
    iotest.watch_inputs(interval=0.2, out=out, sleep=pauses.append, rounds=5)
    lines = out.getvalue().splitlines()
    assert lines[0] == "Lese alle 0,2 s, zeige jede Änderung, Ende mit Ctrl+C."
    assert len(lines) == 4 and pauses == [0.2] * 5
    assert lines[1].endswith(
        "Schalter (GPIO 22): offen, USV-Akku (GPIO 11): in Ordnung, Strom (GPIO 26): da"
    )
    assert "Schalter (GPIO 22): geschlossen" in lines[2] and "Strom (GPIO 26): da" in lines[2]
    assert "Strom (GPIO 26): ausgefallen" in lines[3]
    assert input_lines.released


def test_watching_the_inputs_ends_with_ctrl_c(input_lines: FakeInputLines) -> None:
    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    out = io.StringIO()
    iotest.watch_inputs(interval=0.5, out=out, sleep=interrupt)
    assert len(out.getvalue().splitlines()) == 2 and input_lines.released


def test_unavailable_inputs_are_reported(
    config: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def busy(chip: str | None = None) -> GpioInputs:
        raise HardwareUnavailableError("Die GPIOs für die Eingänge auf /dev/gpiochip0 sind belegt")

    monkeypatch.setattr(gpio, "open_gpio_inputs", busy)
    assert main(["--config", str(config), "inputs", "--watch"]) == EXIT_FAILURE
    assert "sind belegt" in capsys.readouterr().err


# --- reifeos buzzer ------------------------------------------------------------------------


@dataclass
class FakeBuzzerLines:
    writes: list[bool] = field(default_factory=list)
    released: bool = False

    def set_values(self, values: Mapping[int, bool]) -> None:
        self.writes.append(values[BUZZER_PIN])

    def release(self) -> None:
        self.released = True


@pytest.fixture
def buzzer_lines(monkeypatch: pytest.MonkeyPatch) -> FakeBuzzerLines:
    fake = FakeBuzzerLines()
    monkeypatch.setattr(gpio, "open_gpio_buzzer", lambda chip=None: GpioBuzzer(fake))
    return fake


def test_buzzer_plays_a_stored_sequence(
    tmp_path: Path,
    config: Path,
    buzzer_lines: FakeBuzzerLines,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tick = BeepPatternSettings(repeat=2, on_s=0.05, off_s=0.0, pause_s=0.05)

    async def store() -> None:
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            buzzer = BuzzerSettings(patterns={"tick": tick})
            await db.write(lambda c: control_settings.save_model(c, "buzzer", buzzer))

    base = ["--config", str(config), "buzzer"]
    assert main([*base, "tick"]) == EXIT_FAILURE  # no database: only the default sequences
    captured = capsys.readouterr()
    assert "es gelten die Standard-Tonfolgen" in captured.out
    assert "Keine Tonfolge 'tick', vorhanden: long, short" in captured.err

    asyncio.run(store())
    assert main([*base, "tick"]) == 0
    assert capsys.readouterr().out == (
        "Summer an GPIO 13 (Pin 33): 2-mal 0,05 s an, dann 0,05 s Pause\n"
    )
    assert buzzer_lines.writes == [True, False, True, False, False]  # silent at the end
    assert buzzer_lines.released
    assert main([*base, "short"]) == EXIT_FAILURE  # own sequences replace the defaults
    assert "vorhanden: tick" in capsys.readouterr().err


def test_ctrl_c_stops_the_buzzer(buzzer_lines: FakeBuzzerLines) -> None:
    pattern = BeepPattern(repeat=1, on_s=30.0, off_s=0.0, pause_s=0.0)
    threading.Timer(0.1, signal.raise_signal, (signal.SIGINT,)).start()
    iotest.play(pattern, io.StringIO())  # returns at Ctrl+C, long before 30 s
    assert buzzer_lines.writes[0] is True and buzzer_lines.writes[-1] is False
    assert buzzer_lines.released


def test_unavailable_buzzer_is_reported(
    config: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def busy(chip: str | None = None) -> GpioBuzzer:
        raise HardwareUnavailableError("Die GPIOs für den Summer auf /dev/gpiochip0 sind belegt")

    monkeypatch.setattr(gpio, "open_gpio_buzzer", busy)
    assert main(["--config", str(config), "buzzer"]) == EXIT_FAILURE
    assert "Summer auf /dev/gpiochip0 sind belegt" in capsys.readouterr().err


# --- shutdown request ----------------------------------------------------------------------


def test_the_shutdown_is_requested_with_a_file(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="reifeos")
    request = tmp_path / "poweroff"
    systemd.request_poweroff(request)
    assert request.read_text(encoding="utf-8") == "ReifeOS: USV-Akku schwach\n"
    assert "Shutdown requested" in caplog.text
    systemd.request_poweroff(tmp_path / "missing" / "poweroff")  # logged, not raised
    assert "Could not request the shutdown" in caplog.text
