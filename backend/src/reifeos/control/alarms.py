# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/messenger/pi_ager_cl_alarm.py und pi_ager_loop.py
# (generate_ups_bat_events), Commit 9caf293.
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
"""What happens on an event besides the entry in the database: the buzzer and the
shutdown on a low UPS battery (step 2.7).

The buzzer plays a beep sequence for the events it is set up for, as Pi-Ager's
``execute_alarm``: ``repeat`` times on for ``on_s``, then off for ``off_s`` and another
``pause_s``. Pi-Ager stops its main loop while it beeps (24 s for "long"); here a task of
its own plays the sequences one after the other, and the control carries on.

When the UPS reports a low battery and ``shutdown_on_battery_low`` is set, the monitor
marks the event with ``"shutdown": true``. Like Pi-Ager (3 s, then ``shutdown -h now``)
:class:`Alarms` waits 3 s and then asks for the shutdown: the service writes a file
that a systemd path unit turns into ``systemctl poweroff`` (``deploy/
reifeos-poweroff.path``), so the service itself needs no root rights. systemd then stops
the service as usual: relays off, aging program stored.
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Final

from reifeos.db._common import JsonValue
from reifeos.db.history import Severity
from reifeos.hardware import Buzzer

logger = logging.getLogger(__name__)

POWEROFF_DELAY_S: Final = 3.0
"""Pi-Ager waits this long before it shuts down."""
QUEUE_LENGTH: Final = 8
"""More beep sequences waiting than this are dropped."""


@dataclass(frozen=True, slots=True)
class BeepPattern:
    repeat: int = 3
    on_s: float = 0.5
    off_s: float = 0.5
    pause_s: float = 0.5

    @property
    def duration_s(self) -> float:
        return self.repeat * (self.on_s + self.off_s + self.pause_s)


@dataclass(frozen=True, slots=True)
class _Beep:
    kind: str
    pattern: BeepPattern


@dataclass(frozen=True, slots=True)
class _Poweroff:
    pass


class Alarms:
    """Listens to every event (:class:`~reifeos.core.events.EventLog`) and reacts."""

    def __init__(
        self,
        buzzer: Buzzer | None,
        patterns: Mapping[str, BeepPattern],
        *,
        poweroff: Callable[[], None] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.buzzer = buzzer
        self.patterns = dict(patterns)
        """Event kind -> beep sequence."""
        self._poweroff = poweroff
        self._sleep = sleep
        self._queue: asyncio.Queue[_Beep | _Poweroff] = asyncio.Queue(QUEUE_LENGTH)
        self.played = 0
        """Beep sequences played so far."""

    def notify(
        self,
        kind: str,
        severity: Severity,
        message: str,
        data: Mapping[str, JsonValue] | None,
    ) -> None:
        pattern = self.patterns.get(kind)
        if pattern is not None and self.buzzer is not None:
            self._put(_Beep(kind, pattern))
        if data is not None and data.get("shutdown") is True:
            self._put(_Poweroff())

    def _put(self, item: _Beep | _Poweroff) -> None:
        try:
            self._queue.put_nowait(item)
        except asyncio.QueueFull:
            logger.warning("Too many alarms at once, %s dropped", item)

    async def run(self) -> None:
        """Play the beep sequences and shut down when asked to (a task of the core)."""
        try:
            while True:
                item = await self._queue.get()
                if isinstance(item, _Poweroff):
                    await self._shut_down()
                else:
                    logger.info("Buzzer: %s", item.kind)
                    await self.play(item.pattern)
        finally:
            if self.buzzer is not None:
                with contextlib.suppress(Exception):
                    await self.buzzer.set(False)

    async def play(self, pattern: BeepPattern) -> None:
        """One beep sequence, as Pi-Ager's ``execute_alarm``."""
        assert self.buzzer is not None
        for _ in range(pattern.repeat):
            await self.buzzer.set(True)
            try:
                await self._sleep(pattern.on_s)
            finally:
                await self.buzzer.set(False)
            await self._sleep(pattern.off_s)
            await self._sleep(pattern.pause_s)
        self.played += 1

    async def _shut_down(self) -> None:
        if self._poweroff is None:
            logger.warning("Shutdown requested, but not possible here (simulator)")
            return
        logger.warning("UPS battery low: shutting down in %.0f s", POWEROFF_DELAY_S)
        await self._sleep(POWEROFF_DELAY_S)
        self._poweroff()
