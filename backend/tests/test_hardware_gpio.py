# SPDX-License-Identifier: GPL-3.0-only
import errno
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, ClassVar

import pytest

from reifeos.hardware import HardwareUnavailableError, Relay
from reifeos.hardware.gpio import (
    HEADER_PINS,
    RELAY_PINS,
    GpioRelayBoard,
    find_gpio_chip,
    open_gpio_relays,
)


@dataclass
class FakeLines:
    """Records what the board writes to the GPIO lines."""

    writes: list[dict[int, bool]] = field(default_factory=list)
    released: bool = False
    fail: bool = False

    def set_values(self, values: Mapping[int, bool]) -> None:
        if self.fail:
            raise OSError(errno.EIO, "I/O error")
        self.writes.append(dict(values))

    def release(self) -> None:
        self.released = True


ALL_OFF = dict.fromkeys(RELAY_PINS.values(), False)


def test_pins_are_pi_agers() -> None:
    # opt/pi-ager/pi_ager_gpio_config.py at 9caf293
    assert dict(RELAY_PINS) == {
        Relay.HEATING: 3,
        Relay.COOLING: 4,
        Relay.HUMIDIFIER: 18,
        Relay.EXHAUST_FAN: 23,
        Relay.CIRCULATION_FAN: 24,
        Relay.UV: 25,
        Relay.LIGHT: 8,
        Relay.DEHUMIDIFIER: 7,
    }
    assert set(RELAY_PINS) == set(Relay)
    assert set(HEADER_PINS) == set(RELAY_PINS.values())


def test_no_relay_on_a_bus_or_input_pin() -> None:
    i2c_bus_3, uart, spi1 = {17, 27}, {14, 15}, {16, 19, 20, 21}
    scales, inputs, buzzer = {5, 6, 9, 10}, {11, 22, 26}, {13}
    taken = i2c_bus_3 | uart | spi1 | scales | inputs | buzzer
    assert taken.isdisjoint(RELAY_PINS.values())


async def test_board_starts_off_and_switches_single_relays() -> None:
    lines = FakeLines()
    board = GpioRelayBoard(lines)
    assert not any(board.states().values())

    await board.set(Relay.COOLING, True)
    await board.set(Relay.LIGHT, True)
    await board.set(Relay.COOLING, False)
    assert lines.writes == [{4: True}, {8: True}, {4: False}]
    assert {r for r, on in board.states().items() if on} == {Relay.LIGHT}


async def test_all_off_and_close_switch_every_line_off() -> None:
    lines = FakeLines()
    board = GpioRelayBoard(lines)
    await board.set(Relay.HUMIDIFIER, True)
    await board.all_off()
    assert lines.writes[-1] == ALL_OFF
    assert not any(board.states().values())

    board.close()
    assert lines.writes[-1] == ALL_OFF
    assert lines.released


def test_close_releases_the_lines_even_if_switching_off_fails() -> None:
    lines = FakeLines(fail=True)
    with pytest.raises(OSError):
        GpioRelayBoard(lines).close()
    assert lines.released


def test_without_gpiod_there_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "gpiod", None)
    with pytest.raises(HardwareUnavailableError, match="nur auf dem Raspberry Pi"):
        open_gpio_relays()


# --- with the real gpiod package (Linux only), its kernel calls replaced --------------


@pytest.fixture
def gpiod() -> Any:
    return pytest.importorskip("gpiod")


@dataclass
class FakeRequest:
    path: str
    consumer: str | None
    config: dict[Any, Any]
    values: list[dict[int, Any]] = field(default_factory=list)
    released: bool = False

    def set_values(self, values: dict[int, Any]) -> None:
        self.values.append(values)

    def release(self) -> None:
        self.released = True


@pytest.mark.parametrize("active_low", [True, False])
async def test_lines_are_requested_as_outputs_that_start_off(
    gpiod: Any, monkeypatch: pytest.MonkeyPatch, active_low: bool
) -> None:
    from gpiod.line import Direction, Value

    requests: list[FakeRequest] = []

    def request_lines(path: str, config: dict[Any, Any], consumer: str | None = None) -> Any:
        requests.append(FakeRequest(path, consumer, config))
        return requests[-1]

    monkeypatch.setattr(gpiod, "request_lines", request_lines)
    board = open_gpio_relays(active_low=active_low, chip="/dev/gpiochip0")

    (request,) = requests
    assert (request.path, request.consumer) == ("/dev/gpiochip0", "reifeos")
    ((offsets, settings),) = request.config.items()
    assert sorted(offsets) == sorted(RELAY_PINS.values())
    assert settings.direction == Direction.OUTPUT
    assert settings.output_value == Value.INACTIVE  # every relay off from the first moment
    assert settings.active_low is active_low

    await board.set(Relay.UV, True)
    board.close()
    assert request.values[0] == {25: Value.ACTIVE}
    assert request.values[-1] == dict.fromkeys(RELAY_PINS.values(), Value.INACTIVE)
    assert request.released


@pytest.mark.parametrize(
    ("code", "message"),
    [(errno.EBUSY, "belegt"), (errno.EACCES, "Gruppe gpio"), (errno.ENOENT, "gpiochip0")],
)
def test_request_errors_are_explained(
    gpiod: Any, monkeypatch: pytest.MonkeyPatch, code: int, message: str
) -> None:
    def request_lines(path: str, config: dict[Any, Any], consumer: str | None = None) -> Any:
        raise OSError(code, "kernel says no")

    monkeypatch.setattr(gpiod, "request_lines", request_lines)
    with pytest.raises(HardwareUnavailableError, match=message):
        open_gpio_relays(chip="/dev/gpiochip0")


class FakeChip:
    labels: ClassVar[dict[str, str]] = {}

    def __init__(self, path: str) -> None:
        self.path = path

    def __enter__(self) -> "FakeChip":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass

    def get_info(self) -> Any:
        @dataclass
        class Info:
            label: str

        return Info(self.labels[self.path])


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        # Pi 4: the header pins sit on the SoC's controller, not on the firmware expander
        ({"/dev/gpiochip0": "pinctrl-bcm2711", "/dev/gpiochip1": "raspberrypi-exp-gpio"}, 0),
        ({"/dev/gpiochip0": "raspberrypi-exp-gpio", "/dev/gpiochip1": "pinctrl-bcm2835"}, 1),
    ],
)
def test_finds_the_header_controller(
    gpiod: Any, monkeypatch: pytest.MonkeyPatch, labels: dict[str, str], expected: int
) -> None:
    monkeypatch.setattr(gpiod, "is_gpiochip_device", lambda path: True)
    monkeypatch.setattr(gpiod, "Chip", FakeChip)
    monkeypatch.setattr(FakeChip, "labels", labels)
    assert find_gpio_chip([Path(p) for p in labels]) == f"/dev/gpiochip{expected}"


def test_no_header_controller_is_an_error(gpiod: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gpiod, "is_gpiochip_device", lambda path: True)
    monkeypatch.setattr(gpiod, "Chip", FakeChip)
    monkeypatch.setattr(FakeChip, "labels", {"/dev/gpiochip0": "gpio-mockup"})
    with pytest.raises(HardwareUnavailableError, match="gpio-mockup"):
        find_gpio_chip([Path("/dev/gpiochip0")])
    with pytest.raises(HardwareUnavailableError, match="keiner"):
        find_gpio_chip([])
