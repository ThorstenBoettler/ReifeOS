# SPDX-License-Identifier: GPL-3.0-only
"""Starting the update in a systemd unit of its own (step 5.2).

The update stops the service and the system helper and starts them again, so it cannot
run inside either: ``systemd-run`` gives it the transient unit ``reifeos-update`` (its
log: ``journalctl -u reifeos-update``). systemd refuses a second one while it runs. It runs
with the program of the version that runs now, from that version's own folder, which the
update never deletes.
"""

import sys
from pathlib import Path
from typing import Final

UNIT: Final = "reifeos-update"


def own_program() -> Path:
    """``reifeos`` of the Python environment this program runs in."""
    return Path(sys.prefix).resolve() / "bin" / "reifeos"


def systemd_run_args(
    program: Path,
    config_file: Path,
    *,
    version: str | None = None,
    file: Path | None = None,
    simulate_failure: bool = False,
) -> list[str]:
    options: list[str] = []
    if version is not None:
        options.append(version)
    if file is not None:
        options += ["--file", str(file)]
    if simulate_failure:
        options.append("--simulate-failure")
    return [
        "systemd-run",
        f"--unit={UNIT}",
        "--collect",
        "--quiet",
        "--description=ReifeOS: Update",
        # the climate control keeps its processor while pip installs
        "--property=Nice=10",
        "--property=IOSchedulingClass=best-effort",
        "--property=IOSchedulingPriority=7",
        "--",
        str(program),
        "--config",
        str(config_file),
        "update",
        "run",
        *options,
    ]
