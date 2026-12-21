# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/pi_ager_gpio_config.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""Relays on the GPIO header of the Raspberry Pi.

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
"""

import errno
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Protocol

from reifeos.hardware.interfaces import HardwareUnavailableError, Relay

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

HEADER_PINS: Final[Mapping[int, int]] = MappingProxyType(
    {3: 5, 4: 7, 18: 12, 23: 16, 24: 18, 25: 22, 8: 24, 7: 26}
)
"""Physical pin on the 40-pin header for each relay GPIO, for wiring."""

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


@dataclass(slots=True)
class _GpiodLines:
    request: "gpiod.LineRequest"

    def set_values(self, values: Mapping[int, bool]) -> None:
        from gpiod.line import Value

        self.request.set_values(
            {pin: Value.ACTIVE if on else Value.INACTIVE for pin, on in values.items()}
        )

    def release(self) -> None:
        self.request.release()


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


def open_gpio_relays(*, active_low: bool = True, chip: str | None = None) -> GpioRelayBoard:
    """Request the relay lines, all switched off, and return the board."""
    _import_gpiod()
    import gpiod
    from gpiod.line import Direction, Value

    path = chip or find_gpio_chip()
    settings = gpiod.LineSettings(
        direction=Direction.OUTPUT, output_value=Value.INACTIVE, active_low=active_low
    )
    try:
        request = gpiod.request_lines(
            path, consumer=CONSUMER, config={tuple(RELAY_PINS.values()): settings}
        )
    except OSError as exc:
        if exc.errno == errno.EBUSY:
            raise HardwareUnavailableError(
                f"Die Relais-GPIOs auf {path} sind belegt. Läuft der ReifeOS-Dienst mit "
                "echter Hardware (sudo systemctl stop reifeos) oder sind I2C-Bus 1 bzw. "
                "SPI0 eingeschaltet (dtparam=i2c_arm bzw. dtparam=spi in config.txt)?"
            ) from exc
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise HardwareUnavailableError(
                f"Kein Zugriff auf {path}. Der Benutzer muss in der Gruppe gpio sein."
            ) from exc
        raise HardwareUnavailableError(f"GPIO {path}: {exc.strerror or exc}") from exc
    return GpioRelayBoard(_GpiodLines(request))
