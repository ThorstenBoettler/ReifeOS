# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei var/sudowebscript.sh (set_time_date, reboot, shutdown).
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""Clock, time zone, restart and power off (step 3.5).

The Zero 2 W has no battery-backed clock: without internet (in the hotspot, say) it
starts with the time it had when it went off. Then the clock can be set from the
browser, as in Pi-Ager. Differences: ReifeOS refuses while the clock is set from the
internet (a browser with a wrong clock would only move it away), and NTP stays switched
on afterwards, so the internet corrects it as soon as there is one (Pi-Ager restarted
timesyncd for that). The time zone can be set too, which Pi-Ager left to raspi-config.

Restart and power off answer first and go two seconds later (Pi-Ager: four), so the
browser still gets the answer; systemd then stops the service properly.
"""

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from reifeos.helper import checks
from reifeos.helper.base import Completed, Outcome, Runner, run_program
from reifeos.helper.protocol import HelperError, Kind

logger = logging.getLogger(__name__)

POWER_DELAY_S: Final = 2.0


class Clock:
    """The clock and power actions of the helper."""

    def __init__(
        self,
        run: Runner = run_program,
        *,
        zoneinfo_dir: Path = checks.ZONEINFO_DIR,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.run = run
        self.zoneinfo_dir = zoneinfo_dir
        self.clock = clock
        self.sleep = sleep

    def _timedatectl(self, *args: str) -> Completed:
        return self.run(["timedatectl", *args], 30.0)

    def _checked(self, *args: str) -> str:
        done = self._timedatectl(*args)
        if not done.ok:
            raise HelperError(f"timedatectl meldet: {done.reason()}")
        return done.stdout

    def _show(self) -> dict[str, str]:
        values = {}
        for line in self._checked("show").splitlines():
            key, _, value = line.partition("=")
            values[key] = value
        return values

    def status(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        values = self._show()
        return Outcome(
            {
                "time": int(self.clock()),
                "timezone": values.get("Timezone", ""),
                "ntp": values.get("NTP") == "yes",
                "synchronized": values.get("NTPSynchronized") == "yes",
            }
        )

    def set_time(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        timestamp = checks.timestamp(args.get("time"))
        values = self._show()
        if values.get("NTPSynchronized") == "yes":
            raise HelperError("Die Uhr wird schon über das Internet gestellt (NTP).", Kind.CONFLICT)
        ntp = values.get("NTP") == "yes"
        if ntp:  # timedatectl refuses set-time while NTP is on
            self._checked("set-ntp", "false")
        try:
            self._checked("set-time", f"@{timestamp}")
        finally:
            if ntp:
                done = self._timedatectl("set-ntp", "true")
                if not done.ok:
                    logger.warning("Could not switch NTP on again: %s", done.reason())
        logger.info("Clock set, moved by %+.0f s", timestamp - self.clock())
        return Outcome({"time": timestamp})

    def set_zone(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        zone = checks.zone(args.get("zone"), self.zoneinfo_dir)
        self._checked("set-timezone", zone)
        logger.info("Time zone set to %s", zone)
        return Outcome({"timezone": zone})

    def _power(self, command: str) -> Outcome:
        def go() -> None:
            self.sleep(POWER_DELAY_S)
            logger.info("systemctl %s", command)
            done = self.run(["systemctl", command], 30.0)
            if not done.ok:
                logger.error("systemctl %s failed: %s", command, done.reason())

        return Outcome({"in_s": POWER_DELAY_S}, go)

    def reboot(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        return self._power("reboot")

    def poweroff(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        return self._power("poweroff")
