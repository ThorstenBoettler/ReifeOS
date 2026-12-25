# SPDX-License-Identifier: GPL-3.0-only
"""Reporting events: to the log, to the database and to whoever listens.

Writing an event must never break the caller. If the database is unavailable the
event still appears in the journal and the core carries on. A listener (the buzzer,
the messages) is told about every event; if it fails, that is logged as well.
The live feed (:mod:`reifeos.core.feed`) gets every event with its number, for the
browsers that watch.
"""

import logging
from collections.abc import Callable, Mapping, Sequence

from reifeos.core.feed import Feed, LiveEvent
from reifeos.db import Database, history
from reifeos.db._common import JsonValue, now
from reifeos.db.history import Severity
from reifeos.logsetup import EVENT

logger = logging.getLogger(__name__)

_LOG_LEVEL = {"info": logging.INFO, "warning": logging.WARNING, "alarm": logging.ERROR}

type EventListener = Callable[[str, Severity, str, Mapping[str, JsonValue] | None], None]
"""Called with kind, severity, message and data of every event; must not block."""


class EventLog:
    def __init__(
        self, db: Database, listeners: Sequence[EventListener] = (), feed: Feed | None = None
    ) -> None:
        self._db = db
        self._listeners = list(listeners)
        self.feed = feed or Feed()
        """The live feed of the cabinet; the core shares it."""

    def add_listener(self, listener: EventListener) -> None:
        """Tell ``listener`` about every event from now on (the messages, step 3.4)."""
        self._listeners.append(listener)

    async def emit(
        self,
        kind: str,
        severity: Severity,
        message: str = "",
        data: dict[str, JsonValue] | None = None,
    ) -> None:
        logger.log(_LOG_LEVEL[severity], EVENT, kind, message, data or "")
        ts = now()
        event_id: int | None = None
        try:
            event_id = await self._db.write(
                lambda conn: history.add_event(conn, kind, severity, message, data, ts)
            )
        except Exception:
            logger.exception("Could not store event %s", kind)
        self.feed.event(LiveEvent(event_id, ts, kind, severity, message, dict(data or {})))
        for listener in self._listeners:
            try:
                listener(kind, severity, message, data)
            except Exception:
                logger.exception("Listener %r failed on event %s", listener, kind)
