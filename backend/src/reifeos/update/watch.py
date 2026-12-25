# SPDX-License-Identifier: GPL-3.0-only
"""What the service knows about updates (step 5.2).

Once a day (:data:`CHECK_INTERVAL_S`, the first time :data:`FIRST_CHECK_S` after the
start) it asks GitHub for the newest release; a newer one is an event
(``update_available``), once per version. Installing it is up to a person.

While an update runs, the service follows its status file, and reports how it ended
as an event: ``update_finished``, ``update_failed`` or ``update_rolled_back``. That is
the new version after a successful update, the old one after a way back, once per update.
"""

import asyncio
import contextlib
import logging
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, Final, Protocol

from reifeos import __version__
from reifeos.config import UpdateSettings
from reifeos.db import Database
from reifeos.db import settings as settings_store
from reifeos.update.changelog import CHANGELOG_EN, between
from reifeos.update.layout import Layout
from reifeos.update.releases import Release, ReleaseError, Releases
from reifeos.update.status import STATUS_FILE, Stage, UpdateStatus, read_status
from reifeos.update.system import DEMO_PROBLEM
from reifeos.update.versions import is_newer, is_version

logger = logging.getLogger(__name__)

FIRST_CHECK_S: Final = 600.0
CHECK_INTERVAL_S: Final = 86_400.0
POLL_S: Final = 5.0
"""How often the status file is read while an update runs."""
STALE_S: Final = 2 * 3600.0
"""An update whose status has not changed for this long is no longer running."""
FOLLOW_S: Final = 60.0
"""After a start, the status file is read this long even before the update writes it."""
ANNOUNCED_KEY: Final = "update_announced"
REPORTED_KEY: Final = "update_reported"
FINAL_EVENTS: Final = {
    Stage.DONE: ("update_finished", "info"),
    Stage.FAILED: ("update_failed", "warning"),
    Stage.ROLLED_BACK: ("update_rolled_back", "warning"),
}


class Events(Protocol):
    async def emit(
        self, kind: str, severity: Any, message: str = "", data: dict[str, Any] | None = None
    ) -> None: ...


def self_update_problem(layout: Layout, prefix: Path) -> str:
    """Why this installation cannot update itself, ``""`` if it can."""
    own = layout.version_of(prefix)
    if own is None:
        return (
            "ReifeOS läuft nicht aus einer installierten Version unter "
            f"{layout.versions} (auf dem PC oder vor 0.8.0 installiert)"
        )
    if own != layout.current_version():
        return f"{layout.current_link} zeigt nicht auf die laufende Version {own}"
    return ""


class UpdateWatch:
    def __init__(
        self,
        db: Database,
        events: Events,
        settings: UpdateSettings,
        *,
        version: str = __version__,
        status_file: Path = STATUS_FILE,
        releases: Releases | None = None,
        layout: Layout | None = None,
        prefix: Path | None = None,
        clock: Callable[[], float] = time.time,
        first_check_s: float = FIRST_CHECK_S,
        interval_s: float = CHECK_INTERVAL_S,
        poll_s: float = POLL_S,
        demo: bool = False,
    ) -> None:
        self.db = db
        self.events = events
        self.settings = settings
        self.version = version
        self.status_file = status_file
        self.releases = releases
        self.layout = layout or Layout()
        self.prefix = prefix or Path(sys.prefix)
        self.clock = clock
        self.first_check_s = first_check_s
        self.interval_s = interval_s
        self.poll_s = poll_s
        self.demo = demo
        self.latest: Release | None = None
        self.checked_at: int | None = None
        self.check_error = ""
        self._wake = asyncio.Event()
        self._follow_until = 0.0
        self._before: UpdateStatus | None = None

    def problem(self) -> str:
        """Why no update can be installed here, ``""`` if one can."""
        if self.demo:
            return DEMO_PROBLEM
        return self_update_problem(self.layout, self.prefix)

    async def last(self) -> UpdateStatus | None:
        """How the last update went (or how far the running one is)."""
        return await asyncio.to_thread(read_status, self.status_file)

    def running(self, status: UpdateStatus | None) -> bool:
        """Whether an update runs: its status says so, or it was started here a moment
        ago and has not written its own status yet."""
        if self.waiting(status):
            return True
        return (
            status is not None
            and not status.stage.final
            and self.clock() - status.updated_at < STALE_S
        )

    async def is_running(self) -> bool:
        return self.running(await self.last())

    def waiting(self, status: UpdateStatus | None) -> bool:
        """Started here a moment ago, and *status* is still the one from before the start
        (the update needs a few seconds before it writes its own)."""
        return self.clock() < self._follow_until and status == self._before

    def started(self, before: UpdateStatus | None) -> None:
        """An update was just started: follow it from now on. *before* is the status from
        before the start, e.g. of the last update; until the new one replaces it, the
        update counts as running."""
        self._follow_until = self.clock() + FOLLOW_S
        self._before = before
        self._wake.set()

    async def check(self) -> Release | None:
        """Ask GitHub for the newest version; ``None`` if that did not work
        (:attr:`check_error` says why)."""
        try:
            releases = self.releases or Releases(self.settings.repository)
            release = await asyncio.to_thread(releases.latest)
        except ReleaseError as exc:
            self.check_error = str(exc)
            self.checked_at = int(self.clock())
            logger.info("Looking for a new version: %s", exc)
            return None
        if is_newer(release.version, self.version):
            release = await asyncio.to_thread(self._with_all_changes, releases, release)
        self.latest = release
        self.check_error = ""
        self.checked_at = int(self.clock())
        if is_newer(release.version, self.version) and release.asset is not None:
            await self._announce(release)
        return release

    def _with_all_changes(self, releases: Releases, release: Release) -> Release:
        """``release`` with everything that is new since the version that runs, also from
        versions in between and those without a release. Without the changelog, the text of
        the release has to do."""
        if not is_version(self.version):  # a checkout: nobody knows since when
            return release
        try:
            changelog = releases.changelog(release.version)
        except ReleaseError as exc:
            logger.warning("Only the text of release %s is shown: %s", release.version, exc)
            return release
        notes = between(changelog, self.version, release.version)
        if not notes:
            return release
        try:
            english = releases.changelog(release.version, CHANGELOG_EN)
        except ReleaseError as exc:
            logger.warning("No English notes for %s: %s", release.version, exc)
            english = ""
        return replace(
            release,
            notes=notes,
            notes_since=self.version,
            notes_en=between(english, self.version, release.version),
        )

    async def _announce(self, release: Release) -> None:
        announced = await self.db.read(lambda conn: settings_store.get(conn, ANNOUNCED_KEY))
        if announced == release.version:
            return
        await self.db.write(
            lambda conn: settings_store.save(conn, {ANNOUNCED_KEY: release.version})
        )
        await self.events.emit(
            "update_available",
            "info",
            f"ReifeOS {release.version} ist erschienen (läuft: {self.version}).",
            {"version": release.version},
        )

    async def _report(self, status: UpdateStatus) -> None:
        kind = FINAL_EVENTS.get(status.stage)
        if kind is None:
            return
        reported = await self.db.read(lambda conn: settings_store.get(conn, REPORTED_KEY))
        if reported == status.started_at:
            return
        await self.db.write(
            lambda conn: settings_store.save(conn, {REPORTED_KEY: status.started_at})
        )
        await self.events.emit(
            kind[0],
            kind[1],
            status.message,
            {"from": status.from_version, "to": status.to_version},
        )

    async def run(self) -> None:
        next_check = self.clock() + self.first_check_s if self.settings.check else None
        while True:
            self._wake.clear()
            status = await self.last()
            if status is not None:
                await self._report(status)
            if self.running(status) or self.clock() < self._follow_until:
                wait = self.poll_s
            elif next_check is not None and self.clock() >= next_check:
                await self.check()
                next_check = self.clock() + self.interval_s
                continue
            elif next_check is not None:
                wait = next_check - self.clock()
            else:
                wait = self.interval_s
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=wait)
