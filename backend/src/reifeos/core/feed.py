# SPDX-License-Identifier: GPL-3.0-only
"""What happens in the cabinet, for whoever watches it live (the WebSocket, step 3.3).

The core says when its status changed (a measurement round, a relay, the inputs, the
light button), the event log hands over every event and the core every measurement it
stored. A watcher (:meth:`Feed.watch`) gets the events and measurements in order, and
for the status only a flag: it reads the status itself when it is ready to send, so a
slow watcher never piles up old states.

Nobody ever waits for a watcher. What a watcher has not taken yet is bounded
(``max_pending``); one that falls further behind is marked ``overflowed``, gets nothing
more and has to start afresh. Without watchers nothing is kept.
"""

import asyncio
import contextlib
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass

from reifeos.db._common import JsonValue
from reifeos.db.history import Measurement, Severity

MAX_PENDING = 100
"""Events and measurements a watcher may have waiting, at most."""


@dataclass(frozen=True, slots=True)
class LiveEvent:
    """An event as the event log stored it."""

    id: int | None
    """Its number in the database; ``None`` if storing it failed."""
    ts: int
    kind: str
    severity: Severity
    message: str
    data: dict[str, JsonValue]


type Item = LiveEvent | Measurement


class Watcher:
    """One who watches: a browser on the WebSocket."""

    def __init__(self, max_pending: int = MAX_PENDING) -> None:
        self.max_pending = max_pending
        self.overflowed = False
        """It fell behind by more than ``max_pending``; it gets nothing more."""
        self._items: deque[Item] = deque()
        self._status_changed = True  # a new watcher wants the status at once
        self._ready = asyncio.Event()
        self._ready.set()

    async def wait(self) -> None:
        """Until there is something to take (or it overflowed)."""
        await self._ready.wait()

    def take(self) -> tuple[list[Item], bool]:
        """The events and measurements since the last call, oldest first, and whether
        the status changed since then."""
        items = list(self._items)
        self._items.clear()
        changed, self._status_changed = self._status_changed, False
        if not self.overflowed:
            self._ready.clear()
        return items, changed

    def _put(self, item: Item) -> None:
        if self.overflowed:
            return
        if len(self._items) >= self.max_pending:
            self.overflowed = True
            self._items.clear()
        else:
            self._items.append(item)
        self._ready.set()

    def _changed(self) -> None:
        self._status_changed = True
        self._ready.set()


class Feed:
    def __init__(self, max_pending: int = MAX_PENDING) -> None:
        self.max_pending = max_pending
        self._watchers: set[Watcher] = set()

    @property
    def watchers(self) -> int:
        return len(self._watchers)

    @contextlib.contextmanager
    def watch(self) -> Iterator[Watcher]:
        """A watcher for as long as the ``with`` block runs."""
        watcher = Watcher(self.max_pending)
        self._watchers.add(watcher)
        try:
            yield watcher
        finally:
            self._watchers.discard(watcher)

    def status_changed(self) -> None:
        for watcher in self._watchers:
            watcher._changed()

    def event(self, event: LiveEvent) -> None:
        """A new event; it may change the status as well (settings, faults, programs)."""
        for watcher in self._watchers:
            watcher._put(event)
            watcher._changed()

    def measurement(self, measurement: Measurement) -> None:
        """A measurement that was just stored."""
        for watcher in self._watchers:
            watcher._put(measurement)
