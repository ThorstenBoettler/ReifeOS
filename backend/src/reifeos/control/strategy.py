# SPDX-License-Identifier: GPL-3.0-only
"""The control strategy the core runs: Pi-Ager's climate control (step 2.3)."""

import logging
import time
from collections.abc import Callable, Mapping

from reifeos.control.climate import ClimateParameters, ClimateState, control_step
from reifeos.control.settings import ClimateSettings
from reifeos.core import CabinetStatus
from reifeos.hardware import Relay

logger = logging.getLogger(__name__)


class ClimateStrategy:
    """Switches the relays from the climate settings.

    Without settings everything stays off. If a single reading of the climate sensor
    fails, the relays stay as they are until it answers again; if it keeps failing the
    core puts the cabinet into the safe state. Light and UV light stay off until their
    timers arrive in step 2.4.
    """

    def __init__(
        self,
        settings: ClimateSettings | None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self.state = ClimateState()
        self.settings: ClimateSettings | None = None
        self.parameters: ClimateParameters | None = None
        self.apply(settings)

    def apply(self, settings: ClimateSettings | None) -> None:
        """Use new settings from the next decision on; the control keeps its memory."""
        self.settings = settings
        self.parameters = settings.parameters() if settings is not None else None

    def decide(self, status: CabinetStatus) -> Mapping[Relay, bool]:
        if self.parameters is None:
            return dict.fromkeys(Relay, False)
        if status.climate is None:
            return {}
        decision = control_step(
            self.parameters,
            self.state,
            status.climate,
            status.climate_external,
            status.relays,
            self._clock(),
        )
        decision[Relay.LIGHT] = False
        decision[Relay.UV] = False
        return decision
