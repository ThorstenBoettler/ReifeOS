# SPDX-License-Identifier: GPL-3.0-only
"""The part of the running service: fetching a backup, checking it, starting the job (0.17.0).

A backup comes from the share of :mod:`reifeos.backup`, through the system helper, or from
the browser as a file. Either way it goes straight to the SD card, is unpacked and checked
there (:mod:`.archive`, :mod:`.staged`) and waits in ``restore/ready/`` until a person has
seen what is in it and starts the change, or discards it. All of that runs in the background
beside the control, and asking for :meth:`Restore.state` shows how far it is: a proxy would
not wait for the answer to one long request.

The change itself is the job (:mod:`.job`). It stops this service, so it runs elsewhere, and
the service that comes up afterwards, with the new data or with those from before, reports
how it went: ``restore_finished``, ``restore_failed`` or ``restore_rolled_back``.
"""

import asyncio
import contextlib
import errno
import logging
import os
import shutil
import time
from collections.abc import AsyncIterable, Callable, Coroutine
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, Literal, Protocol

from reifeos import __version__
from reifeos.backup import Backup, BackupError
from reifeos.config import DEFAULT_CONFIG_PATH
from reifeos.db import Database
from reifeos.db import settings as settings_store
from reifeos.helper.backup import CARD_FULL
from reifeos.helper.client import HelperClient
from reifeos.helper.protocol import HelperError
from reifeos.restore.archive import (
    Manifest,
    NoSpaceError,
    RestoreError,
    need_space,
    unpack,
)
from reifeos.restore.folder import RestoreFolder
from reifeos.restore.job import made
from reifeos.restore.staged import Contents, check
from reifeos.restore.status import (
    RESTORE_REPORTED_KEY,
    RESTORE_STATUS_FILE,
    RestoreStage,
    RestoreStatus,
    read_status,
)

logger = logging.getLogger(__name__)

type Source = Literal["nas", "upload"]

LIST_TIMEOUT_S: Final = 50.0
"""Shorter than a proxy waits for an answer."""
FETCH_TIMEOUT_S: Final = 3600.0
"""As long as storing one may take."""
POLL_S: Final = 2.0
"""How often the status file is read while the job runs."""
STALE_S: Final = 900.0
"""A job whose status has not changed for this long is gone (the power went, say)."""
FOLLOW_S: Final = 60.0
"""After the start, the job counts as running this long even before it writes its status."""
FINAL_EVENTS: Final = {
    RestoreStage.DONE: ("restore_finished", "info"),
    RestoreStage.FAILED: ("restore_failed", "warning"),
    RestoreStage.ROLLED_BACK: ("restore_rolled_back", "warning"),
}


class RestoreBusyError(RestoreError):
    """Not now: something else is going on."""


class Events(Protocol):
    async def emit(
        self, kind: str, severity: Any, message: str = "", data: dict[str, Any] | None = None
    ) -> None: ...


class Phase(StrEnum):
    IDLE = "idle"
    LOADING = "loading"
    CHECKING = "checking"
    READY = "ready"


@dataclass(slots=True)
class Staged:
    """The backup that is on its way or ready."""

    source: Source
    file: str
    total: int | None = None
    """Its size in bytes; ``None``: not known."""
    received: int = 0
    manifest: Manifest | None = None
    contents: Contents | None = None


@dataclass(frozen=True, slots=True)
class NasFile:
    name: str
    bytes: int
    at: int
    auto: bool


@dataclass(slots=True)
class State:
    phase: Phase
    staged: Staged | None
    problem: str
    """Why the last one could not be used; empty if it could."""
    running: bool
    """The job runs, ``last`` says how far it is."""
    last: RestoreStatus | None = field(default=None)


def _on_the_card(exc: OSError) -> RestoreError:
    if exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return NoSpaceError(CARD_FULL)
    return RestoreError(f"Schreiben auf die SD-Karte ging nicht: {exc.strerror}")


class Restore:
    def __init__(
        self,
        db: Database,
        data_dir: Path,
        backup: Backup,
        helper: HelperClient,
        events: Events,
        *,
        config_file: Path | None,
        update_running: Callable[[], Coroutine[Any, Any, bool]] | None = None,
        version: str = __version__,
        status_file: Path = RESTORE_STATUS_FILE,
        installed_config: Path = DEFAULT_CONFIG_PATH,
        clock: Callable[[], float] = time.time,
        poll_s: float = POLL_S,
    ) -> None:
        self.db = db
        self.folder = RestoreFolder(data_dir)
        self.backup = backup
        self.helper = helper
        self.events = events
        self.config_file = config_file
        self.update_running = update_running
        self.version = version
        self.status_file = status_file
        self.installed_config = installed_config
        self.clock = clock
        self.poll_s = poll_s
        self.phase = Phase.IDLE
        self.staged: Staged | None = None
        self.problem = ""
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._follow_until = 0.0
        self._before: RestoreStatus | None = None

    # --- what the browser sees --------------------------------------------------------

    async def last(self) -> RestoreStatus | None:
        return await asyncio.to_thread(read_status, self.status_file)

    def _waiting(self, status: RestoreStatus | None) -> bool:
        """Started a moment ago, and ``status`` is still the one from before the start."""
        return self.clock() < self._follow_until and status == self._before

    def running(self, status: RestoreStatus | None) -> bool:
        if self._waiting(status):
            return True
        return (
            status is not None
            and not status.stage.final
            and self.clock() - status.updated_at < STALE_S
        )

    async def state(self) -> State:
        status = await self.last()
        running = self.running(status)
        staged = self.staged
        if self.phase is Phase.LOADING and staged is not None and staged.source == "nas":
            with contextlib.suppress(OSError):  # the helper writes it
                info = await asyncio.to_thread(self.folder.incoming.stat)
                staged.received = info.st_size
        # an unfinished one that nothing runs any more has nothing to tell
        hidden = self._waiting(status) or (
            status is not None and not running and not status.stage.final
        )
        return State(self.phase, self.staged, self.problem, running, None if hidden else status)

    def impossible(self) -> str:
        """Why no backup can be put in place here, ``""`` if one can."""
        file = self.config_file
        if file is None or file.resolve() != self.installed_config.resolve():
            return (
                "Einspielen geht nur auf einem Pi, auf dem ReifeOS installiert ist (mit "
                f"{self.installed_config})."
            )
        return ""

    # --- getting one ------------------------------------------------------------------

    async def files(self) -> list[NasFile]:
        """The backups on the share, the newest first; :class:`BackupError` or
        :class:`HelperError` if it cannot be read."""
        if self.backup.running:
            raise BackupError("Es läuft gerade ein Backup, die Liste kommt erst danach.")
        args = self.backup.share_args(*await self.backup.ready())
        answer = await self.helper.call("backup.list", args, timeout_s=LIST_TIMEOUT_S)
        return [
            NasFile(str(file["name"]), int(file["bytes"]), int(file["at"]), bool(file["auto"]))
            for file in answer["files"]
        ]

    async def _begin(self, source: Source, file: str, total: int | None) -> None:
        if self.phase in {Phase.LOADING, Phase.CHECKING}:
            raise RestoreBusyError("Es wird schon ein Backup geladen.")
        if self.running(await self.last()):
            raise RestoreBusyError("Es wird gerade ein Backup eingespielt.")
        self.phase = Phase.LOADING
        self.staged = Staged(source, file, total)
        self.problem = ""
        try:
            await asyncio.to_thread(self._clean)
            await asyncio.to_thread(self.folder.root.mkdir, 0o700, exist_ok=True)
            if total is not None:
                # unpacked it is bigger, that is looked at again then
                await asyncio.to_thread(need_space, self.folder.root, total)
        except (RestoreError, OSError) as exc:
            raise await self._give_up(exc) from None

    async def fetch(self, name: str, total: int | None = None) -> None:
        """Get the backup ``name`` from the share, in the background."""
        if self.backup.running:
            raise RestoreBusyError("Es läuft gerade ein Backup.")
        args = self.backup.share_args(*await self.backup.ready())
        await self._begin("nas", name, total)
        self._task = asyncio.create_task(self._fetch({**args, "file": name}), name="restore_fetch")

    async def _fetch(self, args: dict[str, Any]) -> None:
        try:
            target = await asyncio.to_thread(self._open_incoming)
            answer = await self.helper.call(
                "backup.fetch", args, fds=[target], timeout_s=FETCH_TIMEOUT_S
            )
        except (HelperError, OSError) as exc:
            await self._give_up(exc)
            return
        assert self.staged is not None
        self.staged.received = self.staged.total = int(answer["bytes"])
        await self._check()

    def _open_incoming(self) -> int:
        return os.open(
            self.folder.incoming, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600
        )

    async def receive(
        self, chunks: AsyncIterable[bytes], name: str, total: int | None = None
    ) -> None:
        """Take a file from the browser; the check goes on in the background."""
        await self._begin("upload", name, total)
        assert self.staged is not None
        try:
            file = os.fdopen(await asyncio.to_thread(self._open_incoming), "wb")
            try:
                async for chunk in chunks:
                    if total is None:
                        await asyncio.to_thread(need_space, self.folder.root, len(chunk))
                    await asyncio.to_thread(file.write, chunk)
                    self.staged.received += len(chunk)
            finally:
                await asyncio.to_thread(file.close)
            if self.staged.received == 0:
                raise RestoreError("Es kam keine Datei an.")
        except (RestoreError, OSError) as exc:
            raise await self._give_up(exc) from None
        except BaseException:  # the browser went away
            await self._give_up(RestoreError("Die Übertragung brach ab."))
            raise
        self._task = asyncio.create_task(self._check(), name="restore_check")

    async def _give_up(self, exc: Exception) -> RestoreError:
        """Throw away what is there so far, and keep why."""
        if isinstance(exc, RestoreError):
            error = exc
        elif isinstance(exc, OSError):
            error = _on_the_card(exc)
        else:
            error = RestoreError(str(exc))
        logger.warning("Backup not usable: %s", error)
        await self.prepare()
        self.phase = Phase.IDLE
        self.staged = None
        self.problem = str(error)
        return error

    async def _check(self) -> None:
        assert self.staged is not None
        self.phase = Phase.CHECKING
        try:
            manifest, contents = await asyncio.to_thread(self._unpack_and_check)
        except (RestoreError, OSError) as exc:
            await self._give_up(exc)
        except Exception as exc:
            logger.exception("Checking the backup failed")
            await self._give_up(RestoreError(f"Interner Fehler: {exc}"))
        else:
            self.staged.manifest, self.staged.contents = manifest, contents
            self.phase = Phase.READY

    def _unpack_and_check(self) -> tuple[Manifest, Contents]:
        ready = self.folder.ready
        ready.mkdir(mode=0o700)
        manifest = unpack(self.folder.incoming, ready)
        self.folder.incoming.unlink()  # its space is needed
        return manifest, check(ready, manifest, self.version, self.config_file)

    def _clean(self) -> None:
        self.folder.incoming.unlink(missing_ok=True)
        if self.folder.ready.exists():
            shutil.rmtree(self.folder.ready)

    async def wait(self) -> None:
        """Until the background work is done (for tests)."""
        if self._task is not None:
            await self._task

    async def discard(self) -> None:
        """Throw away what is ready."""
        if self.phase in {Phase.LOADING, Phase.CHECKING}:
            raise RestoreBusyError("Es wird gerade ein Backup geladen.")
        if self.running(await self.last()):
            raise RestoreBusyError("Es wird gerade ein Backup eingespielt.")
        await asyncio.to_thread(self._clean)
        self.phase = Phase.IDLE
        self.staged = None
        self.problem = ""

    # --- putting it in place ------------------------------------------------------------

    async def start(self, *, with_config: bool) -> None:
        """Start the job. :class:`RestoreError` if it cannot start now, :class:`HelperError`
        if the system helper refuses."""
        if why := self.impossible():
            raise RestoreError(why)
        before = await self.last()
        if self.running(before):
            raise RestoreBusyError("Es wird schon ein Backup eingespielt.")
        staged = self.staged
        if self.phase is not Phase.READY or staged is None:
            raise RestoreError("Es liegt kein geprüftes Backup bereit.")
        assert staged.manifest is not None and staged.contents is not None
        if self.backup.running:
            raise RestoreBusyError("Es läuft gerade ein Backup.")
        if self.update_running is not None and await self.update_running():
            raise RestoreBusyError("Es läuft gerade ein Update.")
        if with_config and staged.contents.config not in {"same", "different"}:
            raise RestoreError("Die Konfiguration aus dem Backup lässt sich nicht übernehmen.")
        await self.helper.call("restore.start", {"config": with_config})
        self._follow_until = self.clock() + FOLLOW_S
        self._before = before
        self._wake.set()
        await self.events.emit(
            "restore_started",
            "info",
            f"{made(staged.manifest.created_at)} wird eingespielt (im Browser gestartet).",
            {"file": staged.file},
        )

    async def _report(self, status: RestoreStatus) -> None:
        kind = FINAL_EVENTS.get(status.stage)
        if kind is None:
            return
        reported = await self.db.read(lambda conn: settings_store.get(conn, RESTORE_REPORTED_KEY))
        if reported == status.started_at:
            return
        await self.db.write(
            lambda conn: settings_store.save(conn, {RESTORE_REPORTED_KEY: status.started_at})
        )
        await self.events.emit(kind[0], kind[1], status.message)

    async def prepare(self) -> None:
        """Clean up what a stop of the service left behind."""
        with contextlib.suppress(OSError):
            await asyncio.to_thread(self._clean)

    async def run(self) -> None:
        """Follow the job and report how it ended."""
        while True:
            self._wake.clear()
            status = await self.last()
            if status is not None:
                await self._report(status)
            following = self.running(status) or self.clock() < self._follow_until
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), self.poll_s if following else None)
