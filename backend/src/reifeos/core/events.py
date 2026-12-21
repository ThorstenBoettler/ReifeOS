# SPDX-License-Identifier: GPL-3.0-only
"""Reporting events: to the log and to the database.

Writing an event must never break the caller. If the database is unavailable the
event still appears in the journal and the core carries on.
"""

import logging

from reifeos.db import Database, history
from reifeos.db._common import JsonValue
from reifeos.db.history import Severity

logger = logging.getLogger(__name__)

_LOG_LEVEL = {"info": logging.INFO, "warning": logging.WARNING, "alarm": logging.ERROR}


class EventLog:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def emit(
        self,
        kind: str,
        severity: Severity,
        message: str = "",
        data: dict[str, JsonValue] | None = None,
    ) -> None:
        logger.log(_LOG_LEVEL[severity], "Event %s: %s %s", kind, message, data or "")
        try:
            await self._db.write(
                lambda conn: history.add_event(conn, kind, severity, message, data)
            )
        except Exception:
            logger.exception("Could not store event %s", kind)
