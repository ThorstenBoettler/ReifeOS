# SPDX-License-Identifier: GPL-3.0-only
"""Starting an update from the browser (step 5.2).

The service asks for one version; the helper checks the number and starts the update in
its own unit (:mod:`reifeos.update.launch`), with the program of the version it runs
itself. Everything else, the download included, the update does on its own; the
service follows it in the status file.
"""

import logging
import sys
from pathlib import Path
from typing import Any

from reifeos.config import DEFAULT_CONFIG_PATH
from reifeos.helper.base import Outcome, Runner, run_program
from reifeos.helper.protocol import HelperError, InvalidRequestError, Kind
from reifeos.update.launch import RESTORE_UNIT, UNIT, systemd_run_args
from reifeos.update.layout import Layout
from reifeos.update.versions import is_version
from reifeos.update.watch import self_update_problem

logger = logging.getLogger(__name__)


def refuse_if_busy(run: Runner) -> None:
    """An update and putting back a backup both stop the service: only one at a time."""
    for unit, reason in (
        (UNIT, "Es läuft schon ein Update."),
        (RESTORE_UNIT, "Es wird gerade ein Backup eingespielt."),
    ):
        if run(["systemctl", "is-active", "--quiet", f"{unit}.service"], 10.0).ok:
            raise HelperError(reason, Kind.CONFLICT)


class Updater:
    def __init__(
        self,
        run: Runner = run_program,
        *,
        layout: Layout | None = None,
        prefix: Path | None = None,
        config_file: Path = DEFAULT_CONFIG_PATH,
    ) -> None:
        self.run = run
        self.layout = layout or Layout()
        self.prefix = prefix or Path(sys.prefix)
        self.config_file = config_file

    def start(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        version = args.get("version")
        if not isinstance(version, str) or not is_version(version):
            raise InvalidRequestError("Erwartet eine Versionsnummer wie 0.8.1.")
        problem = self_update_problem(self.layout, self.prefix)
        if problem:
            raise HelperError(f"Kein Update möglich: {problem}.", Kind.CONFLICT)
        refuse_if_busy(self.run)
        program = self.prefix.resolve() / "bin" / "reifeos"
        done = self.run(systemd_run_args(program, self.config_file, version=version), 30.0)
        if not done.ok:
            raise HelperError(f"Das Update ließ sich nicht starten: {done.reason()}")
        logger.info("Update to %s started (unit %s)", version, UNIT)
        return Outcome({"unit": UNIT, "version": version})
