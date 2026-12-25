# SPDX-License-Identifier: GPL-3.0-only
"""What the endpoints of the API work with, and the brake on guessing passwords."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from reifeos.backup import Backup
from reifeos.cabinet import Cabinet
from reifeos.config import ApiSettings, HardwareSettings
from reifeos.core.events import EventLog
from reifeos.db import Database
from reifeos.firmware import DisplayFirmware
from reifeos.hardware import Camera
from reifeos.helper.client import HelperClient
from reifeos.languages.service import Languages
from reifeos.restore.service import Restore
from reifeos.timelapse import TimelapseRecorder
from reifeos.update.watch import UpdateWatch

FREE_FAILURES = 5
"""Wrong passwords in a row from one address before it has to wait."""
BLOCK_S = 60.0
"""The first wait; it doubles with every further wrong password."""
MAX_BLOCK_S = 900.0
FORGET_S = 3600.0
"""Wrong passwords longer ago than this are forgotten."""
MAX_CLIENTS = 1000
"""Addresses remembered at most, so the memory stays bounded."""


type AccountKey = int | str
"""Whose password was tried: the id of the user, or the name if there is none."""


@dataclass(slots=True)
class _Failures:
    last: float
    blocked_until: float
    accounts: dict[AccountKey, int] = field(default_factory=dict)

    @property
    def count(self) -> int:
        return sum(self.accounts.values())


class LoginThrottle:
    """Slows down guessing the password, per client address.

    After :data:`FREE_FAILURES` wrong passwords in a row an address has to wait
    :data:`BLOCK_S`, after each further one twice as long, up to :data:`MAX_BLOCK_S`. A
    correct password clears what was wrong for the same user, not for the others: whoever
    has a login of their own could otherwise guess the admin's password without end, with
    a correct login of their own in between. The state lives only in memory: after a restart of the
    service every address starts afresh, which is fine for a brake.
    """

    def __init__(
        self,
        free_failures: int = FREE_FAILURES,
        block_s: float = BLOCK_S,
        max_block_s: float = MAX_BLOCK_S,
        forget_s: float = FORGET_S,
        max_clients: int = MAX_CLIENTS,
    ) -> None:
        self.free_failures = free_failures
        self.block_s = block_s
        self.max_block_s = max_block_s
        self.forget_s = forget_s
        self.max_clients = max_clients
        self._clients: dict[str, _Failures] = {}

    def blocked_for(self, client: str, now: float) -> float:
        """Seconds ``client`` still has to wait before the next try, 0 if none."""
        failures = self._clients.get(client)
        return 0.0 if failures is None else max(failures.blocked_until - now, 0.0)

    def failed(self, client: str, account: AccountKey, now: float) -> float:
        """Note a wrong password; returns the wait it starts, 0 if none."""
        failures = self._clients.pop(client, None)
        if failures is None or now - failures.last > self.forget_s:
            failures = _Failures(now, now)
        failures.accounts[account] = failures.accounts.get(account, 0) + 1
        failures.last = now
        block = 0.0
        too_many = failures.count - self.free_failures
        if too_many >= 0:
            block = min(self.block_s * 2**too_many, self.max_block_s)
            failures.blocked_until = now + block
        self._clients[client] = failures  # the most recent last
        while len(self._clients) > self.max_clients:
            del self._clients[next(iter(self._clients))]
        return block

    def failures(self, client: str) -> int:
        failures = self._clients.get(client)
        return 0 if failures is None else failures.count

    def succeeded(self, client: str, account: AccountKey) -> None:
        failures = self._clients.get(client)
        if failures is None:
            return
        failures.accounts.pop(account, None)
        if not failures.accounts:
            del self._clients[client]


@dataclass(slots=True)
class ApiContext:
    db: Database
    settings: ApiSettings
    events: EventLog
    version: str
    hardware: str
    """The hardware backend, ``simulator`` or ``raspberry_pi``."""
    started_at: int
    """When the service started, unix seconds."""
    clock: Callable[[], float] = time.time
    throttle: LoginThrottle = field(default_factory=LoginThrottle)
    hashing: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(1))
    """One password hash at a time (each takes 19 MiB for a moment)."""
    cabinet: Cabinet | None = None
    """The running cabinet (step 3.2); ``None`` only in tests of the login."""
    helper: HelperClient | None = None
    """The system helper (step 3.5): WLAN, clock, restart, backup."""
    backup: Backup | None = None
    """``None`` in the demo mode and in tests that do not need it, as :attr:`restore`."""
    firmware: DisplayFirmware | None = None
    """New firmware for the Nextion display (step 3.5); ``None`` without one."""
    reports: asyncio.Lock = field(default_factory=asyncio.Lock)
    """One report at a time: each takes the processor for some seconds."""
    camera: Camera | None = None
    """The webcam (step 3.6); ``None`` without one."""
    timelapse: TimelapseRecorder | None = None
    """Records and keeps the timelapses (0.5.0), also those from a webcam that is gone."""
    hardware_settings: HardwareSettings = field(default_factory=HardwareSettings)
    """The ``[hardware]`` part of the configuration the service runs with (step 4.6)."""
    config_file: Path | None = None
    """The configuration file it came from, ``None`` without one."""
    update: UpdateWatch | None = None
    """New versions from GitHub (step 5.2); ``None`` in tests that do not need it."""
    restore: Restore | None = None
    """Puts back a backup (0.17.0)."""
    languages: Languages | None = None
    """The uploaded languages (0.21.0); ``None`` in tests that do not need them."""
    login_changes: int = 0
    """Counts what :meth:`logins_changed` was told."""

    def logins_changed(self) -> None:
        """A session ended or a user changed: every live connection checks its session at
        once, instead of within the next minute."""
        self.login_changes += 1
        if self.cabinet is not None:
            self.cabinet.core.feed.status_changed()  # wakes them; an equal status is not sent

    @property
    def demo(self) -> bool:
        """The demo mode is on: a simulated cabinet with data of its own."""
        return self.hardware_settings.demo

    @property
    def session_s(self) -> int:
        return self.settings.session_days * 86400
