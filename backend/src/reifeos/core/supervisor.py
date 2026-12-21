# SPDX-License-Identifier: GPL-3.0-only
"""Keeps the building blocks of the core running.

Every block (measure, control, store) is an endless coroutine in its own task. If one
crashes, the error is logged, reported and the task is started again after a pause that
doubles with every crash in a row (1 s, 2 s, 4 s ... up to a minute). The other tasks
are not affected. This replaces Pi-Ager's behaviour where one exception could end the
whole control loop.
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)

type CrashHandler = Callable[[str, BaseException], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class TaskSpec:
    name: str
    run: Callable[[], Awaitable[None]]
    """Coroutine function that is supposed to run forever."""


class Supervisor:
    def __init__(
        self,
        on_crash: CrashHandler | None = None,
        min_backoff_s: float = 1.0,
        max_backoff_s: float = 60.0,
        healthy_after_s: float = 300.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._on_crash = on_crash
        self._sleep = sleep  # replaceable so tests can check the pauses without waiting
        self._min_backoff = min_backoff_s
        self._max_backoff = max_backoff_s
        self._healthy_after = healthy_after_s
        self.restarts: dict[str, int] = {}

    async def run(self, specs: list[TaskSpec], stop: asyncio.Event) -> None:
        """Run all tasks until ``stop`` is set, then cancel them and wait for them."""
        tasks = [asyncio.create_task(self._keep_alive(spec), name=spec.name) for spec in specs]
        try:
            await stop.wait()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _keep_alive(self, spec: TaskSpec) -> None:
        loop = asyncio.get_running_loop()
        backoff = self._min_backoff
        self.restarts[spec.name] = 0
        while True:
            started = loop.time()
            try:
                await spec.run()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Task %s crashed, restarting in %.0f s", spec.name, backoff)
                if self._on_crash is not None:
                    with contextlib.suppress(Exception):
                        await self._on_crash(spec.name, exc)
            else:
                logger.error("Task %s ended unexpectedly, restarting in %.0f s", spec.name, backoff)
            if loop.time() - started >= self._healthy_after:
                backoff = self._min_backoff
            await self._sleep(backoff)
            backoff = min(backoff * 2, self._max_backoff)
            self.restarts[spec.name] += 1
