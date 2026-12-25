# SPDX-License-Identifier: GPL-3.0-only
"""Which role an endpoint needs (0.6.0): the one place that says who may do what.

A viewer watches, a user also operates the cabinet, an admin may do everything
(:class:`reifeos.db.users.Role`). The check runs before every endpoint behind the login
(:func:`reifeos.api.auth.require_role`). An endpoint that is not listed here is for admins
only, so a new one is never open by accident.

The WebSocket ``/api/live`` only sends what a viewer may see, so it needs a session of any
role (:mod:`reifeos.api.live`). The display at the cabinet has no login and is not affected.
"""

from typing import Final

from reifeos.db.users import Role

type Endpoint = tuple[str, str]
"""The method and the path as in the route, with its ``{parameters}``."""

VIEWER: Final[frozenset[Endpoint]] = frozenset(
    {
        # the cabinet, its history and the programs, to look at
        ("GET", "/api/status"),
        ("GET", "/api/live/view"),
        ("GET", "/api/settings"),
        ("GET", "/api/calibrations"),
        ("GET", "/api/calibrations/probe-types"),
        ("GET", "/api/weight-goals"),
        ("GET", "/api/weight-goals/{number}/start"),
        ("GET", "/api/programs"),
        ("GET", "/api/programs/{program_id}"),
        ("GET", "/api/program-run"),
        ("GET", "/api/program-runs"),
        ("GET", "/api/program-runs/{run_id}/report"),
        ("GET", "/api/history/measurements"),
        ("GET", "/api/history/relays"),
        ("GET", "/api/events"),
        ("GET", "/api/events/export"),
        ("GET", "/api/camera"),
        ("GET", "/api/timelapses"),
        ("GET", "/api/timelapses/{timelapse_id}/pictures"),
        ("GET", "/api/timelapses/{timelapse_id}/pictures/{number}"),
        ("GET", "/api/system"),
        # one's own login
        ("POST", "/api/auth/logout"),
        ("PUT", "/api/auth/password"),
        # The service worker of a phone renews its push address by itself, whoever is logged
        # in there. Its id comes from the old address, which only that browser knows.
        ("PUT", "/api/notifications/webpush/devices/{device_id}"),
    }
)
USER: Final[frozenset[Endpoint]] = frozenset(
    {
        ("PUT", "/api/control"),
        ("PUT", "/api/control/light"),
        ("PATCH", "/api/settings"),  # but not ADMIN_SETTINGS
        ("POST", "/api/programs"),
        ("PUT", "/api/programs/{program_id}"),
        ("DELETE", "/api/programs/{program_id}"),
        ("POST", "/api/program-run"),
        ("DELETE", "/api/program-run"),
        ("POST", "/api/calibrations/scales/{number}/tare"),
        ("PUT", "/api/weight-goals/{number}"),
        ("DELETE", "/api/weight-goals/{number}"),
        ("POST", "/api/events/{event_id}/acknowledge"),
        ("POST", "/api/events/acknowledge"),
        ("PUT", "/api/timelapses/settings"),
        ("POST", "/api/timelapses"),
        ("POST", "/api/timelapses/{timelapse_id}/stop"),
        ("DELETE", "/api/timelapses/{timelapse_id}"),
    }
)
ADMIN_SETTINGS: Final = frozenset({"mithermometer", "switch", "buzzer", "notifications", "system"})
"""The parts of ``PATCH /api/settings`` that belong to the hardware and the notifications."""

REFUSED: Final = {
    Role.USER: "Das dürfen nur Benutzer mit der Rolle User oder Admin.",
    Role.ADMIN: "Das darf nur ein Admin.",
}


def needed_role(method: str, path: str) -> Role:
    """The lowest role that may use an endpoint."""
    if (method, path) in VIEWER:
        return Role.VIEWER
    if (method, path) in USER:
        return Role.USER
    return Role.ADMIN
