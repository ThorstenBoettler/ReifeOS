# SPDX-License-Identifier: GPL-3.0-only
"""The live feed of the cabinet (step 3.3): what the core and the event log hand over."""

import asyncio
import sqlite3
from collections.abc import Callable

import pytest

from reifeos.config import CoreSettings
from reifeos.core import Core, Supervisor
from reifeos.core.events import EventLog
from reifeos.core.feed import Feed, LiveEvent, Watcher
from reifeos.db import Database, history
from reifeos.db.history import Measurement
from reifeos.hardware import InputReading, Relay
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware

FAST = CoreSettings(measure_interval_s=0.01, store_interval_s=0.02, sensor_timeout_s=0.5)


def event(number: int) -> LiveEvent:
    return LiveEvent(number, 1000 + number, "test", "info", f"Nummer {number}", {})


def measurement(ts: int) -> Measurement:
    return Measurement(ts=ts, temperature=12.0, humidity=80.0)


async def ready(watcher: Watcher) -> bool:
    try:
        await asyncio.wait_for(watcher.wait(), 0.05)
    except TimeoutError:
        return False
    return True


async def test_a_new_watcher_wants_the_status_at_once() -> None:
    feed = Feed()
    with feed.watch() as watcher:
        assert await ready(watcher)
        assert watcher.take() == ([], True)
        assert not await ready(watcher)


async def test_a_watcher_gets_events_and_measurements_in_order() -> None:
    feed = Feed()
    with feed.watch() as watcher:
        watcher.take()
        feed.event(event(1))
        feed.measurement(measurement(5))
        feed.event(event(2))
        assert await ready(watcher)
        items, changed = watcher.take()
    assert items == [event(1), measurement(5), event(2)]
    assert changed  # an event may change the status (settings, faults, programs)


async def test_status_changes_are_only_a_flag() -> None:
    feed = Feed()
    with feed.watch() as watcher:
        watcher.take()
        for _ in range(1000):
            feed.status_changed()
        assert await ready(watcher)
        assert watcher.take() == ([], True)
        feed.measurement(measurement(5))
        assert watcher.take() == ([measurement(5)], False)


async def test_every_watcher_gets_everything() -> None:
    feed = Feed()
    with feed.watch() as first, feed.watch() as second:
        assert feed.watchers == 2
        feed.event(event(1))
        assert first.take()[0] == [event(1)]
        assert second.take()[0] == [event(1)]
    assert feed.watchers == 0


async def test_a_watcher_that_falls_behind_overflows_and_gets_nothing_more() -> None:
    feed = Feed(max_pending=3)
    with feed.watch() as slow, feed.watch() as quick:
        for number in range(4):
            feed.event(event(number))
            assert len(quick.take()[0]) == 1
        assert slow.overflowed
        assert not quick.overflowed
        assert slow.take() == ([], True)
        feed.event(event(9))
        assert slow.take()[0] == []
        assert await ready(slow)  # it stays ready, so its sender sees it at once


def test_without_watchers_nothing_is_kept() -> None:
    feed = Feed()
    for number in range(10_000):
        feed.event(event(number))
        feed.measurement(measurement(number))
    with feed.watch() as watcher:
        assert watcher.take() == ([], True)


async def test_the_event_log_hands_over_events_with_their_numbers(db: Database) -> None:
    events = EventLog(db)
    with events.feed.watch() as watcher:
        watcher.take()
        await events.emit("door", "warning", "Tür offen", {"minutes": 5})
        items, _ = watcher.take()
    stored = (await db.read(lambda c: history.events(c, limit=10)))[0]
    assert items == [LiveEvent(stored.id, stored.ts, "door", "warning", "Tür offen", stored.data)]
    assert stored.data == {"minutes": 5}


async def test_an_event_the_database_refuses_still_comes_live(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken_write(func: Callable[[sqlite3.Connection], object]) -> object:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(db, "write", broken_write)
    events = EventLog(db)
    with events.feed.watch() as watcher:
        watcher.take()
        await events.emit("sensor_failed", "alarm", "kein Sensor")
        (item,), _ = watcher.take()
    assert isinstance(item, LiveEvent)
    assert item.id is None
    assert item.kind == "sensor_failed"


async def test_the_core_tells_the_feed_what_changed(db: Database) -> None:
    sim = SimulatedCabinet(meat_probe_count=1, scale_count=0)
    hardware = build_simulated_hardware(sim, display=False, camera=False)
    core = Core(FAST, hardware, db, supervisor=Supervisor(on_crash=None))
    assert core.feed is core.events.feed
    with core.feed.watch() as watcher:
        watcher.take()

        await core.measure_once()
        assert watcher.take() == ([], True)

        await core.read_inputs()  # the first reading
        assert watcher.take() == ([], True)
        await core.read_inputs()
        assert watcher.take() == ([], False)
        sim.inputs = InputReading(battery_low=True)
        await core.read_inputs()
        assert watcher.take()[1]

        await core.set_manual_light(True)  # the light goes on
        assert watcher.take() == ([], True)
        await core._switch_to(dict(core.status.relays), "nothing")
        assert watcher.take() == ([], False)
        await core._switch_to({Relay.COOLING: True}, "test")
        assert watcher.take() == ([], True)

        await core.store_once()
        items, _ = watcher.take()
    assert items == [core.snapshot()]
