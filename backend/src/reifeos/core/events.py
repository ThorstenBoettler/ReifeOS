# SPDX-License-Identifier: GPL-3.0-only
"""Reporting events: to the log, to the database and to whoever listens.

Writing an event must never break the caller. If the database is unavailable the
event still appears in the journal and the core carries on. A listener (the buzzer,
later the messages) is told about every event; if it fails, that is logged as well.
"""

import logging
from collections.abc import Callable, Mapping, Sequence

from reifeos.db import Database, history
from reifeos.db._common import JsonValue
from reifeos.db.history import Severity

logger = logging.getLogger(__name__)

_LOG_LEVEL = {"info": logging.INFO, "warning": logging.WARNING, "alarm": logging.ERROR}

type EventListener = Callable[[str, Severity, str, Mapping[str, JsonValue] | None], None]
"""Called with kind, severity, message and data of every event; must not block."""


class EventLog:
    def __init__(self, db: Database, listeners: Sequence[EventListener] = ()) -> None:
        self._db = db
        self._listeners = list(listeners)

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
        for listener in self._listeners:
            try:
                listener(kind, severity, message, data)
            except Exception:
                logger.exception("Listener %r failed on event %s", listener, kind)
