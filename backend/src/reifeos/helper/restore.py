# SPDX-License-Identifier: GPL-3.0-only
"""Putting back a backup from the browser (0.17.0).

The service has unpacked and checked the backup in its data folder; the helper starts the
job that stops the service, puts it in place and starts the service again
(:mod:`reifeos.restore.job`), in a unit of its own. The helper takes no path: the job knows
where the service puts a backup that is ready.
"""

import logging
import sys
from pathlib import Path
from typing import Any

from reifeos.config import DEFAULT_CONFIG_PATH
from reifeos.helper import checks
from reifeos.helper.base import Outcome, Runner, run_program
from reifeos.helper.protocol import HelperError
from reifeos.helper.update import refuse_if_busy
from reifeos.update.launch import RESTORE_UNIT, restore_run_args

logger = logging.getLogger(__name__)


class Restorer:
    def __init__(
        self,
        run: Runner = run_program,
        *,
        prefix: Path | None = None,
        config_file: Path = DEFAULT_CONFIG_PATH,
    ) -> None:
        self.run = run
        self.prefix = prefix or Path(sys.prefix)
        self.config_file = config_file

    def start(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        with_config = checks.flag(args.get("config"), "„config“")
        refuse_if_busy(self.run)
        program = self.prefix.resolve() / "bin" / "reifeos"
        command = restore_run_args(program, self.config_file, with_config=with_config)
        done = self.run(command, 30.0)
        if not done.ok:
            raise HelperError(f"Das Einspielen ließ sich nicht starten: {done.reason()}")
        logger.info("Putting back a backup started (unit %s)", RESTORE_UNIT)
        return Outcome({"unit": RESTORE_UNIT})
