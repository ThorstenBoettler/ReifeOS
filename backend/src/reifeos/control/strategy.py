# SPDX-License-Identifier: GPL-3.0-only
"""The control strategy the core runs: Pi-Ager's climate control and timers."""

import logging
import time
from collections.abc import Callable, Mapping

from reifeos.control.climate import ClimateParameters, ClimateState, control_step
from reifeos.control.settings import ClimateSettings, TimerSettings
from reifeos.control.timers import TimerParameters, TimerState, timer_step
from reifeos.core import CabinetStatus
from reifeos.hardware import Relay

logger = logging.getLogger(__name__)


class ClimateStrategy:
    """Switches the relays from the climate and timer settings, like Pi-Ager's main loop.

    Without climate settings everything stays off. Without timer settings the fans run
    only when the climate control needs them, and light and UV light stay off. If a
    single reading of the climate sensor fails, the relays (timers included, as in
    Pi-Ager) stay as they are until it answers again; if it keeps failing the core puts
    the cabinet into the safe state.

    ``clock`` measures the intervals (monotonic, or the simulated time), ``wall_clock``
    gives the unix time for the timers that switch at a time of day.
    """

    def __init__(
        self,
        settings: ClimateSettings | None,
        timers: TimerSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self._clock = clock
        self._wall_clock = wall_clock
        self.state = ClimateState()
        self.timer_state: TimerState | None = None
        self.settings: ClimateSettings | None = None
        self.parameters: ClimateParameters | None = None
        self.timers: TimerSettings | None = None
        self.timer_parameters: TimerParameters | None = None
        self.apply(settings, timers)

    def apply(self, settings: ClimateSettings | None, timers: TimerSettings | None = None) -> None:
        """Use new settings from the next decision on; the control keeps its memory.

        Changed timer settings restart that timer, as in Pi-Ager.
        """
        self.settings = settings
        self.parameters = settings.parameters() if settings is not None else None
        self.timers = timers
        self.timer_parameters = timers.parameters() if timers is not None else None

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        if self.parameters is None:
            return dict.fromkeys(Relay, False)
        if status.climate is None:
            return {}
        now = self._clock()
        decision = control_step(
            self.parameters,
            self.state,
            status.climate,
            status.climate_external,
            status.relays,
            now,
        )
        if self.timer_parameters is None:
            decision[Relay.LIGHT] = False
            decision[Relay.UV] = False
            return decision
        if self.timer_state is None:
            self.timer_state = TimerState.start(self.timer_parameters, now)
        timers = timer_step(self.timer_parameters, self.timer_state, now, self._wall_clock())
        for fan in (Relay.CIRCULATION_FAN, Relay.EXHAUST_FAN):
            decision[fan] = decision[fan] or timers[fan]
        decision[Relay.UV] = timers[Relay.UV]
        decision[Relay.LIGHT] = timers[Relay.LIGHT]
        return decision
