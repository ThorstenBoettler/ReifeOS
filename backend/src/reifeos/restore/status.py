# SPDX-License-Identifier: GPL-3.0-only
"""How putting back the last backup went, in a small file the job writes and the service reads.

It lies beside the one of the update (:mod:`reifeos.update.status`), for the same reason: the
job runs as root while the service stops and starts.
"""

import json
import logging
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

from reifeos.update.status import STATE_DIR, replace_text

logger = logging.getLogger(__name__)

RESTORE_STATUS_NAME: Final = "restore.json"
RESTORE_STATUS_FILE: Final = STATE_DIR / RESTORE_STATUS_NAME
RESTORE_REPORTED_KEY: Final = "restore_reported"
"""Setting: the ``started_at`` of the last one that became an event."""


class RestoreStage(StrEnum):
    PREPARE = "prepare"
    SWITCH = "switch"
    CHECK = "check"
    DONE = "done"
    FAILED = "failed"
    """It did not work before anything was stopped, or not even the way back worked."""
    ROLLED_BACK = "rolled_back"
    """It did not work, ReifeOS runs again with the data from before."""

    @property
    def final(self) -> bool:
        return self in {RestoreStage.DONE, RestoreStage.FAILED, RestoreStage.ROLLED_BACK}


@dataclass(frozen=True, slots=True)
class RestoreStatus:
    created_at: int | None
    """When the backup was made, unix seconds; ``None``: not known yet."""
    stage: RestoreStage
    message: str
    started_at: int
    """Also the number of the job (:func:`reifeos.restore.swap.swap`)."""
    updated_at: int

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def write_status(path: Path, status: RestoreStatus) -> None:
    replace_text(path, status.to_json())


def read_status(path: Path) -> RestoreStatus | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return RestoreStatus(
            created_at=None if data.get("created_at") is None else int(data["created_at"]),
            stage=RestoreStage(data["stage"]),
            message=str(data["message"]),
            started_at=int(data["started_at"]),
            updated_at=int(data["updated_at"]),
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        logger.warning("%s is not readable: %s", path, exc)
        return None
