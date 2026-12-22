# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei opt/pi-ager/pi_ager_loop.py (generate_cooler_failure_events,
# invoke_off_failure_event, invoke_on_failure_event).
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
"""Does the compressor follow its relay? Checked with a current sensor, as in Pi-Ager.

A current transducer around the compressor's supply line (Pi-Ager: LEM HO 6-P on the
fourth channel of the meat probe ADC) tells whether the compressor really runs. If the
relay has been on for three passes in a row and the current is at or below the
threshold, the cooling has failed (compressor, its starter or the relay broken, fuse
blown). If the relay has been off for three passes and the current is above the
threshold, the compressor does not stop (relay contacts welded). Either alarm is
repeated every ``repeat_min`` minutes while it lasts.

Without a current reading (no sensor, or a failed read) nothing is checked and the
three passes start over.

Pi-Ager compares with the current of the previous pass: it reads the value from its
database before the pass writes the new one. ReifeOS takes the current of the
measurement the pass works with, which was read 10 s later.
"""

from collections import deque
from dataclasses import dataclass, field, replace
from enum import StrEnum

PASSES = 3
"""Passes the relay must stay in one state before the current is judged
(``cooler_state_fifo_maxlen``)."""


class CompressorFailure(StrEnum):
    """What :func:`compressor_check` reports (Pi-Ager's messenger events)."""

    NOT_RUNNING = "compressor_not_running"
    """Relay on, no current (``cooler_turned_on_failure``: cooling has failed)."""
    NOT_STOPPING = "compressor_not_stopping"
    """Relay off, current flows (``cooler_turned_off_failure``)."""


@dataclass(frozen=True, slots=True)
class CompressorCheckParameters:
    """Pi-Ager's ``config_current_check``; defaults as in a new Pi-Ager 4.1.3."""

    active: bool = True
    threshold_a: float = 1.0
    """Amperes above which the compressor counts as running (``current_threshold``)."""
    repeat_min: int = 15
    """Minutes between repeated alarms (``repeat_event_cycle``)."""


def _history() -> deque[int]:
    return deque(maxlen=PASSES)


@dataclass(slots=True)
class CompressorCheckState:
    """Pi-Ager's ``cooler_state_fifo`` and the repeat timers of both alarms."""

    relay_history: deque[int] = field(default_factory=_history)
    """+1 for each pass with the relay on, -1 off, newest first."""
    not_stopping_reported: bool = False
    not_stopping_next: float = 0.0
    not_running_reported: bool = False
    not_running_next: float = 0.0

    def copy(self) -> "CompressorCheckState":
        """An independent copy."""
        return replace(self, relay_history=self.relay_history.copy())


def compressor_check(
    p: CompressorCheckParameters,
    state: CompressorCheckState,
    cooling: bool,
    current: float | None,
    now: float,
) -> CompressorFailure | None:
    """Judge the compressor after a pass has set its relay to ``cooling``.

    ``current`` is the compressor current in amperes, ``None`` without a reading. Returns
    the failure when it is to be reported now: the first time and then every
    ``repeat_min`` minutes.
    """
    history = state.relay_history
    history.appendleft(1 if cooling else -1)
    if current is None:
        history.clear()
        return None
    if not p.active:
        state.not_stopping_reported = False
        state.not_running_reported = False
        history.clear()
        return None
    repeat_s = p.repeat_min * 60
    total = sum(history)
    if total == -PASSES and current > p.threshold_a:
        if _due(state, CompressorFailure.NOT_STOPPING, repeat_s, now):
            return CompressorFailure.NOT_STOPPING
        return None
    state.not_stopping_reported = False
    if total == PASSES and current <= p.threshold_a:
        if _due(state, CompressorFailure.NOT_RUNNING, repeat_s, now):
            return CompressorFailure.NOT_RUNNING
        return None
    state.not_running_reported = False
    return None


def _due(
    state: CompressorCheckState, failure: CompressorFailure, repeat_s: int, now: float
) -> bool:
    """invoke_off_failure_event / invoke_on_failure_event: report now?"""
    if failure is CompressorFailure.NOT_STOPPING:
        reported, next_at = state.not_stopping_reported, state.not_stopping_next
    else:
        reported, next_at = state.not_running_reported, state.not_running_next
    if reported and now < next_at:
        return False
    if failure is CompressorFailure.NOT_STOPPING:
        state.not_stopping_reported, state.not_stopping_next = True, now + repeat_s
    else:
        state.not_running_reported, state.not_running_next = True, now + repeat_s
    return True


__all__ = [
    "PASSES",
    "CompressorCheckParameters",
    "CompressorCheckState",
    "CompressorFailure",
    "compressor_check",
]
