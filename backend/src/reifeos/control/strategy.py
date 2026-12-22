# SPDX-License-Identifier: GPL-3.0-only
"""The control strategy the core runs: Pi-Ager's climate control, timers and defrosting."""

import copy
import logging
import math
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Self

from reifeos.control.climate import ClimateParameters, ClimateState, control_step
from reifeos.control.compressor_check import (
    CompressorCheckParameters,
    CompressorCheckState,
    CompressorFailure,
    compressor_check,
)
from reifeos.control.defrost import (
    DefrostEvent,
    DefrostParameters,
    DefrostState,
    defrost_check,
    defrost_timer,
)
from reifeos.control.settings import (
    ClimateSettings,
    CompressorCheckSettings,
    DefrostSettings,
    TimerSettings,
)
from reifeos.control.timers import TimerParameters, TimerState, timer_step
from reifeos.core import CabinetStatus, ControlEvent
from reifeos.hardware import ClimateReading, Relay

logger = logging.getLogger(__name__)

NO_DEFROST = DefrostParameters(active=False)
NO_COMPRESSOR_CHECK = CompressorCheckParameters(active=False)


def whole_seconds(seconds: float) -> float:
    """The time as Pi-Ager's control sees it: ``get_current_time`` is ``int(time.time())``."""
    return float(math.floor(seconds))


def _decimal(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


class ClimateStrategy:
    """Switches the relays from the control settings, like Pi-Ager's main loop.

    Without climate settings everything stays off. Without timer settings the fans run
    only when the climate control needs them, and light and UV light stay off. Without
    defrost settings the cabinet does not defrost, without settings for the compressor
    check (or without a current sensor) the compressor is not checked. If a single
    reading of the climate sensor fails, the relays (timers included, as in Pi-Ager)
    stay as they are until it answers again; if it keeps failing the core puts the
    cabinet into the safe state.

    One pass, in Pi-Ager's order: defrost check, climate control and timers, defrost
    cycle, compressor check. Defrosting and compressor failures are reported as events
    (:meth:`take_events`).

    The compressor's switch-on delay also runs when the compressor went off without the
    control: at the start of the service (it may have run until just before) and after
    the safe state. Pi-Ager starts it only when its control switches the compressor off.
    ``protect_compressor_at_start=False`` leaves out the start, for comparing with
    Pi-Ager.

    ``clock`` measures the intervals (monotonic, or the simulated time), ``wall_clock``
    gives the unix time for the timers that switch at a time of day. Both count in whole
    seconds, as in Pi-Ager: a timer that starts anew at the end of its period (the
    defrost cycle, the fan timers) loses the fraction of a second each time. With the
    fractions, the 6-hour defrost cycle moved about a minute against Pi-Ager's in eight
    weeks (found by the comparison in step 2.12).

    When the control is started again after a stop (:meth:`restart`), everything begins
    afresh as at the start of the service, like Pi-Ager's main loop when it starts.
    """

    def __init__(
        self,
        settings: ClimateSettings | None,
        timers: TimerSettings | None = None,
        defrost: DefrostSettings | None = None,
        compressor_check: CompressorCheckSettings | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        protect_compressor_at_start: bool = True,
    ) -> None:
        self._clock = clock
        self._wall_clock = wall_clock
        self._protect_compressor_at_start = protect_compressor_at_start
        self.state = ClimateState()
        self.timer_state: TimerState | None = None
        self.defrost_state: DefrostState | None = None
        self.compressor_check_state = CompressorCheckState()
        self.settings: ClimateSettings | None = None
        self.parameters: ClimateParameters | None = None
        self.timers: TimerSettings | None = None
        self.timer_parameters: TimerParameters | None = None
        self.defrost: DefrostSettings | None = None
        self.defrost_parameters = NO_DEFROST
        self.compressor_check: CompressorCheckSettings | None = None
        self.compressor_check_parameters = NO_COMPRESSOR_CHECK
        self._compressor_on = protect_compressor_at_start
        self._events: list[ControlEvent] = []
        self.apply(settings, timers, defrost, compressor_check)

    def apply(
        self,
        settings: ClimateSettings | None,
        timers: TimerSettings | None = None,
        defrost: DefrostSettings | None = None,
        compressor_check: CompressorCheckSettings | None = None,
    ) -> None:
        """Use new settings from the next decision on; the control keeps its memory.

        Changed timer settings restart that timer, a changed defrost cycle starts anew,
        as in Pi-Ager.
        """
        self.settings = settings
        self.parameters = settings.parameters() if settings is not None else None
        self.timers = timers
        self.timer_parameters = timers.parameters() if timers is not None else None
        self.defrost = defrost
        self.defrost_parameters = defrost.parameters() if defrost is not None else NO_DEFROST
        self.compressor_check = compressor_check
        self.compressor_check_parameters = (
            compressor_check.parameters() if compressor_check is not None else NO_COMPRESSOR_CHECK
        )

    def stop(self) -> None:
        """The control was stopped: a running defrost ends, as in Pi-Ager."""
        if self.defrosting:
            self._events.append(
                ControlEvent(
                    DefrostEvent.STOPPED, "info", "Abtauen beendet, die Regelung wurde angehalten"
                )
            )
        self.defrost_state = None

    def restart(self) -> None:
        """Begin afresh (the control was stopped): timers, defrost cycle, delays."""
        self.state = ClimateState()
        self.timer_state = None
        self.defrost_state = None
        self.compressor_check_state = CompressorCheckState()
        self._compressor_on = self._protect_compressor_at_start

    def twin(self) -> Self:
        """An independent copy with the same settings and memory.

        The comparison with a Pi-Ager recording (step 2.12) tries slightly different
        readings with it, without touching the control itself. Events are not copied.
        """
        twin = copy.copy(self)
        twin.state = replace(self.state)
        twin.timer_state = self.timer_state.copy() if self.timer_state is not None else None
        twin.defrost_state = replace(self.defrost_state) if self.defrost_state else None
        twin.compressor_check_state = self.compressor_check_state.copy()
        twin._events = []
        return twin

    @property
    def defrosting(self) -> bool:
        """The cabinet defrosts right now."""
        return self.defrost_state is not None and self.defrost_state.defrosting

    @property
    def setpoints(self) -> tuple[float, float] | None:
        """Temperature and humidity setpoints; ``None`` without climate settings."""
        if self.settings is None:
            return None
        return self.settings.setpoint_temperature, self.settings.setpoint_humidity

    def humidity_setpoint(self) -> tuple[int, float] | None:
        """Mode and humidity setpoint, for the humidifier check of the monitor."""
        if self.settings is None:
            return None
        return int(self.settings.mode), self.settings.setpoint_humidity

    def take_events(self) -> list[ControlEvent]:
        events, self._events = self._events, []
        return events

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        p = self.parameters
        if p is None:
            return dict.fromkeys(Relay, False)
        if status.climate is None:
            return {}
        clock = self._clock()
        now = whole_seconds(clock)
        self._protect_compressor(p, status.relays[Relay.COOLING], now)
        relays = dict(status.relays)
        defrosting = self._defrost_check(p, status.climate, now)
        if defrosting:
            relays[Relay.COOLING] = False
            relays[Relay.HEATING] = True
            relays[Relay.CIRCULATION_FAN] = self.defrost_parameters.circulation
        decision = control_step(
            p,
            self.state,
            status.climate,
            status.climate_external,
            relays,
            now,
            defrosting=defrosting,
        )
        self._add_timers(decision, now, defrosting)
        assert self.defrost_state is not None
        defrost_timer(self.defrost_parameters, self.defrost_state, now)
        # Pi-Ager repeats the compressor alarms with time.time(), not in whole seconds
        self._check_compressor(decision[Relay.COOLING], status.compressor_current, clock)
        self._compressor_on = decision[Relay.COOLING]
        return decision

    def _protect_compressor(self, p: ClimateParameters, cooling: bool, now: float) -> None:
        """Start the switch-on delay if the compressor went off without the control."""
        if self._compressor_on and not cooling and p.compressor_delay_s:
            self.state.compressor_delay_running = True
            self.state.compressor_delay_start = now

    def _defrost_check(self, p: ClimateParameters, climate: ClimateReading, now: float) -> bool:
        if self.defrost_state is None:
            self.defrost_state = DefrostState.start(self.defrost_parameters, now)
        temperature = round(climate.temperature, 2)  # as Pi-Ager's sensor_temperature
        event = defrost_check(
            self.defrost_parameters, self.defrost_state, p.setpoint_temperature, temperature
        )
        if event is DefrostEvent.STARTED:
            until = p.setpoint_temperature + self.defrost_parameters.temperature_offset
            self._events.append(
                ControlEvent(
                    event,
                    "info",
                    f"Abtauen bis {_decimal(until, 1)} °C",
                    {"temperature": temperature, "until": until},
                )
            )
        elif event is DefrostEvent.STOPPED:
            self._events.append(
                ControlEvent(
                    event,
                    "info",
                    f"Abtauen beendet bei {_decimal(temperature, 1)} °C",
                    {"temperature": temperature},
                )
            )
        return self.defrost_state.defrosting

    def _add_timers(self, decision: dict[Relay, bool], now: float, defrosting: bool) -> None:
        if self.timer_parameters is None:
            decision[Relay.LIGHT] = False
            decision[Relay.UV] = False
            return
        if self.timer_state is None:
            self.timer_state = TimerState.start(self.timer_parameters, now)
        timers = timer_step(
            self.timer_parameters, self.timer_state, now, whole_seconds(self._wall_clock())
        )
        decision[Relay.EXHAUST_FAN] = decision[Relay.EXHAUST_FAN] or timers[Relay.EXHAUST_FAN]
        if not defrosting:  # defrosting decides the circulation fan alone
            decision[Relay.CIRCULATION_FAN] = (
                decision[Relay.CIRCULATION_FAN] or timers[Relay.CIRCULATION_FAN]
            )
        decision[Relay.UV] = timers[Relay.UV]
        decision[Relay.LIGHT] = timers[Relay.LIGHT]

    def _check_compressor(self, cooling: bool, current: float | None, now: float) -> None:
        p = self.compressor_check_parameters
        failure = compressor_check(p, self.compressor_check_state, cooling, current, now)
        if failure is None or current is None:
            return
        if failure is CompressorFailure.NOT_RUNNING:
            message = (
                f"Kühlung seit drei Durchläufen ein, aber nur {_decimal(current, 2)} A: "
                "der Kompressor läuft nicht"
            )
        else:
            message = (
                f"Kühlung seit drei Durchläufen aus, aber {_decimal(current, 2)} A: "
                "der Kompressor läuft weiter"
            )
        self._events.append(
            ControlEvent(
                failure, "alarm", message, {"current": current, "threshold": p.threshold_a}
            )
        )
