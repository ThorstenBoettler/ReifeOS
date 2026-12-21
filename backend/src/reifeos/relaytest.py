# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos relay``: switch single relays on the Pi by hand, for wiring and testing.

Every command starts with all relays off and ends with all relays off, also on Ctrl+C
or SIGTERM. The lines are held only while the command runs; the service with real
hardware cannot run at the same time (the kernel refuses the second request).
"""

import asyncio
import contextlib
import signal
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from types import MappingProxyType
from typing import Final, TextIO

from reifeos.hardware import gpio
from reifeos.hardware.interfaces import Relay

RELAY_LABELS: Final[Mapping[Relay, str]] = MappingProxyType(
    {
        Relay.COOLING: "Kühlung",
        Relay.HEATING: "Heizung",
        Relay.HUMIDIFIER: "Befeuchter",
        Relay.DEHUMIDIFIER: "Entfeuchter",
        Relay.CIRCULATION_FAN: "Umluft",
        Relay.EXHAUST_FAN: "Abluft",
        Relay.LIGHT: "Licht",
        Relay.UV: "UV-Licht",
    }
)
"""German names for the command line output."""


def describe(relay: Relay) -> str:
    pin = gpio.RELAY_PINS[relay]
    return f"{RELAY_LABELS[relay]} ({relay.value}, GPIO {pin}, Pin {gpio.HEADER_PINS[pin]})"


def list_relays(active_low: bool, out: TextIO) -> None:
    print(f"{'Relais':<13}{'Name':<17}{'GPIO':>4}{'Pin':>5}", file=out)
    for relay, pin in sorted(gpio.RELAY_PINS.items(), key=lambda item: gpio.HEADER_PINS[item[1]]):
        print(
            f"{RELAY_LABELS[relay]:<13}{relay.value:<17}{pin:>4}{gpio.HEADER_PINS[pin]:>5}",
            file=out,
        )
    level = "0 V (relays_active_low = true)" if active_low else "3,3 V (relays_active_low = false)"
    print(f"Die Relais schalten bei {level} ein.", file=out)


async def _wait(stop: asyncio.Event, seconds: float | None) -> None:
    """Until ``stop`` is set or ``seconds`` have passed (``None`` = only ``stop``)."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)


async def switch_on(
    board: gpio.GpioRelayBoard,
    relays: Sequence[Relay],
    seconds: float | None,
    stop: asyncio.Event,
    out: TextIO,
) -> None:
    for relay in relays:
        await board.set(relay, True)
        print(f"{describe(relay)}: an", file=out, flush=True)
    if seconds is None:
        print("Ende mit Ctrl+C, dann gehen alle Relais aus.", file=out, flush=True)
    await _wait(stop, seconds)


async def cycle(
    board: gpio.GpioRelayBoard,
    relays: Iterable[Relay],
    seconds: float,
    stop: asyncio.Event,
    out: TextIO,
) -> None:
    """Each relay on for ``seconds``, one after the other."""
    for relay in relays:
        if stop.is_set():
            break
        await board.set(relay, True)
        print(f"{describe(relay)}: an", file=out, flush=True)
        await _wait(stop, seconds)
        await board.set(relay, False)
        print(f"{describe(relay)}: aus", file=out, flush=True)


def run(
    action: Callable[[gpio.GpioRelayBoard, asyncio.Event], Awaitable[None]],
    *,
    active_low: bool,
    out: TextIO,
) -> None:
    """Open the relays, run ``action`` until done or interrupted, then all off."""

    async def main() -> None:
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        board = gpio.open_gpio_relays(active_low=active_low)
        try:
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, stop.set)
            await action(board, stop)
        finally:
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
            board.close()
            print("Alle Relais aus.", file=out, flush=True)

    asyncio.run(main())
