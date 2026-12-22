# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei opt/pi-ager/pi_ager_cl_agingtable.py (doAgingtableLoop und
# read_dictionary_write_settings).
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
"""Aging programs (Pi-Ager: "Reifetabellen"): when the phases change and what they set.

A program is a list of phases, each with a duration in hours and optional values. When
a phase starts, its values replace the operating mode, the two setpoints and the timers
of the circulation and exhaust fan; an empty value keeps what is set at that moment
(:func:`phase_settings`). The values stay after the program, Pi-Ager "continues to work
with the last values". The offsets that depend on the setpoint follow by themselves,
because ReifeOS evaluates them for every setpoint (Pi-Ager recomputes them at each
phase change).

:class:`ProgramTimer` is the timing of Pi-Ager's ``doAgingtableLoop``:

* A start at phase *p* and hour *h* (Pi-Ager's start period and start hour, counted from
  1) applies phase *p* at once and counts the first *h* - 1 hours as done. A phase or
  hour beyond the end of the program means the last phase or its last hour.
* A phase ends after its hours; the next one starts, after the last one the program is
  over.
* The current hour of the phase (Pi-Ager ``agingtable_period_hour``) is counted from 1.
  Pi-Ager stores it whenever it changes and continues there after a power failure or a
  restart: the time the cabinet was off does not count, and the started hour begins
  again (:meth:`ProgramTimer.restart_elapsed_s`).

Deviations: the time is measured on the monotonic clock instead of the wall clock (the
Pi has no real-time clock, its time can jump when it syncs after booting), and a phase
starts exactly when the one before has run its hours, not at the first check after that
(Pi-Ager checks every second, so the difference is at most one second per phase).
Pi-Ager also cuts the decimals of a phase's values, but its tables only hold whole
numbers anyway; ReifeOS keeps them. Pi-Ager stops the program thread with an error when
a phase runs in mode 0 (Kühlen, a missing log text); ReifeOS runs it.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Self

from pydantic import ValidationError

from reifeos.control.settings import (
    ClimateSettings,
    FanTimerSettings,
    LightTimerSettings,
    SettingsError,
    TimerSettings,
    validation_message,
)
from reifeos.db._common import JsonValue
from reifeos.db.programs import Phase

HOUR_S = 3600.0


@dataclass(frozen=True, slots=True)
class PhaseChange:
    """A phase that starts, or the end of the program."""

    phase: int | None
    """Index of the phase that starts (from 0), ``None`` when the program is over."""


class ProgramTimer:
    """Which phase of a running program is due (Pi-Ager's ``doAgingtableLoop``)."""

    def __init__(
        self,
        hours: Sequence[int],
        phase: int,
        elapsed_s: float,
        now: float,
        hour_s: float = HOUR_S,
    ) -> None:
        """Continue at ``phase`` (from 0) with ``elapsed_s`` of it done.

        More time than the phase lasts counts as its last hour, as Pi-Ager limits the
        stored hour to the hours of the phase.
        """
        if not hours or any(h <= 0 for h in hours):
            raise ValueError(f"every phase needs a duration: {list(hours)}")
        if not 0 <= phase < len(hours):
            raise ValueError(f"phase {phase} is not in the program")
        self.hours = tuple(hours)
        self.hour_s = hour_s
        self.phase = phase
        self.finished = False
        if elapsed_s >= self.hours[phase] * hour_s:
            elapsed_s = (self.hours[phase] - 1) * hour_s
        self.phase_start = now - max(0.0, elapsed_s)

    @classmethod
    def start(
        cls,
        hours: Sequence[int],
        now: float,
        phase: int = 1,
        hour: int = 1,
        hour_s: float = HOUR_S,
    ) -> Self:
        """Start at ``phase`` and ``hour``, both counted from 1 (Pi-Ager's manual start).

        A phase beyond the end is the last one, an hour beyond the end of the phase its
        last hour.
        """
        if phase < 1 or hour < 1:
            raise ValueError("phase and hour are counted from 1")
        return cls(hours, min(phase, len(hours)) - 1, (hour - 1) * hour_s, now, hour_s)

    def phase_duration_s(self, phase: int | None = None) -> float:
        return self.hours[self.phase if phase is None else phase] * self.hour_s

    def elapsed_s(self, now: float) -> float:
        """Time spent in the current phase."""
        return now - self.phase_start

    def hour(self, now: float) -> int:
        """Current hour of the phase, from 1 (Pi-Ager ``agingtable_period_hour``)."""
        return int(self.elapsed_s(now) // self.hour_s) + 1

    def restart_elapsed_s(self, now: float) -> float:
        """What survives a power failure in Pi-Ager: the hours done before this one."""
        return (self.hour(now) - 1) * self.hour_s

    def remaining_s(self, now: float) -> float:
        """Time until the end of the program."""
        later = sum(self.hours[self.phase + 1 :]) * self.hour_s
        return max(0.0, self.phase_duration_s() - self.elapsed_s(now)) + later

    def advance(self, now: float) -> list[PhaseChange]:
        """The phases that started up to ``now``, and the end of the program."""
        changes = []
        while not self.finished and now >= self.phase_start + self.phase_duration_s():
            self.phase_start += self.phase_duration_s()
            if self.phase + 1 < len(self.hours):
                self.phase += 1
                changes.append(PhaseChange(self.phase))
            else:
                self.finished = True
                changes.append(PhaseChange(None))
        return changes


PHASE_FIELDS = (
    "mode",
    "setpoint_temperature",
    "setpoint_humidity",
    "circulation.on_s",
    "circulation.off_s",
    "exhaust.on_s",
    "exhaust.off_s",
)
"""What a phase sets: the seven values Pi-Ager's ``write_settings`` writes."""

_PHASE_ATTRIBUTES = {
    "mode": "mode",
    "setpoint_temperature": "temperature",
    "setpoint_humidity": "humidity",
    "circulation.on_s": "circulation_duration_s",
    "circulation.off_s": "circulation_period_s",
    "exhaust.on_s": "exhaust_duration_s",
    "exhaust.off_s": "exhaust_period_s",
}
"""The attribute of :class:`Phase` for each of :data:`PHASE_FIELDS`."""


def day_of(hours: Sequence[int], phase: int, elapsed_h: float) -> tuple[int, int]:
    """Day and number of days of the whole program, as the overview counts them.

    ``phase`` counts from 1; ``elapsed_h`` is the time spent in it.
    """
    days = max(1, math.ceil(sum(hours) / 24))
    done = sum(hours[: phase - 1]) + math.floor(elapsed_h)
    return min(done // 24 + 1, days), days


def with_values(phase: Phase, values: Mapping[str, JsonValue]) -> Phase:
    """``phase`` with some of its values set, named as in :data:`PHASE_FIELDS`."""
    attributes: dict[str, Any] = {_PHASE_ATTRIBUTES[name]: value for name, value in values.items()}
    return replace(phase, **attributes)


def same_values(phase: Phase, other: Phase) -> bool:
    """Whether both phases set the same values; duration and comment do not count."""
    return all(
        getattr(phase, attribute) == getattr(other, attribute)
        for attribute in _PHASE_ATTRIBUTES.values()
    )


NO_LIGHTS = LightTimerSettings()
"""UV light and light when a phase brings fan timers to a cabinet without timers."""


def phase_settings(
    phase: Phase, climate: ClimateSettings, timers: TimerSettings | None
) -> tuple[ClimateSettings, TimerSettings | None]:
    """The settings once ``phase`` starts; raises :class:`SettingsError` if invalid.

    Empty values keep the current setting. Without timer settings and without fan times
    in the phase, there are still no timers; a phase with fan times creates them, with
    UV light and light off.
    """
    climate_values = climate.model_dump(mode="json")
    for name, value in (
        ("mode", phase.mode),
        ("setpoint_temperature", phase.temperature),
        ("setpoint_humidity", phase.humidity),
    ):
        if value is not None:
            climate_values[name] = value
    fans = {
        ("circulation", "on_s"): phase.circulation_duration_s,
        ("circulation", "off_s"): phase.circulation_period_s,
        ("exhaust", "on_s"): phase.exhaust_duration_s,
        ("exhaust", "off_s"): phase.exhaust_period_s,
    }
    new_timers: TimerSettings | None = timers
    timer_values: dict[str, JsonValue] | None = None
    if timers is not None or any(value is not None for value in fans.values()):
        base = timers or TimerSettings(
            circulation=FanTimerSettings(),
            exhaust=FanTimerSettings(),
            uv=NO_LIGHTS,
            light=NO_LIGHTS,
        )
        timer_values = base.model_dump(mode="json")
        for (fan, field), value in fans.items():
            if value is not None:
                fan_values = timer_values[fan]
                assert isinstance(fan_values, dict)
                fan_values[field] = value
    try:
        new_climate = ClimateSettings.model_validate(climate_values)
        if timer_values is not None:
            new_timers = TimerSettings.model_validate(timer_values)
    except ValidationError as exc:
        raise SettingsError(validation_message(exc)) from None
    return new_climate, new_timers


def phase_values(climate: ClimateSettings, timers: TimerSettings | None) -> dict[str, JsonValue]:
    """The values a phase sets, by the names of :data:`PHASE_FIELDS`."""
    values: dict[str, JsonValue] = {
        "mode": int(climate.mode),
        "setpoint_temperature": climate.setpoint_temperature,
        "setpoint_humidity": climate.setpoint_humidity,
    }
    if timers is not None:
        values["circulation.on_s"] = timers.circulation.on_s
        values["circulation.off_s"] = timers.circulation.off_s
        values["exhaust.on_s"] = timers.exhaust.on_s
        values["exhaust.off_s"] = timers.exhaust.off_s
    return values


def changed_values(
    before: dict[str, JsonValue], after: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    """``{name: {"from": old, "to": new}}`` for every value that changed."""
    return {
        name: {"from": before.get(name), "to": value}
        for name, value in after.items()
        if before.get(name) != value
    }


def check_phases(
    phases: Sequence[Phase],
    start: int,
    climate: ClimateSettings,
    timers: TimerSettings | None,
) -> None:
    """Raise :class:`SettingsError` if a phase from index ``start`` on would not apply."""
    for index in range(start, len(phases)):
        try:
            climate, timers = phase_settings(phases[index], climate, timers)
        except SettingsError as exc:
            raise SettingsError(f"Phase {index + 1}: {exc}") from None
