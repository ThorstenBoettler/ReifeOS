# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import itertools

import pytest

from reifeos.core import Supervisor, TaskSpec


async def run_for(supervisor: Supervisor, specs: list[TaskSpec], seconds: float) -> None:
    stop = asyncio.Event()
    runner = asyncio.create_task(supervisor.run(specs, stop))
    await asyncio.sleep(seconds)
    stop.set()
    await asyncio.wait_for(runner, timeout=1)


async def test_crashing_task_is_restarted_with_growing_backoff() -> None:
    crashes: list[str] = []
    starts = []

    async def flaky() -> None:
        starts.append(asyncio.get_running_loop().time())
        raise ValueError("boom")

    async def on_crash(name: str, exc: BaseException) -> None:
        crashes.append(f"{name}: {exc}")

    supervisor = Supervisor(on_crash=on_crash, min_backoff_s=0.01, max_backoff_s=0.04)
    await run_for(supervisor, [TaskSpec("flaky", flaky)], 0.2)

    assert len(starts) >= 4
    assert crashes[0] == "flaky: boom"
    gaps = [b - a for a, b in itertools.pairwise(starts)]
    assert gaps[1] > gaps[0] * 1.5  # backoff doubles
    assert max(gaps) < 0.04 * 3  # but is capped
    assert supervisor.restarts["flaky"] == len(starts) - 1


async def test_other_tasks_keep_running_when_one_crashes() -> None:
    ticks = 0

    async def steady() -> None:
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.01)

    async def broken() -> None:
        raise RuntimeError

    supervisor = Supervisor(min_backoff_s=0.01)
    await run_for(supervisor, [TaskSpec("steady", steady), TaskSpec("broken", broken)], 0.15)
    assert ticks >= 8
    assert supervisor.restarts["steady"] == 0
    assert supervisor.restarts["broken"] >= 1


async def test_task_that_returns_is_restarted(caplog: pytest.LogCaptureFixture) -> None:
    runs = 0

    async def quits() -> None:
        nonlocal runs
        runs += 1

    await run_for(Supervisor(min_backoff_s=0.01), [TaskSpec("quits", quits)], 0.1)
    assert runs >= 2
    assert "ended unexpectedly" in caplog.text


async def test_stop_cancels_tasks_and_failing_crash_handler_is_ignored() -> None:
    cancelled = asyncio.Event()

    async def forever() -> None:
        try:
            await asyncio.sleep(3600)
        finally:
            cancelled.set()

    async def broken() -> None:
        raise RuntimeError

    async def bad_handler(name: str, exc: BaseException) -> None:
        raise OSError("handler broken")

    supervisor = Supervisor(on_crash=bad_handler, min_backoff_s=0.01)
    await run_for(supervisor, [TaskSpec("forever", forever), TaskSpec("broken", broken)], 0.05)
    assert cancelled.is_set()
