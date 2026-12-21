# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/pi_ager_cl_switch_control.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""The manual switch turns the light on and the UV light off (step 2.7).

In Pi-Ager a thread looks at the switch every 0.4 s and writes the light and UV relays:
what the main loop asks for, unless the switch says otherwise
(``cl_switch_control_thread``). With ``switch_control_light`` 1 the light is on while
the switch is open, with 2 while it is closed; with ``switch_control_uv_light`` 1 the
UV light is off while the switch is open, with 2 while it is closed. A door contact
thus switches the light on and the UV light off when the door opens.

ReifeOS does the same with :class:`SwitchRule`: the core applies it to every decision
of the control and again as soon as the switch changes (its inputs task looks every
0.4 s as well). The control itself does not know about the switch, as in Pi-Ager.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from reifeos.hardware import InputReading, Relay


class SwitchAction(StrEnum):
    """When the switch acts on a light (Pi-Ager 0, 1, 2)."""

    NONE = "none"
    OPEN = "open"
    """While the switch is open."""
    CLOSED = "closed"
    """While the switch is closed."""


@dataclass(frozen=True, slots=True)
class SwitchRule:
    light: SwitchAction = SwitchAction.NONE
    """When the switch turns the light on."""
    uv: SwitchAction = SwitchAction.NONE
    """When the switch turns the UV light off."""

    def outputs(
        self, desired: Mapping[Relay, bool], inputs: InputReading | None
    ) -> dict[Relay, bool]:
        """The relays to switch: ``desired`` with light and UV light as the switch says."""
        result = dict(desired)
        if inputs is None:  # not read yet
            return result
        if _acts(self.light, inputs.switch_closed) and Relay.LIGHT in result:
            result[Relay.LIGHT] = True
        if _acts(self.uv, inputs.switch_closed) and Relay.UV in result:
            result[Relay.UV] = False
        return result


def _acts(action: SwitchAction, closed: bool) -> bool:
    match action:
        case SwitchAction.OPEN:
            return not closed
        case SwitchAction.CLOSED:
            return closed
    return False
