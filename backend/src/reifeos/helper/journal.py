# SPDX-License-Identifier: GPL-3.0-only
"""The newest lines of the service's log, for the browser (step 4.7).

Pi-Ager writes its own log files (``logfile.txt`` for people, ``pi-ager.log`` for
debugging) and shows them on its page "Logs". ReifeOS keeps people's messages as events
in its database; what the service and the helper write for debugging goes to the
journal. Only root and the groups ``adm`` and ``systemd-journal`` may read the journal,
and the service gets neither: so the helper reads it, for its two units only.

An answer of the helper is at most 64 KiB (:data:`~reifeos.helper.protocol.MAX_MESSAGE`):
the newest lines are kept and the older ones dropped, ``truncated`` says so. For more,
``journalctl -u reifeos`` on the Pi.
"""

import json
from collections.abc import Mapping
from typing import Any, Final

from reifeos.helper.base import Outcome, Runner, run_program
from reifeos.helper.protocol import HelperError, InvalidRequestError

UNITS: Final[Mapping[str, str]] = {
    "reifeos": "reifeos.service",
    "helper": "reifeos-helper.service",
}
"""What may be read: the service and the helper, nothing else on the Pi."""
MAX_LINES: Final = 500
MAX_TEXT: Final = 56 * 1024
"""Bytes of the lines in an answer, as JSON, so that they fit into one message."""
TIMEOUT_S: Final = 30.0


def newest(lines: list[str], max_bytes: int = MAX_TEXT) -> tuple[list[str], bool]:
    """The newest ``lines`` that fit into ``max_bytes`` as a JSON list (as the helper sends it)."""
    kept: list[str] = []
    size = 2
    for line in reversed(lines):
        size += len(json.dumps(line, ensure_ascii=False).encode()) + 1
        if size > max_bytes:
            break
        kept.append(line)
    kept.reverse()
    return kept, len(kept) < len(lines)


class Journal:
    """The helper's action ``log.read``."""

    def __init__(self, run: Runner = run_program) -> None:
        self.run = run

    def read(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        unit = args.get("unit")
        if not isinstance(unit, str) or unit not in UNITS:
            raise InvalidRequestError(f"Unbekanntes Protokoll: {unit!r}.")
        lines = args.get("lines", 200)
        if isinstance(lines, bool) or not isinstance(lines, int) or not 1 <= lines <= MAX_LINES:
            raise InvalidRequestError(f"lines: 1 bis {MAX_LINES}.")
        warnings = args.get("warnings", False)
        if not isinstance(warnings, bool):
            raise InvalidRequestError("warnings: true oder false.")
        command = [
            "journalctl",
            "--unit",
            UNITS[unit],
            "--lines",
            str(lines),
            "--output",
            "short-iso",
            "--no-hostname",
            "--no-pager",
            "--quiet",
        ]
        if warnings:
            command += ["--priority", "warning"]
        done = self.run(command, TIMEOUT_S)
        if not done.ok:
            raise HelperError(f"journalctl meldet: {done.reason()}")
        kept, truncated = newest(done.stdout.splitlines())
        return Outcome({"unit": unit, "lines": kept, "truncated": truncated})
