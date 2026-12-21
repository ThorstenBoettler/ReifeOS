# SPDX-License-Identifier: GPL-3.0-only
"""Switching inputs and faults of the simulated cabinet while the service runs.

``reifeos simulate`` writes them to ``simulator.json`` in the data directory; the
simulator looks at the file several times a second (step 2.7). So every alarm can be
tried on the PC or on a Pi without the parts: the door switch, the UPS, a power
failure, a humidifier or compressor that stopped working. Keys missing in the file have
their normal state; the compressor then behaves as ``[simulator] compressor_fault``
says.
"""

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Final

from reifeos.config import CompressorFault

CONTROL_FILENAME: Final = "simulator.json"


class SimulatorControlError(ValueError):
    """The control file cannot be read; the message says why, in German."""


@dataclass(frozen=True, slots=True)
class SimulatorControl:
    switch_closed: bool = False
    battery_low: bool = False
    """The UPS reports a low battery."""
    power_failed: bool = False
    humidifier_broken: bool = False
    """The humidifier relay switches, but no moisture comes out."""
    compressor_fault: CompressorFault | None = None
    """``None``: as configured (``[simulator] compressor_fault``)."""


def read_control(path: Path) -> SimulatorControl:
    """The control file; the normal state if there is none."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return SimulatorControl()
    except OSError as exc:
        raise SimulatorControlError(f"{path} ist nicht lesbar: {exc.strerror or exc}") from exc
    try:
        values = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SimulatorControlError(f"{path} ist kein gültiges JSON: {exc.msg}") from exc
    if not isinstance(values, dict):
        raise SimulatorControlError(f"{path} muss ein JSON-Objekt enthalten.")
    known = {field.name for field in fields(SimulatorControl)}
    unknown = sorted(set(values) - known)
    if unknown:
        raise SimulatorControlError(f"{path}: unbekannte Schlüssel {', '.join(unknown)}.")
    for name in known - {"compressor_fault"}:
        if not isinstance(values.get(name, False), bool):
            raise SimulatorControlError(f"{path}: {name} muss true oder false sein.")
    fault = values.get("compressor_fault")
    try:
        compressor_fault = None if fault is None else CompressorFault(fault)
    except ValueError:
        choices = ", ".join(f.value for f in CompressorFault)
        raise SimulatorControlError(f"{path}: compressor_fault muss {choices} sein.") from None
    return SimulatorControl(
        switch_closed=values.get("switch_closed", False),
        battery_low=values.get("battery_low", False),
        power_failed=values.get("power_failed", False),
        humidifier_broken=values.get("humidifier_broken", False),
        compressor_fault=compressor_fault,
    )


def write_control(path: Path, control: SimulatorControl) -> None:
    """Store the control file in one step, so the simulator never reads half of it."""
    values = {name: value for name, value in asdict(control).items() if value}
    if control.compressor_fault is not None:
        values["compressor_fault"] = control.compressor_fault.value
    if not values:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
