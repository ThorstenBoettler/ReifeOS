# SPDX-License-Identifier: GPL-3.0-only
"""How the last update went, in a small file the update writes and the service reads.

The update runs as root while the service stops and starts, so it keeps its state in
:data:`STATUS_FILE`: readable for the service, written only by the update. Its work files
lie beside it in a folder only root can read (``work/``), so the service, which runs
without root, cannot slip anything into what root installs.
"""

import contextlib
import json
import logging
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

logger = logging.getLogger(__name__)

STATE_DIR: Final = Path("/var/lib/reifeos-update")
STATUS_FILE: Final = STATE_DIR / "status.json"


class Stage(StrEnum):
    DOWNLOAD = "download"
    INSTALL = "install"
    TEST = "test"
    SWITCH = "switch"
    CHECK = "check"
    DONE = "done"
    FAILED = "failed"
    """It did not work; the version before runs (or the update never stopped it)."""
    ROLLED_BACK = "rolled_back"
    """The new version ran and failed; the version before is back, with its database."""

    @property
    def final(self) -> bool:
        return self in {Stage.DONE, Stage.FAILED, Stage.ROLLED_BACK}


@dataclass(frozen=True, slots=True)
class UpdateStatus:
    from_version: str
    to_version: str | None
    """``None`` until the update file says which version it brings."""
    stage: Stage
    message: str
    started_at: int
    updated_at: int

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def replace_text(path: Path, text: str) -> None:
    """Replace the file in one step, so the service never reads half of it."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        tmp.chmod(0o644)
        tmp.replace(path)
    except OSError as exc:
        logger.warning("Could not write %s: %s", path, exc)
        with contextlib.suppress(OSError):
            tmp.unlink()


def write_status(path: Path, status: UpdateStatus) -> None:
    replace_text(path, status.to_json())


def read_status(path: Path) -> UpdateStatus | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return UpdateStatus(
            from_version=str(data["from_version"]),
            to_version=None if data.get("to_version") is None else str(data["to_version"]),
            stage=Stage(data["stage"]),
            message=str(data["message"]),
            started_at=int(data["started_at"]),
            updated_at=int(data["updated_at"]),
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("%s is not readable: %s", path, exc)
        return None
