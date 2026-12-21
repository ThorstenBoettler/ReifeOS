# SPDX-License-Identifier: GPL-3.0-only
import os
import signal
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from reifeos.cli import EXIT_FAILURE, main
from reifeos.hardware import HardwareUnavailableError, Relay, gpio
from reifeos.hardware.gpio import RELAY_PINS, GpioRelayBoard

ALL_OFF = dict.fromkeys(RELAY_PINS.values(), False)


@dataclass
class FakeLines:
    writes: list[dict[int, bool]] = field(default_factory=list)
    released: bool = False
    signal_on_first_on: int | None = None
    active_low: bool | None = None

    def set_values(self, values: Mapping[int, bool]) -> None:
        self.writes.append(dict(values))
        if self.signal_on_first_on is not None and any(values.values()):
            sig, self.signal_on_first_on = self.signal_on_first_on, None
            threading.Timer(0.05, os.kill, (os.getpid(), sig)).start()

    def release(self) -> None:
        self.released = True


@pytest.fixture
def lines(monkeypatch: pytest.MonkeyPatch) -> FakeLines:
    fake = FakeLines()

    def open_gpio_relays(*, active_low: bool = True, chip: str | None = None) -> GpioRelayBoard:
        fake.active_low = active_low
        return GpioRelayBoard(fake)

    monkeypatch.setattr(gpio, "open_gpio_relays", open_gpio_relays)
    return fake


def test_list_shows_gpio_and_header_pin(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["relay", "list"]) == 0
    out = capsys.readouterr().out
    assert "Kühlung      cooling             4    7" in out
    assert "Entfeuchter  dehumidifier        7   26" in out
    assert "bei 0 V" in out


def test_on_for_some_seconds_then_all_off(
    lines: FakeLines, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["relay", "on", "cooling", "light", "cooling", "--for", "0,05"]) == 0
    assert lines.writes == [{4: True}, {8: True}, ALL_OFF]
    assert lines.released
    out = capsys.readouterr().out
    assert "Kühlung (cooling, GPIO 4, Pin 7): an" in out
    assert out.rstrip().endswith("Alle Relais aus.")


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_on_until_interrupted(
    lines: FakeLines, capsys: pytest.CaptureFixture[str], sig: int
) -> None:
    lines.signal_on_first_on = sig
    assert main(["relay", "on", "heating"]) == 0
    assert lines.writes == [{3: True}, ALL_OFF]
    out = capsys.readouterr().out
    assert "Ende mit Ctrl+C" in out
    assert "Alle Relais aus." in out


def test_test_switches_every_relay_once(
    lines: FakeLines, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["relay", "test", "--for", "0.01"]) == 0
    expected: list[dict[int, bool]] = []
    for relay in Relay:
        expected += [{RELAY_PINS[relay]: True}, {RELAY_PINS[relay]: False}]
    assert lines.writes == [*expected, ALL_OFF]
    assert capsys.readouterr().out.count(": aus") == len(Relay)


def test_test_stops_early_on_ctrl_c(lines: FakeLines) -> None:
    lines.signal_on_first_on = signal.SIGINT
    assert main(["relay", "test", "--for", "5"]) == 0
    assert lines.writes == [{4: True}, {4: False}, ALL_OFF]


def test_polarity_comes_from_the_config(lines: FakeLines, tmp_path: Path) -> None:
    config = tmp_path / "reifeos.toml"
    config.write_text("[hardware]\nrelays_active_low = false\n", encoding="utf-8")
    assert main(["-c", str(config), "relay", "on", "uv", "--for", "0.01"]) == 0
    assert lines.active_low is False


def test_unknown_relay_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["relay", "on", "kaffeemaschine"])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize("seconds", ["0", "-1", "lang", "4000"])
def test_bad_durations_are_rejected(seconds: str) -> None:
    with pytest.raises(SystemExit):
        main(["relay", "test", "--for", seconds])


def test_unavailable_gpio_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unavailable(*, active_low: bool = True, chip: str | None = None) -> GpioRelayBoard:
        raise HardwareUnavailableError("GPIO ist belegt")

    monkeypatch.setattr(gpio, "open_gpio_relays", unavailable)
    assert main(["relay", "test"]) == EXIT_FAILURE
    assert "reifeos: GPIO ist belegt" in capsys.readouterr().err
