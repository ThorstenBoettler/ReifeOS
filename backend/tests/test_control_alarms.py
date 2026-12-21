# SPDX-License-Identifier: GPL-3.0-only
"""Buzzer and shutdown on events (step 2.7)."""

import asyncio
import contextlib

import pytest

from reifeos.control.alarms import POWEROFF_DELAY_S, QUEUE_LENGTH, Alarms, BeepPattern

SHORT = BeepPattern(repeat=3, on_s=0.5, off_s=0.5, pause_s=0.5)  # Pi-Ager "short"


class Buzzer:
    def __init__(self, timeline: list[tuple[float, str]], clock: list[float]) -> None:
        self.timeline, self.clock, self.on = timeline, clock, False

    async def set(self, on: bool) -> None:
        self.on = on
        self.timeline.append((self.clock[0], "on" if on else "off"))


def setup(
    patterns: dict[str, BeepPattern], *, buzzer: bool = True
) -> tuple[Alarms, list[tuple[float, str]], list[str]]:
    timeline: list[tuple[float, str]] = []
    clock = [0.0]
    poweroffs: list[str] = []

    async def sleep(seconds: float) -> None:
        clock[0] += seconds
        await asyncio.sleep(0)

    def poweroff() -> None:
        poweroffs.append(f"poweroff at {clock[0]:g}")
        timeline.append((clock[0], "poweroff"))

    alarms = Alarms(
        Buzzer(timeline, clock) if buzzer else None, patterns, poweroff=poweroff, sleep=sleep
    )
    return alarms, timeline, poweroffs


async def run_until_idle(alarms: Alarms) -> None:
    task = asyncio.create_task(alarms.run())
    for _ in range(100):
        await asyncio.sleep(0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def test_a_beep_sequence_as_pi_ager() -> None:
    alarms, timeline, _ = setup({"power_failed": SHORT})
    alarms.notify("power_failed", "alarm", "", None)
    alarms.notify("power_restored", "info", "", None)  # not set up: silent
    await run_until_idle(alarms)
    # on for high_time, then off for low_time plus sleep, replication times
    assert timeline == [
        (0.0, "on"),
        (0.5, "off"),
        (1.5, "on"),
        (2.0, "off"),
        (3.0, "on"),
        (3.5, "off"),
        (4.5, "off"),  # silent after the task ended
    ]
    assert alarms.played == 1
    assert SHORT.duration_s == 4.5


async def test_sequences_play_one_after_the_other_and_the_shutdown_comes_last() -> None:
    alarms, timeline, poweroffs = setup({"power_failed": SHORT, "ups_battery_low": SHORT})
    alarms.notify("power_failed", "alarm", "", None)
    alarms.notify("ups_battery_low", "alarm", "", {"shutdown": True})
    await run_until_idle(alarms)
    assert alarms.played == 2
    assert poweroffs == [f"poweroff at {2 * SHORT.duration_s + POWEROFF_DELAY_S:g}"]
    assert timeline[-2] == (12.0, "poweroff")


async def test_without_a_buzzer_only_the_shutdown_happens() -> None:
    alarms, timeline, poweroffs = setup({"ups_battery_low": SHORT}, buzzer=False)
    alarms.notify("ups_battery_low", "alarm", "", {"shutdown": False})
    await run_until_idle(alarms)
    assert poweroffs == [] and timeline == []
    alarms.notify("ups_battery_low", "alarm", "", {"shutdown": True})
    await run_until_idle(alarms)
    assert poweroffs == ["poweroff at 3"]


async def test_in_the_simulator_nothing_shuts_down(caplog: pytest.LogCaptureFixture) -> None:
    alarms = Alarms(None, {})
    alarms.notify("ups_battery_low", "alarm", "", {"shutdown": True})
    await run_until_idle(alarms)
    assert "not possible here (simulator)" in caplog.text


async def test_too_many_alarms_at_once_are_dropped(caplog: pytest.LogCaptureFixture) -> None:
    alarms, _, _ = setup({"power_failed": SHORT})
    for _ in range(QUEUE_LENGTH + 2):
        alarms.notify("power_failed", "alarm", "", None)
    await run_until_idle(alarms)
    assert alarms.played == QUEUE_LENGTH
    assert "Too many alarms at once" in caplog.text


async def test_the_buzzer_goes_off_when_the_service_stops_mid_beep() -> None:
    timeline: list[tuple[float, str]] = []
    buzzer = Buzzer(timeline, [0.0])
    alarms = Alarms(buzzer, {"power_failed": BeepPattern(repeat=1, on_s=60)})
    alarms.notify("power_failed", "alarm", "", None)
    task = asyncio.create_task(alarms.run())
    for _ in range(10):
        await asyncio.sleep(0)
    assert buzzer.on
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert not buzzer.on
