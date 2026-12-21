# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei opt/pi-ager/pi_ager_loop.py (control_defrost und der Abtau-Zyklus in doMainLoop).
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
"""Defrosting the evaporator, as in Pi-Ager.

At low setpoints the evaporator collects ice. Every ``cycle_hours`` the cabinet
defrosts: the compressor stops, the heater runs and, if set, the circulation fan
blows the warm air over the evaporator, until the cabinet is ``temperature_offset``
warmer than the setpoint. Then the climate control takes over again.

Defrosting only happens while the setpoint is below ``temperature_limit``; at higher
setpoints the evaporator stays free of ice anyway. Switching defrosting off, or a
setpoint at or above the limit, ends a running defrost at once and the cycle starts
over.

A pass of the control calls :func:`defrost_check` first, then the climate control
(which leaves compressor, heater and circulation fan alone while defrosting), then
:func:`defrost_timer`. That is Pi-Ager's order, with one difference: Pi-Ager checks the
temperature of the previous pass, because ``control_defrost`` runs before the sensors
are read; ReifeOS checks the current reading, so a defrost ends one pass (10 s) earlier.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Self


class DefrostEvent(StrEnum):
    """What :func:`defrost_check` reports (Pi-Ager's messenger events)."""

    STARTED = "defrost_started"
    """``Defrost_started``"""
    STOPPED = "defrost_stopped"
    """``Defrost_stopped``"""


@dataclass(frozen=True, slots=True)
class DefrostParameters:
    """Pi-Ager's ``config_defrost``; defaults as in a new Pi-Ager 4.1.3."""

    active: bool = True
    temperature_offset: float = 4.0
    """Defrosting ends at setpoint plus this (``temperature``)."""
    cycle_hours: int = 6
    """Hours from one defrost to the next (``cycle_hours``)."""
    temperature_limit: float = 8.0
    """Only defrost while the setpoint is below this (``temp_limit``)."""
    circulation: bool = True
    """The circulation fan runs while defrosting (``circulate_air``)."""


@dataclass(slots=True)
class DefrostState:
    """What Pi-Ager keeps in globals: ``defrost_status``, ``defrost_cycle_elapsed``,
    ``defrost_cycle_seconds`` and ``pi_ager_init.defrost_cycle_start``."""

    cycle_start: float
    cycle_s: int
    defrosting: bool = False
    cycle_elapsed: bool = False
    """The cycle has run out and the next check may start defrosting."""

    @classmethod
    def start(cls, p: DefrostParameters, now: float) -> Self:
        """The state at the start: the first cycle begins ``now``."""
        return cls(cycle_start=now, cycle_s=p.cycle_hours * 3600)


def defrost_check(
    p: DefrostParameters, state: DefrostState, setpoint_temperature: float, temperature: float
) -> DefrostEvent | None:
    """Start, continue or end defrosting (``control_defrost``).

    ``temperature`` is the reading of the climate sensor, rounded to 0.01 like Pi-Ager's.
    Afterwards ``state.defrosting`` tells whether the cabinet defrosts in this pass:
    then the compressor is off, the heater on and the circulation fan as
    ``p.circulation`` says. Returns an event when defrosting started or ended.
    """
    was_defrosting = state.defrosting

    def stop(*, new_cycle: bool) -> DefrostEvent | None:
        state.defrosting = False
        if new_cycle:
            state.cycle_elapsed = False
        return DefrostEvent.STOPPED if was_defrosting else None

    if not p.active or setpoint_temperature >= p.temperature_limit:
        return stop(new_cycle=True)
    if not state.cycle_elapsed:
        return stop(new_cycle=False)
    if temperature >= setpoint_temperature + p.temperature_offset:  # done
        return stop(new_cycle=True)
    state.defrosting = True
    return None if was_defrosting else DefrostEvent.STARTED


def defrost_timer(p: DefrostParameters, state: DefrostState, now: float) -> None:
    """Let the cycle run; a changed ``cycle_hours`` starts it anew.

    Pi-Ager compares the setting while reading the settings of the pass and runs the
    timer just before the operating modes; neither depends on the other parts of the
    pass, so they are one function here.
    """
    cycle_s = p.cycle_hours * 3600
    if cycle_s != state.cycle_s:
        state.cycle_s = cycle_s
        state.cycle_start = now
    if now >= state.cycle_start + state.cycle_s:
        state.cycle_start = now
        state.cycle_elapsed = True


__all__ = [
    "DefrostEvent",
    "DefrostParameters",
    "DefrostState",
    "defrost_check",
    "defrost_timer",
]
