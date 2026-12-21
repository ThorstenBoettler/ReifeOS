# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/pi_ager_gpio_config.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""Relays, inputs and buzzer on the GPIO header of the Raspberry Pi.

The pin assignment is Pi-Ager's (``pi_ager_gpio_config.py``), so ReifeOS runs on an
existing cabinet without rewiring. Pi-Ager drives the lines with RPi.GPIO; ReifeOS uses
libgpiod (package ``gpiod``) on the kernel's GPIO character device instead. It works
on the Zero 2 W, the Pi 4 and the Pi 5 and needs no root rights, only the group ``gpio``.

As in Pi-Ager the usual relay modules switch on at 0 V ("negative Logik"). libgpiod
handles that with ``active_low``, so everywhere else ``True`` simply means "on".
Requesting the lines sets all of them to off in the same call: there is no moment in
which a relay is undefined after ReifeOS has started.

Before that, from power-on, the line ``gpio=3,4,7,8,18,23,24,25=op,dh`` in
``config.txt`` keeps the relays off (see ``docs/test-am-pi.md``). After ReifeOS gives
the lines back, the Raspberry Pi kernel keeps driving them with the last value
(``pinctrl_bcm2835.persist_gpio_outputs``, on by default), i.e. off.

The inputs of switch, UPS and power monitor (step 2.7) are active low as in Pi-Ager:
the switch closes to ground, UPS and power monitor pull their line to ground when the
battery is low or the power fails. Pi-Ager does not set a pull resistor; ReifeOS turns
on the internal pull-up, so an input with nothing connected reads "open" and "ok"
instead of floating (the Raspberry Pi pulls GPIO 11, 22 and 26 down after power-on).
The buzzer is active high and starts off.

The two scales (step 2.9) each have an HX711 on a clock and a data line
(:data:`SCALE_PINS`); :mod:`reifeos.hardware.hx711` clocks the bits through
:func:`open_scale_lines`.
"""

import errno
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Protocol

from reifeos.hardware.interfaces import HardwareUnavailableError, InputReading, Relay

if TYPE_CHECKING:
    import gpiod

CONSUMER: Final = "reifeos"
"""Shown as the owner of the lines, e.g. in ``gpioinfo``."""

RELAY_PINS: Final[Mapping[Relay, int]] = MappingProxyType(
    {
        Relay.HEATING: 3,  # gpio_heater
        Relay.COOLING: 4,  # gpio_cooling_compressor
        Relay.HUMIDIFIER: 18,  # gpio_humidifier
        Relay.EXHAUST_FAN: 23,  # gpio_exhausting_air
        Relay.CIRCULATION_FAN: 24,  # gpio_circulating_air
        Relay.UV: 25,  # gpio_uv
        Relay.LIGHT: 8,  # gpio_light
        Relay.DEHUMIDIFIER: 7,  # gpio_dehumidifier
    }
)
"""BCM GPIO number per relay, as in Pi-Ager."""

SWITCH_PIN: Final = 22  # gpio_switch
UPS_BATTERY_PIN: Final = 11  # gpio_ups_bat_low
POWER_MONITOR_PIN: Final = 26  # gpio_power_monitor
INPUT_PINS: Final = (SWITCH_PIN, UPS_BATTERY_PIN, POWER_MONITOR_PIN)
BUZZER_PIN: Final = 13  # gpio_alarm
SCALE_PINS: Final[Mapping[int, tuple[int, int]]] = MappingProxyType(
    {1: (5, 6), 2: (10, 9)}  # gpio_scale1_data/_sync, gpio_scale2_data/_sync
)
"""(data, clock) of the HX711 per scale."""

HEADER_PINS: Final[Mapping[int, int]] = MappingProxyType(
    {3: 5, 4: 7, 18: 12, 23: 16, 24: 18, 25: 22, 8: 24, 7: 26, 22: 15, 11: 23, 26: 37, 13: 33}
    | {5: 29, 6: 31, 10: 19, 9: 21}
)
"""Physical pin on the 40-pin header for each GPIO ReifeOS uses here, for wiring."""

PINCTRL_LABELS: Final = ("pinctrl-bcm2835", "pinctrl-bcm2711", "pinctrl-rp1")
"""GPIO controllers of the Zero 2 W and Pi 3, the Pi 4 and the Pi 5."""


class OutputLines(Protocol):
    """Requested output lines; ``True`` = active = relay on."""

    def set_values(self, values: Mapping[int, bool]) -> None: ...

    def release(self) -> None: ...


class GpioRelayBoard:
    """The relays of the cabinet on GPIO lines (implements ``RelayBoard``)."""

    def __init__(self, lines: OutputLines, pins: Mapping[Relay, int] = RELAY_PINS) -> None:
        self._lines = lines
        self._pins = dict(pins)
        # the lines were requested with every relay off
        self._states = dict.fromkeys(self._pins, False)

    @property
    def pins(self) -> Mapping[Relay, int]:
        return MappingProxyType(self._pins)

    async def set(self, relay: Relay, on: bool) -> None:
        self._lines.set_values({self._pins[relay]: on})
        self._states[relay] = on

    def states(self) -> Mapping[Relay, bool]:
        return MappingProxyType(dict(self._states))

    async def all_off(self) -> None:
        self._lines.set_values(dict.fromkeys(self._pins.values(), False))
        self._states = dict.fromkeys(self._pins, False)

    def close(self) -> None:
        """Switch everything off and give the lines back to the kernel."""
        try:
            self._lines.set_values(dict.fromkeys(self._pins.values(), False))
        finally:
            self._lines.release()


class InputLines(Protocol):
    """Requested input lines; ``True`` = high."""

    def get_values(self, pins: Sequence[int]) -> list[bool]: ...

    def release(self) -> None: ...


class GpioInputs:
    """Switch, UPS and power monitor on their GPIO lines (implements ``Inputs``)."""

    def __init__(self, lines: InputLines) -> None:
        self._lines = lines

    async def read(self) -> InputReading:
        switch, battery, power = self._lines.get_values(INPUT_PINS)
        # every input is active low: a low line means closed, battery low, power failed
        return InputReading(
            switch_closed=not switch, battery_low=not battery, power_failed=not power
        )

    def close(self) -> None:
        self._lines.release()


class GpioBuzzer:
    """The buzzer on its GPIO line (implements ``Buzzer``)."""

    def __init__(self, lines: OutputLines) -> None:
        self._lines = lines

    async def set(self, on: bool) -> None:
        self._lines.set_values({BUZZER_PIN: on})

    def close(self) -> None:
        """Silence the buzzer and give the line back to the kernel."""
        try:
            self._lines.set_values({BUZZER_PIN: False})
        finally:
            self._lines.release()


@dataclass(slots=True)
class _GpiodLines:
    request: "gpiod.LineRequest"

    def set_values(self, values: Mapping[int, bool]) -> None:
        from gpiod.line import Value

        self.request.set_values(
            {pin: Value.ACTIVE if on else Value.INACTIVE for pin, on in values.items()}
        )

    def get_values(self, pins: Sequence[int]) -> list[bool]:
        from gpiod.line import Value

        return [value == Value.ACTIVE for value in self.request.get_values(list(pins))]

    def release(self) -> None:
        self.request.release()


class _GpiodScaleLines:
    """Clock and data of one HX711, as fast as libgpiod allows (bit by bit)."""

    def __init__(self, request: "gpiod.LineRequest", data_pin: int, clock_pin: int) -> None:
        from gpiod.line import Value

        self._request = request
        self._set_value = request.set_value
        self._get_value = request.get_value
        self._data, self._clock = data_pin, clock_pin
        self._high, self._low = Value.ACTIVE, Value.INACTIVE

    def set_clock(self, high: bool) -> None:
        self._set_value(self._clock, self._high if high else self._low)

    def data(self) -> bool:
        return self._get_value(self._data) == self._high

    def release(self) -> None:
        self._request.release()


def _import_gpiod() -> None:
    try:
        import gpiod  # noqa: F401
    except ImportError as exc:
        raise HardwareUnavailableError(
            "GPIO gibt es nur auf dem Raspberry Pi unter Linux (Python-Paket gpiod fehlt)."
        ) from exc


def find_gpio_chip(candidates: Iterable[Path] | None = None) -> str:
    """Path of the GPIO controller that carries the header pins (``/dev/gpiochipN``)."""
    _import_gpiod()
    import gpiod

    paths = sorted(Path("/dev").glob("gpiochip*")) if candidates is None else list(candidates)
    found: list[str] = []
    for path in paths:
        if not gpiod.is_gpiochip_device(str(path)):
            continue
        try:
            with gpiod.Chip(str(path)) as chip:
                label = str(chip.get_info().label)
        except OSError as exc:
            found.append(f"{path} ({exc.strerror})")
            continue
        if label in PINCTRL_LABELS:
            return str(path)
        found.append(f"{path} ({label})")
    detail = ", ".join(found) if found else "keiner"
    raise HardwareUnavailableError(
        f"Kein GPIO-Controller eines Raspberry Pi gefunden. Vorhanden: {detail}."
    )


type _LineConfig = "dict[Iterable[int | str] | int | str, gpiod.LineSettings | None]"


def _request(path: str, pins: Sequence[int], settings: "gpiod.LineSettings", what: str) -> Any:
    return _request_config(path, {tuple(pins): settings}, what)


def _request_config(path: str, config: _LineConfig, what: str) -> Any:
    import gpiod

    try:
        return gpiod.request_lines(path, consumer=CONSUMER, config=config)
    except OSError as exc:
        if exc.errno == errno.EBUSY:
            raise HardwareUnavailableError(
                f"Die GPIOs für {what} auf {path} sind belegt. Läuft der ReifeOS-Dienst mit "
                "echter Hardware (sudo systemctl stop reifeos) oder sind I2C-Bus 1 bzw. "
                "SPI0 eingeschaltet (dtparam=i2c_arm bzw. dtparam=spi in config.txt)?"
            ) from exc
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise HardwareUnavailableError(
                f"Kein Zugriff auf {path}. Der Benutzer muss in der Gruppe gpio sein."
            ) from exc
        raise HardwareUnavailableError(f"GPIO {path}: {exc.strerror or exc}") from exc


def open_gpio_relays(*, active_low: bool = True, chip: str | None = None) -> GpioRelayBoard:
    """Request the relay lines, all switched off, and return the board."""
    _import_gpiod()
    import gpiod
    from gpiod.line import Direction, Value

    path = chip or find_gpio_chip()
    settings = gpiod.LineSettings(
        direction=Direction.OUTPUT, output_value=Value.INACTIVE, active_low=active_low
    )
    return GpioRelayBoard(
        _GpiodLines(_request(path, list(RELAY_PINS.values()), settings, "die Relais"))
    )


def open_gpio_inputs(*, chip: str | None = None) -> GpioInputs:
    """Request the lines of switch, UPS and power monitor, with the internal pull-up."""
    _import_gpiod()
    import gpiod
    from gpiod.line import Bias, Direction

    path = chip or find_gpio_chip()
    settings = gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP)
    return GpioInputs(_GpiodLines(_request(path, INPUT_PINS, settings, "die Eingänge")))


def open_gpio_buzzer(*, chip: str | None = None) -> GpioBuzzer:
    """Request the buzzer line, silent."""
    _import_gpiod()
    import gpiod
    from gpiod.line import Direction, Value

    path = chip or find_gpio_chip()
    settings = gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)
    return GpioBuzzer(_GpiodLines(_request(path, (BUZZER_PIN,), settings, "den Summer")))


def open_scale_lines(scale: int, *, chip: str | None = None) -> _GpiodScaleLines:
    """Request clock and data of scale 1 or 2 (:data:`SCALE_PINS`).

    The clock starts high, which keeps the HX711 powered down until the first reading,
    as Pi-Ager leaves it. The data line gets the internal pull-up, so a missing HX711
    reads "not ready" instead of floating.
    """
    _import_gpiod()
    import gpiod
    from gpiod.line import Bias, Direction, Value

    data_pin, clock_pin = SCALE_PINS[scale]
    path = chip or find_gpio_chip()
    config: _LineConfig = {
        (clock_pin,): gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.ACTIVE),
        (data_pin,): gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP),
    }
    request = _request_config(path, config, f"Waage {scale}")
    return _GpiodScaleLines(request, data_pin, clock_pin)
