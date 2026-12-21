# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos probes``: read the meat probes and the current sensor by hand (step 2.8).

It reads all four channels of the MCP3204 directly on the SPI bus, whatever ``backend``
says, and shows the raw value next to the temperature, so the wiring can be checked
before the service is switched to the real hardware. The probe types come from the
database (``reifeos probes set``); without them only raw values and resistances are shown.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TextIO

from reifeos.db._common import JsonValue
from reifeos.hardware.mcp3204 import (
    ADC_MAX,
    CHANNELS,
    CURRENT_CHANNEL,
    DEFAULT_CURRENT_TYPE,
    PROBE_TYPES,
    CurrentType,
    Mcp3204,
    NtcType,
    ProbeType,
    find_type,
    ntc_resistance,
    ntc_temperature,
    plugged_in,
    probe_calibration,
    probe_from_calibration,
)
from reifeos.hardware.spi import SpiDevice, describe_error

NO_TYPE: frozenset[str] = frozenset({"0", "-", "aus", "keiner", "none"})
"""What ``reifeos probes set N ...`` accepts for "no probe on this channel"."""


def _comma(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def describe_type(probe: ProbeType) -> str:
    if isinstance(probe, NtcType):
        return f"NTC, {_comma(probe.rn, 2)} kΩ bei 25 °C"
    kind = "Wechselstrom" if probe.ac else "Gleichstrom"
    return f"Stromsensor ({kind}), nur an Kanal {CURRENT_CHANNEL}"


def type_lines() -> list[str]:
    """``reifeos probes types``: Pi-Ager's probe types with their numbers."""
    lines = [
        f"{number:>3}  {probe.name:<13} {describe_type(probe)}"
        for number, probe in PROBE_TYPES.items()
    ]
    lines.append("  0  (keiner)      kein Fühler an diesem Kanal")
    return lines


@dataclass(frozen=True, slots=True)
class ChannelTypes:
    """The type per channel (1 to 4) and what is wrong with the stored ones."""

    types: Mapping[int, ProbeType]
    problems: tuple[str, ...] = ()


def channel_types(
    stored: Mapping[str, Mapping[str, JsonValue]], *, current_sensor: bool
) -> ChannelTypes:
    """Like the service: with ``current_sensor``, channel 4 measures the current."""
    types: dict[int, ProbeType] = {}
    problems = []
    for channel in range(1, CHANNELS + 1):
        value = stored.get(f"meat_probe_{channel}")
        if value is None:
            continue
        try:
            types[channel] = probe_from_calibration(value)
        except ValueError as exc:
            problems.append(f"Kanal {channel}: gespeicherter Typ ungültig ({exc})")
    if current_sensor and not isinstance(types.get(CURRENT_CHANNEL), CurrentType):
        types[CURRENT_CHANNEL] = PROBE_TYPES[DEFAULT_CURRENT_TYPE]
    return ChannelTypes(types, tuple(problems))


def read_channel(adc: Mcp3204, channel: int, probe: ProbeType | None) -> str:
    """One line for a channel (1 to 4). Raises :class:`OSError` if the bus fails."""
    name = "ohne Typ" if probe is None else probe.name
    label = f"Kanal {channel}  {name:<13}"
    if isinstance(probe, CurrentType):
        if channel != CURRENT_CHANNEL:
            return f"{label} Stromsensoren misst ReifeOS nur an Kanal {CURRENT_CHANNEL}"
        raw = adc.read_average(channel - 1, probe.samples)
        current = adc.current(channel - 1, probe)
        value = "nicht angeschlossen" if current is None else f"{_comma(current, 3)} A"
        return f"{label} {raw:6.0f}/{ADC_MAX}  {value}"
    raw = adc.read_average(channel - 1)
    if not plugged_in(raw):
        return f"{label} {raw:6.0f}/{ADC_MAX}  nicht eingesteckt"
    resistance = f"{_comma(ntc_resistance(raw), 1):>7} kΩ"
    if probe is None:
        return f"{label} {raw:6.0f}/{ADC_MAX}  {resistance}"
    temperature = ntc_temperature(raw, probe)
    value = "?" if temperature is None else f"{_comma(temperature, 1)} °C"
    return f"{label} {raw:6.0f}/{ADC_MAX}  {resistance}  {value}"


def read_all(adc: Mcp3204, types: ChannelTypes, out: TextIO) -> bool:
    """All four channels once; ``False`` if the bus failed (the message is printed)."""
    for channel in range(1, CHANNELS + 1):
        try:
            line = read_channel(adc, channel, types.types.get(channel))
        except OSError as exc:
            spi = adc.spi
            adc.close()
            if isinstance(spi, SpiDevice):
                print(f"Fehler: {describe_error(exc, path=spi.path, bus=spi.bus)}", file=out)
            else:
                print(f"Fehler: {exc.strerror or exc}", file=out)
            return False
        print(line, file=out)
    return True


def run(
    adc: Mcp3204,
    types: ChannelTypes,
    *,
    interval: float | None,
    out: TextIO,
    sleep: Callable[[float], None] = time.sleep,
    rounds: int | None = None,
) -> bool:
    """Read once, or every ``interval`` seconds until Ctrl+C (``rounds`` limits it for tests).

    Returns whether the last round reached the converter.
    """
    for problem in types.problems:
        print(f"Hinweis: {problem}", file=out)
    try:
        if interval is None:
            return read_all(adc, types, out)
        print(f"Lese alle {interval:g} s, Ende mit Ctrl+C.", file=out)
        done, ok = 0, True
        try:
            while True:
                print(datetime.now().strftime("%H:%M:%S"), file=out)
                ok = read_all(adc, types, out)
                done += 1
                if rounds is not None and done >= rounds:
                    return ok
                sleep(interval)
        except KeyboardInterrupt:
            print(file=out)
            return ok
    finally:
        adc.close()


class ProbeTypeError(ValueError):
    """``reifeos probes set`` got a channel or type it cannot store."""


def calibration_for(channel: int, type_text: str) -> dict[str, JsonValue] | None:
    """What ``reifeos probes set CHANNEL TYPE`` stores; ``None`` removes the type."""
    if not 1 <= channel <= CHANNELS:
        raise ProbeTypeError(f"Kanal {channel} gibt es nicht, der MCP3204 hat Kanal 1 bis 4.")
    if type_text.strip().lower() in NO_TYPE:
        return None
    try:
        number, probe = find_type(type_text)
    except KeyError:
        raise ProbeTypeError(
            f"Typ {type_text!r} unbekannt, die Liste zeigt: reifeos probes types"
        ) from None
    if isinstance(probe, CurrentType) and channel != CURRENT_CHANNEL:
        raise ProbeTypeError(
            f"{probe.name} ist ein Stromsensor, den misst ReifeOS nur an Kanal "
            f"{CURRENT_CHANNEL} (wie Pi-Ager)."
        )
    return probe_calibration(number, probe)
