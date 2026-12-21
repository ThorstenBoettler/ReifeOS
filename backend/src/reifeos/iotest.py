# SPDX-License-Identifier: GPL-3.0-only
"""Commands for the inputs and the buzzer (step 2.7).

* ``reifeos simulate``: switch the inputs and faults of the simulated cabinet while the
  service runs (:mod:`reifeos.hardware.simulator_control`), to try every alarm;
* ``reifeos inputs``: read switch, UPS and power monitor on the Pi, for wiring;
* ``reifeos buzzer``: play a beep sequence on the Pi's buzzer.

The last two use the GPIO lines directly. The service with real hardware holds them,
so it has to be stopped first; with the simulator they are free.
"""

import asyncio
import contextlib
import signal
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Final, TextIO

from reifeos.config import CompressorFault
from reifeos.control.alarms import Alarms, BeepPattern
from reifeos.hardware import gpio
from reifeos.hardware.interfaces import InputReading
from reifeos.hardware.simulator_control import (
    SimulatorControl,
    read_control,
    write_control,
)

# --- reifeos simulate --------------------------------------------------------------------

type Change = Callable[[SimulatorControl], SimulatorControl]


def _switch(closed: bool) -> Change:
    return lambda control: replace(control, switch_closed=closed)


def _battery(low: bool) -> Change:
    return lambda control: replace(control, battery_low=low)


def _power(failed: bool) -> Change:
    return lambda control: replace(control, power_failed=failed)


def _humidifier(broken: bool) -> Change:
    return lambda control: replace(control, humidifier_broken=broken)


def _compressor(fault: CompressorFault | None) -> Change:
    return lambda control: replace(control, compressor_fault=fault)


SIMULATE_CHOICES: Final[Mapping[str, Mapping[str, Change]]] = {
    "switch": {"open": _switch(False), "closed": _switch(True)},
    "battery": {"ok": _battery(False), "low": _battery(True)},
    "power": {"ok": _power(False), "failed": _power(True)},
    "humidifier": {"ok": _humidifier(False), "broken": _humidifier(True)},
    "compressor": {
        "config": _compressor(None),
        "ok": _compressor(CompressorFault.NONE),
        "no_start": _compressor(CompressorFault.NO_START),
        "no_stop": _compressor(CompressorFault.NO_STOP),
    },
}
"""``reifeos simulate WHAT STATE`` and what it changes."""


def simulate(path: Path, what: str | None, state: str | None) -> SimulatorControl:
    """Change one input or fault (``reset``: all back to normal) and return them all."""
    control = read_control(path)
    if what == "reset":
        control = SimulatorControl()
    elif what is not None:
        assert state is not None
        control = SIMULATE_CHOICES[what][state](control)
    if what is not None:
        write_control(path, control)
    return control


def control_lines(control: SimulatorControl, configured: CompressorFault) -> list[str]:
    fault = control.compressor_fault
    compressor = {
        CompressorFault.NONE: "läuft normal",
        CompressorFault.NO_START: "läuft nicht an",
        CompressorFault.NO_STOP: "geht nicht aus",
    }[configured if fault is None else fault]
    if fault is None:
        compressor += " (wie compressor_fault in der Konfiguration)"
    return [
        f"  Schalter:   {'geschlossen' if control.switch_closed else 'offen'}",
        f"  USV-Akku:   {'schwach' if control.battery_low else 'in Ordnung'}",
        f"  Strom:      {'ausgefallen' if control.power_failed else 'da'}",
        f"  Befeuchter: {'ohne Wirkung' if control.humidifier_broken else 'in Ordnung'}",
        f"  Kompressor: {compressor}",
    ]


# --- reifeos inputs ----------------------------------------------------------------------


def _de(seconds: float) -> str:
    return f"{seconds:g}".replace(".", ",")


def input_line(reading: InputReading) -> str:
    switch = "geschlossen" if reading.switch_closed else "offen"
    battery = "schwach" if reading.battery_low else "in Ordnung"
    power = "ausgefallen" if reading.power_failed else "da"
    return (
        f"Schalter (GPIO {gpio.SWITCH_PIN}): {switch}, "
        f"USV-Akku (GPIO {gpio.UPS_BATTERY_PIN}): {battery}, "
        f"Strom (GPIO {gpio.POWER_MONITOR_PIN}): {power}"
    )


def watch_inputs(
    *,
    interval: float | None,
    out: TextIO,
    sleep: Callable[[float], None] = time.sleep,
    rounds: int | None = None,
) -> None:
    """Read once, or every ``interval`` seconds until Ctrl+C (only changes are printed)."""
    inputs = gpio.open_gpio_inputs()
    try:
        if interval is None:
            print(input_line(asyncio.run(inputs.read())), file=out)
            return
        print(f"Lese alle {_de(interval)} s, zeige jede Änderung, Ende mit Ctrl+C.", file=out)
        last, done = None, 0
        with contextlib.suppress(KeyboardInterrupt):
            while rounds is None or done < rounds:
                reading = asyncio.run(inputs.read())
                if reading != last:
                    print(f"{datetime.now():%H:%M:%S} {input_line(reading)}", file=out, flush=True)
                    last = reading
                done += 1
                sleep(interval)
    finally:
        inputs.close()


# --- reifeos buzzer ----------------------------------------------------------------------


def play(pattern: BeepPattern, out: TextIO) -> None:
    """Play ``pattern`` on the buzzer; Ctrl+C stops it, the buzzer is silent afterwards."""

    async def main() -> None:
        loop = asyncio.get_running_loop()
        buzzer = gpio.open_gpio_buzzer()
        task = asyncio.create_task(Alarms(buzzer, {}).play(pattern))
        try:
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, task.cancel)
            with contextlib.suppress(asyncio.CancelledError):
                await task
        finally:
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
            buzzer.close()

    print(
        f"Summer an GPIO {gpio.BUZZER_PIN} (Pin {gpio.HEADER_PINS[gpio.BUZZER_PIN]}): "
        f"{pattern.repeat}-mal {_de(pattern.on_s)} s an, "
        f"dann {_de(pattern.off_s + pattern.pause_s)} s Pause",
        file=out,
        flush=True,
    )
    asyncio.run(main())
