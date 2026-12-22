# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei opt/pi-ager/pi_ager_loop.py (Zeitsteuerung von Umluft, Abluft, UV-Licht und Licht
# in doMainLoop, Umluft bei UV-Licht, Schalten von UV-Licht und Licht).
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
"""Timers of the circulation fan, exhaust fan, UV light and light, as in Pi-Ager.

:func:`timer_step` is the timer part of one pass of Pi-Ager's ``doMainLoop``. What
Pi-Ager keeps in ``pi_ager_init`` and in local variables of the loop (start and stop of
each timer, the settings it saw last) lives in :class:`TimerState`. The checks, their
order and every quirk are Pi-Ager's; the tests compare them with the original code.

The fans (Pi-Ager: ``circulation_air_*`` and ``exhaust_air_*``) run ``on_s`` seconds and
then pause ``off_s`` seconds. ``off_s = 0`` means always on, ``on_s = 0`` always off.
The timers add to the climate control: the circulation fan also runs while the heater,
the compressor or the humidifier runs, the exhaust fan also when mode 4 dehumidifies.

UV light and light (``uv_*``, ``light_*``) have three modes:

* 0 Aus: off.
* 1 EIN/AUS-Dauer: on for ``on_s``, then off for ``off_s``, starting with "on" when the
  service starts or the settings change. ``off_s = 0`` is always on.
* 2 EIN-Dauer und Uhrzeit: every day at ``switch_on_hour:switch_on_minute`` local time
  for ``on_s`` seconds.

The UV light only switches on if it is not paused (Pi-Ager ``status_uv_manual``, the
"UV-Licht aus/Automatik" button on its admin page). With ``uv_circulation`` (Pi-Ager
``uv_check``) the circulation fan runs while the UV light is on.

The timers look at the time once per control pass, so they switch at the first pass
after a time is up. Two of Pi-Ager's quirks stay: a fan is still off in the pass that
ends its pause and only starts in the next one, so after the first run every run is one
pass shorter and every pause one pass longer than set (the cycle keeps its length); UV
light and light in mode 1 are still on in a pass that falls exactly on the end of their
time.

Not here: the switch on the cabinet (:mod:`reifeos.control.switch`) and the display's
light button, which holds the light on for ten minutes (:meth:`Core.set_manual_light`);
both lie over what the timers ask for.
"""

import datetime
from dataclasses import dataclass, replace
from enum import IntEnum

from reifeos.hardware import Relay


class LightMode(IntEnum):
    """Mode of the UV light or light timer (Pi-Ager ``uv_modus``, ``light_modus``)."""

    OFF = 0
    """Aus"""
    INTERVAL = 1
    """EIN/AUS-Dauer"""
    DAILY = 2
    """EIN-Dauer und Uhrzeit"""


@dataclass(frozen=True, slots=True)
class FanTimer:
    """Timer of the circulation or exhaust fan."""

    on_s: int = 0
    """Pi-Ager ``*_air_duration``: seconds on."""
    off_s: int = 0
    """Pi-Ager ``*_air_period``: seconds of pause between two runs."""


@dataclass(frozen=True, slots=True)
class LightTimer:
    """Timer of the UV light or light."""

    mode: LightMode = LightMode.OFF
    on_s: int = 0
    """Pi-Ager ``*_duration``: seconds on."""
    off_s: int = 0
    """Pi-Ager ``*_period``: seconds off between two intervals (mode 1)."""
    switch_on_hour: int = 0
    """Pi-Ager ``switch_on_*_hour``: local time to switch on (mode 2)."""
    switch_on_minute: int = 0


@dataclass(frozen=True, slots=True)
class TimerParameters:
    circulation: FanTimer = FanTimer()
    exhaust: FanTimer = FanTimer()
    uv: LightTimer = LightTimer()
    light: LightTimer = LightTimer()
    uv_enabled: bool = True
    """``False``: the UV light is paused (Pi-Ager ``status_uv_manual = 0``)."""
    uv_circulation: bool = False
    """The circulation fan runs while the UV light is on (Pi-Ager ``uv_check``)."""


@dataclass(slots=True)
class FanTimerState:
    timer: FanTimer
    """The settings of the last pass; a change restarts the timer."""
    start: float
    """Start of the current run (Pi-Ager ``pi_ager_init.*_air_start``)."""


@dataclass(slots=True)
class LightTimerState:
    timer: LightTimer
    """The settings of the last pass; a change restarts the timer."""
    start: float
    """Start of the current or next interval (Pi-Ager ``pi_ager_init.*_starttime``)."""
    stop: float
    """Its end (``pi_ager_init.*_stoptime``); unix time in mode 2."""
    started_at: float
    """When the timers started (Pi-Ager ``pi_ager_init.system_starttime``)."""
    settings_changed: bool = True
    """Mode 2 computes start and stop anew (``uv_settings_changed``)."""


@dataclass(slots=True)
class TimerState:
    """What the timers remember between two passes."""

    circulation: FanTimerState
    exhaust: FanTimerState
    uv: LightTimerState
    light: LightTimerState

    @classmethod
    def start(cls, p: TimerParameters, now: float) -> "TimerState":
        """The state when the control starts at ``now`` (Pi-Ager ``set_system_starttime``)."""
        return cls(
            circulation=FanTimerState(p.circulation, now),
            exhaust=FanTimerState(p.exhaust, now),
            uv=LightTimerState(p.uv, now, now, now),
            light=LightTimerState(p.light, now, now, now),
        )

    def copy(self) -> "TimerState":
        """An independent copy (the settings in it are immutable and shared)."""
        return TimerState(
            replace(self.circulation), replace(self.exhaust), replace(self.uv), replace(self.light)
        )


def timer_step(p: TimerParameters, state: TimerState, now: float, wall: float) -> dict[Relay, bool]:
    """Decide what the timers switch in this pass.

    ``now`` is a time in seconds for the intervals, e.g. :func:`time.monotonic`; ``wall``
    the unix time for the time of day of mode 2. Returns the circulation fan, exhaust
    fan, UV light and light as the timers want them; the circulation and exhaust fan are
    on as well when the climate control needs them.
    """
    _fan_settings(p.circulation, state.circulation, now)
    _fan_settings(p.exhaust, state.exhaust, now)
    _light_settings(p.uv, state.uv, now)
    _light_settings(p.light, state.light, now)

    circulation = _fan(p.circulation, state.circulation, now)
    exhaust = _fan(p.exhaust, state.exhaust, now)
    uv = _light(p.uv, state.uv, now, wall) and p.uv_enabled
    light = _light(p.light, state.light, now, wall)
    if uv and p.uv_circulation:
        circulation = True
    return {
        Relay.CIRCULATION_FAN: circulation,
        Relay.EXHAUST_FAN: exhaust,
        Relay.UV: uv,
        Relay.LIGHT: light,
    }


def _fan_settings(timer: FanTimer, state: FanTimerState, now: float) -> None:
    """New settings restart the timer with a run."""
    if timer != state.timer:
        state.timer = timer
        state.start = now


def _light_settings(timer: LightTimer, state: LightTimerState, now: float) -> None:
    """New settings restart the timer: mode 1 with an interval, mode 2 for today."""
    if timer != state.timer:
        state.timer = timer
        state.start = now
        state.stop = now + timer.on_s
        state.settings_changed = True


def _fan(timer: FanTimer, state: FanTimerState, now: float) -> bool:
    """Timer of the circulation or exhaust fan."""
    if timer.off_s == 0 and timer.on_s == 0:
        return False
    if timer.off_s == 0:
        return True
    if timer.on_s == 0:
        return False
    on = now < state.start + timer.on_s
    if now >= state.start + timer.off_s + timer.on_s:
        state.start = now
    return on


def _light(timer: LightTimer, state: LightTimerState, now: float, wall: float) -> bool:
    """Timer of the UV light or light."""
    if timer.mode == LightMode.OFF:
        return False
    if timer.mode == LightMode.INTERVAL:
        if timer.on_s == 0:
            return False
        if timer.off_s == 0:
            return True
        if state.stop == state.started_at:  # first run
            state.stop = state.start + timer.on_s
        on = state.start <= now <= state.stop
        if now > state.stop:
            state.start = now + timer.off_s
            state.stop = state.start + timer.on_s
        return on
    if timer.on_s == 0:
        return False
    if state.settings_changed:
        state.start = _today_at(wall, timer.switch_on_hour, timer.switch_on_minute)
        state.stop = state.start + timer.on_s
        state.settings_changed = False
    on = state.start <= wall <= state.stop
    if wall > state.stop:  # the next cycle, today's if this one was yesterday's
        state.start = _today_at(wall, timer.switch_on_hour, timer.switch_on_minute)
        state.stop = state.start + timer.on_s
    return on


def _today_at(wall: float, hour: int, minute: int) -> float:
    """Unix time of today ``hour:minute`` in local time."""
    today = datetime.datetime.fromtimestamp(wall)
    return today.replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()
