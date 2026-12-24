# SPDX-License-Identifier: GPL-3.0-only
"""Running system programs from the helper, and what an action gives back (step 3.5)."""

import logging
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol

from reifeos.helper.protocol import HelperError

logger = logging.getLogger(__name__)

ENVIRONMENT: Final = {
    "LC_ALL": "C.UTF-8",
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
}
"""Programs run with English messages (the helper reads them), a fixed search path and UTF-8.

Plain ``C`` would keep the messages English too, but nmcli then writes each character
outside ASCII as "?": a WLAN named with emojis showed up as "???????" and could not be
chosen.
"""


@dataclass(frozen=True, slots=True)
class Completed:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def reason(self) -> str:
        """The last line the program wrote to stderr (or stdout), for a message."""
        return last_line(self.stderr) or last_line(self.stdout) or f"Exit-Code {self.returncode}"


class Runner(Protocol):
    def __call__(self, args: Sequence[str], timeout: float = 30.0) -> Completed: ...


class MissingProgramError(HelperError):
    """The program is not installed."""


class SlowProgramError(HelperError):
    """The program did not end in time and was stopped."""


def run_program(args: Sequence[str], timeout: float = 30.0) -> Completed:
    """Run ``args`` without a shell; raises :class:`HelperError` if it is missing or hangs."""
    logger.debug("Running %s", args[0:3])
    try:
        done = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=ENVIRONMENT,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except FileNotFoundError:
        raise MissingProgramError(f"{args[0]} fehlt auf diesem System.") from None
    except subprocess.TimeoutExpired:
        raise SlowProgramError(
            f"{args[0]} ist nach {timeout:.0f} s nicht fertig geworden."
        ) from None
    return Completed(done.returncode, done.stdout, done.stderr)


def last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


@dataclass(slots=True)
class Outcome:
    """What an action answers, and what it does after the answer is sent.

    Switching the WLAN or restarting the Pi cuts the connection of the browser, so those
    actions answer first and do the change in ``after``.
    """

    result: Any = None
    after: Callable[[], None] | None = None
