# SPDX-License-Identifier: GPL-3.0-only
import errno
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, ClassVar

import pytest

from reifeos.hardware import HardwareUnavailableError, Relay
from reifeos.hardware.gpio import (
    BUZZER_PIN,
    HEADER_PINS,
    INPUT_PINS,
    POWER_MONITOR_PIN,
    RELAY_PINS,
    SCALE_PINS,
    SWITCH_PIN,
    UPS_BATTERY_PIN,
    GpioBuzzer,
    GpioInputs,
    GpioRelayBoard,
    find_gpio_chip,
    open_gpio_buzzer,
    open_gpio_inputs,
    open_gpio_relays,
    open_scale_lines,
)
from reifeos.hardware.interfaces import InputReading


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
    # gpio_switch, gpio_ups_bat_low, gpio_power_monitor, gpio_alarm
    assert (SWITCH_PIN, UPS_BATTERY_PIN, POWER_MONITOR_PIN, BUZZER_PIN) == (22, 11, 26, 13)
    # gpio_scale1_data/_sync and gpio_scale2_data/_sync
    assert dict(SCALE_PINS) == {1: (5, 6), 2: (10, 9)}
    scale_pins = {pin for pins in SCALE_PINS.values() for pin in pins}
    assert set(HEADER_PINS) == {*RELAY_PINS.values(), *INPUT_PINS, BUZZER_PIN, *scale_pins}
    # physical pins of the 40-pin header
    assert [HEADER_PINS[pin] for pin in (22, 11, 26, 13)] == [15, 23, 37, 33]
    assert [HEADER_PINS[pin] for pin in (5, 6, 10, 9)] == [29, 31, 19, 21]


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


@dataclass
class FakeInputLines:
    levels: dict[int, bool] = field(default_factory=lambda: dict.fromkeys(INPUT_PINS, True))
    released: bool = False

    def get_values(self, pins: Sequence[int]) -> list[bool]:
        return [self.levels[pin] for pin in pins]

    def release(self) -> None:
        self.released = True


async def test_inputs_are_active_low() -> None:
    lines = FakeInputLines()
    inputs = GpioInputs(lines)
    assert await inputs.read() == InputReading()  # all high: open, battery ok, power ok
    lines.levels[SWITCH_PIN] = False
    assert await inputs.read() == InputReading(switch_closed=True)
    lines.levels = dict.fromkeys(INPUT_PINS, False)
    assert await inputs.read() == InputReading(True, True, True)
    inputs.close()
    assert lines.released


async def test_the_buzzer_is_silent_when_closed() -> None:
    lines = FakeLines()
    buzzer = GpioBuzzer(lines)
    await buzzer.set(True)
    buzzer.close()
    assert lines.writes == [{13: True}, {13: False}] and lines.released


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


async def test_inputs_get_the_pull_up_and_the_buzzer_starts_silent(
    gpiod: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from gpiod.line import Bias, Direction, Value

    requests: list[FakeRequest] = []

    def request_lines(path: str, config: dict[Any, Any], consumer: str | None = None) -> Any:
        requests.append(FakeRequest(path, consumer, config))
        return requests[-1]

    monkeypatch.setattr(gpiod, "request_lines", request_lines)
    inputs = open_gpio_inputs(chip="/dev/gpiochip0")
    open_gpio_buzzer(chip="/dev/gpiochip0")
    first, second = requests
    ((offsets, settings),) = first.config.items()
    assert offsets == (22, 11, 26)
    assert (settings.direction, settings.bias) == (Direction.INPUT, Bias.PULL_UP)
    ((offsets, settings),) = second.config.items()
    assert offsets == (13,)
    assert (settings.direction, settings.output_value) == (Direction.OUTPUT, Value.INACTIVE)
    assert not settings.active_low

    levels = {22: Value.INACTIVE, 11: Value.ACTIVE, 26: Value.ACTIVE}
    monkeypatch.setattr(
        first, "get_values", lambda pins: [levels[pin] for pin in pins], raising=False
    )
    assert await inputs.read() == InputReading(switch_closed=True)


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
    with pytest.raises(HardwareUnavailableError, match=message) as error:
        open_gpio_inputs(chip="/dev/gpiochip0")
    assert code != errno.EBUSY or "die Eingänge" in str(error.value)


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


@dataclass
class FakeScaleRequest(FakeRequest):
    written: list[tuple[int, Any]] = field(default_factory=list)
    level: Any = None

    def set_value(self, pin: int, value: Any) -> None:
        self.written.append((pin, value))

    def get_value(self, pin: int) -> Any:
        return self.level


def test_scale_lines_start_powered_down_with_a_pull_up_on_data(
    gpiod: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from gpiod.line import Bias, Direction, Value

    requests: list[FakeScaleRequest] = []

    def request_lines(path: str, config: dict[Any, Any], consumer: str | None = None) -> Any:
        requests.append(FakeScaleRequest(path, consumer, config, level=Value.ACTIVE))
        return requests[-1]

    monkeypatch.setattr(gpiod, "request_lines", request_lines)
    lines = open_scale_lines(2, chip="/dev/gpiochip0")
    (request,) = requests
    clock, data = request.config.items()
    assert clock[0] == (9,) and data[0] == (10,)
    assert (clock[1].direction, clock[1].output_value) == (Direction.OUTPUT, Value.ACTIVE)
    assert (data[1].direction, data[1].bias) == (Direction.INPUT, Bias.PULL_UP)

    lines.set_clock(False)
    lines.set_clock(True)
    assert request.written == [(9, Value.INACTIVE), (9, Value.ACTIVE)]
    assert lines.data()
    request.level = Value.INACTIVE
    assert not lines.data()
    lines.release()
    assert request.released


def test_scale_lines_explain_a_busy_line(gpiod: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def request_lines(path: str, config: dict[Any, Any], consumer: str | None = None) -> Any:
        raise OSError(errno.EBUSY, "busy")

    monkeypatch.setattr(gpiod, "request_lines", request_lines)
    with pytest.raises(HardwareUnavailableError, match="Waage 1 auf /dev/gpiochip0 sind belegt"):
        open_scale_lines(1, chip="/dev/gpiochip0")
