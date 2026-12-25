# SPDX-License-Identifier: GPL-3.0-only
"""Programs, systemd and the service, for what runs as root in a unit of its own.

That is the update (step 5.2, :mod:`.job`) and putting back a backup (0.17.0,
:mod:`reifeos.restore.job`). Both stop the service, change something under it, start it
again and watch whether it stays up. Only one of them runs at a time (:func:`locked`).
"""

import contextlib
import fcntl
import logging
import pwd
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Final, Protocol

from reifeos.config import ApiSettings
from reifeos.helper.base import ENVIRONMENT, Completed

logger = logging.getLogger(__name__)

SERVICE: Final = "reifeos.service"
SERVICE_USER: Final = "reifeos"
STOP_TIMEOUT_S: Final = 60.0
START_TIMEOUT_S: Final = 180.0
READY_TIMEOUT_S: Final = 90.0
"""After the start, the API must answer within this time."""
STEADY_S: Final = 30.0
"""… and the service keep running this long."""
POLL_S: Final = 2.0


DEMO_PROBLEM: Final = "der Demo-Modus ist an, bitte erst ausschalten"
"""The data the update would save and bring up to date would be those of the demo."""


class UpdateError(Exception):
    """A step failed; ``str()`` says why, in German."""


class AlreadyRunningError(UpdateError):
    pass


class System(Protocol):
    """What a job does on the Pi (tests replace it)."""

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float = 120.0,
        user: str | None = None,
        capture: bool = True,
    ) -> Completed: ...

    def http_ok(self, url: str) -> bool: ...

    def sleep(self, seconds: float) -> None: ...

    def now(self) -> float: ...


class RealSystem:
    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float = 120.0,
        user: str | None = None,
        capture: bool = True,
    ) -> Completed:
        env = dict(ENVIRONMENT)
        entry = None if user is None else pwd.getpwnam(user)
        if entry is not None:
            env["HOME"] = entry.pw_dir
        logger.debug("Running %s", " ".join(args))
        try:
            done = subprocess.run(
                list(args),
                capture_output=capture,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
                stdin=subprocess.DEVNULL,
                cwd="/",
                check=False,
                user=None if entry is None else entry.pw_uid,
                group=None if entry is None else entry.pw_gid,
                extra_groups=None if entry is None else [],
            )
        except FileNotFoundError:
            raise UpdateError(f"{args[0]} fehlt auf diesem System") from None
        except subprocess.TimeoutExpired:
            raise UpdateError(f"{args[0]} ist nach {timeout:.0f} s nicht fertig geworden") from None
        if capture and done.returncode != 0:
            for line in (done.stderr or done.stdout or "").splitlines()[-20:]:
                logger.info("  %s", line)
        return Completed(done.returncode, done.stdout or "", done.stderr or "")

    def http_ok(self, url: str) -> bool:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with direct.open(url, timeout=3.0) as answer:
                return bool(answer.status == 200)
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self) -> float:
        return time.time()


@contextlib.contextmanager
def locked(state_dir: Path) -> Iterator[None]:
    """Let nobody else stop the service meanwhile: :class:`AlreadyRunningError` if a job does."""
    state_dir.mkdir(parents=True, exist_ok=True)
    state_dir.chmod(0o755)
    with (state_dir / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise AlreadyRunningError(
                "Es läuft schon ein Update, oder ein Backup wird gerade eingespielt"
            ) from None
        yield


def must(done: Completed, what: str) -> None:
    if not done.ok:
        raise UpdateError(f"{what} hat nicht geklappt: {done.reason()}")


class ServiceControl:
    """Stops and starts ``reifeos.service`` and watches whether it stays up."""

    def __init__(self, system: System, api: ApiSettings) -> None:
        self.system = system
        self.api = api

    def stop(self) -> Completed:
        return self.system.run(["systemctl", "stop", SERVICE], timeout=STOP_TIMEOUT_S)

    def _state(self) -> dict[str, str]:
        done = self.system.run(
            ["systemctl", "show", SERVICE, "--property=ActiveState,SubState,NRestarts"]
        )
        state = {}
        for line in done.stdout.splitlines():
            key, _, value = line.partition("=")
            state[key.strip()] = value.strip()
        return state

    def _api_url(self) -> str | None:
        api = self.api
        if not api.enabled:
            return None
        host = "127.0.0.1" if api.host in {"0.0.0.0", "", "::"} else api.host
        if ":" in host:
            host = f"[{host}]"
        return f"http://{host}:{api.port}/api/auth"

    def start_and_check(self, version: str) -> None:
        """:class:`UpdateError` if the service does not start, answer and keep running."""
        done = self.system.run(["systemctl", "start", SERVICE], timeout=START_TIMEOUT_S)
        if not done.ok:
            raise UpdateError(f"ReifeOS {version} startet nicht: {done.reason()}")
        restarts = self._state().get("NRestarts", "0")
        url = self._api_url()

        def problem() -> str | None:
            state = self._state()
            if state.get("NRestarts", "0") != restarts:
                return f"ReifeOS {version} ist abgestürzt und wurde neu gestartet"
            if state.get("ActiveState") != "active":
                return f"ReifeOS {version} läuft nicht mehr ({state.get('ActiveState', '?')})"
            return None

        deadline = self.system.now() + READY_TIMEOUT_S
        while True:
            if (reason := problem()) is not None:
                raise UpdateError(reason)
            if url is None or self.system.http_ok(url):
                break
            if self.system.now() > deadline:
                raise UpdateError(f"ReifeOS {version} antwortet nach {READY_TIMEOUT_S:.0f} s nicht")
            self.system.sleep(POLL_S)
        steady_until = self.system.now() + STEADY_S
        while self.system.now() < steady_until:
            self.system.sleep(POLL_S)
            if (reason := problem()) is not None:
                raise UpdateError(reason)
