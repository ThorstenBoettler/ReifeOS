# SPDX-License-Identifier: GPL-3.0-only
"""The hotspot for a Pi without network (step 5.1).

A Pi fresh from the SD card image knows no WLAN. After :data:`FIRST_START_S` without
network, and as long as no password is set in ReifeOS, it opens the hotspot
"ReifeOS-Einrichtung" without password: a phone that joins it lands in the setup
assistant (password, emergency hotspot, WLAN). Once ReifeOS has a password, the open
hotspot does not start again; one that already runs stays until the Pi is in a WLAN or
restarts, so the assistant can finish. Then the hotspot set up in ReifeOS (with its
password) is the emergency way in, after :data:`EMERGENCY_S` without network; without one
set up, the Pi just keeps waiting for its WLAN.

The WLAN may only be gone for a while (the router restarts slower than the Pi after a
power cut). So while a hotspot runs with nobody in it for :data:`RETRY_S`, and the Pi
knows a WLAN, the helper leaves the hotspot and tries the WLANs in reach
(``wifi.retry``). If none comes within :data:`TRY_WLAN_S`, the hotspot comes back. This
also ends a hotspot started in the browser once nobody uses it any more.

Network means a WLAN (not the Pi's own hotspot) or a cable. Everything that needs root
the system helper does; this only decides when.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Final, Protocol

from reifeos.helper.protocol import HelperError

logger = logging.getLogger(__name__)

FIRST_START_S: Final = 90.0
"""Time for NetworkManager to bring up a WLAN set up with Raspberry Pi Imager."""
EMERGENCY_S: Final = 600.0
RETRY_S: Final = 300.0
TRY_WLAN_S: Final = 120.0
"""The helper searches (a few seconds) and waits up to 45 s for each known WLAN."""
POLL_S: Final = 15.0


class Helper(Protocol):
    async def call(self, action: str, args: dict[str, Any] | None = None) -> Any: ...


class Events(Protocol):
    async def emit(self, kind: str, severity: Any, message: str = "") -> None: ...


def online(status: dict[str, Any]) -> bool:
    """In a WLAN (not the hotspot) or on a cable."""
    wifi = status.get("wifi")
    hotspot = status.get("hotspot") or {}
    in_wifi = wifi is not None and wifi.get("state") == "connected" and not hotspot.get("active")
    cable = any(
        str(port.get("state", "")).startswith("connected") for port in status.get("ethernet", [])
    )
    return in_wifi or cable


class NetworkWatch:
    def __init__(
        self,
        helper: Helper,
        set_up: Callable[[], Awaitable[bool]],
        events: Events,
        *,
        port: int = 8080,
        clock: Callable[[], float] = time.monotonic,
        poll_s: float = POLL_S,
        first_start_s: float = FIRST_START_S,
        emergency_s: float = EMERGENCY_S,
        retry_s: float = RETRY_S,
        try_wlan_s: float = TRY_WLAN_S,
    ) -> None:
        self.helper = helper
        self.set_up = set_up
        self.events = events
        self.port = port
        self.clock = clock
        self.poll_s = poll_s
        self.first_start_s = first_start_s
        self.emergency_s = emergency_s
        self.retry_s = retry_s
        self.try_wlan_s = try_wlan_s
        self._offline_since: float | None = None
        self._empty_since: float | None = None
        self._trying_since: float | None = None
        self._left_open = False
        """The hotspot left for ``wifi.retry`` was the open one."""
        self._problem = ""

    async def run(self) -> None:
        while True:
            try:
                await self.check()
                self._problem = ""
            except HelperError as exc:
                if str(exc) != self._problem:  # once, not every few seconds
                    logger.warning("Network watch: %s", exc)
                    self._problem = str(exc)
            await asyncio.sleep(self.poll_s)

    async def check(self) -> None:
        now = self.clock()
        status = await self.helper.call("network.status")
        if status.get("wifi") is None:
            return  # no WLAN, so no hotspot either
        hotspot = status["hotspot"]
        if online(status):
            if self._trying_since is not None:
                logger.info("Back in a network after the hotspot")
            self._offline_since = self._empty_since = self._trying_since = None
            return
        if hotspot["active"]:
            self._offline_since = self._trying_since = None
            await self._hotspot_running(status, now)
            return
        self._empty_since = None
        if self._trying_since is not None:
            if now - self._trying_since < self.try_wlan_s:
                return
            self._trying_since = None
            due = True  # the WLAN did not come: back to the hotspot at once
        else:
            if self._offline_since is None:
                self._offline_since = now
            due = False
        # after a failed retry the open hotspot comes back while there is no other way in
        if not await self.set_up() or (due and self._left_open and not hotspot["configured"]):
            open_, wait = True, self.first_start_s
        elif hotspot["configured"]:
            open_, wait = False, self.emergency_s
        else:
            return
        since = self._offline_since
        if due or (since is not None and now - since >= wait):
            await self._start(open_)

    async def _hotspot_running(self, status: dict[str, Any], now: float) -> None:
        if status["hotspot"].get("clients") != 0:
            self._empty_since = None  # somebody is in it (or iw cannot tell)
            return
        if self._empty_since is None:
            self._empty_since = now
        if not status.get("saved") or now - self._empty_since < self.retry_s:
            return
        self._empty_since = None
        self._trying_since = now
        self._left_open = bool(status["hotspot"].get("open"))
        logger.info("Nobody in the hotspot: trying the known WLANs again")
        await self.helper.call("wifi.retry")

    async def _start(self, open_: bool) -> None:
        result = await self.helper.call("hotspot.fallback", {"open": open_})
        self._offline_since = None
        if not result.get("switching"):
            return
        url = f"http://{result.get('address', '10.42.0.1')}:{self.port}"
        if open_:
            message = (
                f"Kein Netz: Einrichtungs-Hotspot „{result.get('ssid')}“ ohne Passwort "
                f"gestartet, ReifeOS unter {url}."
            )
        else:
            minutes = round(self.emergency_s / 60)
            message = (
                f"Seit {minutes} Minuten kein Netz: Hotspot „{result.get('ssid')}“ gestartet, "
                f"ReifeOS unter {url}."
            )
        await self.events.emit("network_changed", "warning", message)
