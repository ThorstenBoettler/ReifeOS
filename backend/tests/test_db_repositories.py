# SPDX-License-Identifier: GPL-3.0-only
import sqlite3

import pytest

from reifeos.db import Database, calibrations, history, programs, settings
from reifeos.db.history import Measurement
from reifeos.db.programs import Phase


async def test_settings_roundtrip_and_delete(db: Database) -> None:
    await db.write(lambda c: settings.save(c, {"mode": 1, "names": ["a", "ä"], "x": None}, ts=5))
    await db.write(lambda c: settings.save(c, {"mode": 2}, ts=6))
    assert await db.read(lambda c: settings.get(c, "mode")) == 2
    assert await db.read(lambda c: settings.get(c, "missing", "default")) == "default"
    assert await db.read(settings.get_all) == {"mode": 2, "names": ["a", "ä"], "x": None}
    assert await db.write(lambda c: settings.delete(c, "x"))
    assert not await db.write(lambda c: settings.delete(c, "x"))


async def test_calibrations(db: Database) -> None:
    await db.write(lambda c: calibrations.save(c, "scale_1", {"reference_unit": 205.3}))
    await db.write(
        lambda c: calibrations.save(c, "scale_1", {"reference_unit": 206.0, "offset": 3})
    )
    await db.write(lambda c: calibrations.save(c, "meat_probe_1", {"type": "NTC 100K"}))
    assert await db.read(lambda c: calibrations.get(c, "scale_1")) == {
        "reference_unit": 206.0,
        "offset": 3,
    }
    assert await db.read(lambda c: calibrations.get(c, "scale_2")) is None
    assert list(await db.read(calibrations.get_all)) == ["meat_probe_1", "scale_1"]
    assert await db.write(lambda c: calibrations.delete(c, "meat_probe_1"))
    assert not await db.write(lambda c: calibrations.delete(c, "meat_probe_1"))
    assert list(await db.read(calibrations.get_all)) == ["scale_1"]


async def test_programs_crud(db: Database) -> None:
    phases = [Phase(24, mode=1, temperature=22.0, humidity=92.0, comment="Umröten"), Phase(None)]
    pid = await db.write(lambda c: programs.create(c, "Salami", phases, "klassisch", ts=10))
    other = await db.write(lambda c: programs.create(c, "Coppa", [Phase(12)], ts=10))

    salami = await db.read(lambda c: programs.get(c, pid))
    assert salami is not None
    assert (salami.name, salami.description, salami.phases) == (
        "Salami",
        "klassisch",
        tuple(phases),
    )
    assert [p.name for p in await db.read(programs.list_all)] == ["Coppa", "Salami"]

    await db.write(lambda c: programs.update(c, pid, "Salami", [Phase(48)], ts=20))
    updated = await db.read(lambda c: programs.get(c, pid))
    assert updated is not None
    assert updated.phases == (Phase(48),)
    assert (updated.created_at, updated.updated_at) == (10, 20)

    assert await db.write(lambda c: programs.delete(c, other))
    remaining = await db.read(
        lambda c: c.execute(
            "SELECT count(*) FROM program_phases WHERE program_id = ?", (other,)
        ).fetchone()[0]
    )
    assert remaining == 0  # phases are deleted with their program
    assert await db.read(lambda c: programs.get(c, other)) is None


async def test_program_names_are_unique_and_updates_need_an_existing_program(db: Database) -> None:
    await db.write(lambda c: programs.create(c, "Salami", []))
    with pytest.raises(sqlite3.IntegrityError):
        await db.write(lambda c: programs.create(c, "Salami", []))
    with pytest.raises(LookupError):
        await db.write(lambda c: programs.update(c, 12345, "x", []))


async def test_measurements_by_time_range(db: Database) -> None:
    def add_samples(conn: sqlite3.Connection) -> None:
        for ts in (100, 110, 120):
            history.add_measurement(
                conn, Measurement(ts=ts, temperature=14.0 + ts / 100, humidity=80.0)
            )

    await db.write(add_samples)
    rows = await db.read(lambda c: history.measurements(c, 105, 121))
    assert [m.ts for m in rows] == [110, 120]
    assert rows[0] == Measurement(ts=110, temperature=15.1, humidity=80.0)


async def test_relay_changes_keep_their_order(db: Database) -> None:
    def switch(conn: sqlite3.Connection) -> None:
        history.add_relay_change(conn, "cooling", True, "control", ts=50)
        history.add_relay_change(conn, "circulation_fan", True, "control", ts=50)
        history.add_relay_change(conn, "cooling", False, "control", ts=60)

    await db.write(switch)
    changes = await db.read(lambda c: history.relay_changes(c, 0, 100))
    assert [(c.relay, c.state) for c in changes] == [
        ("cooling", True),
        ("circulation_fan", True),
        ("cooling", False),
    ]


async def test_events_newest_first_and_acknowledge(db: Database) -> None:
    first = await db.write(lambda c: history.add_event(c, "a", "info", ts=1))
    await db.write(
        lambda c: history.add_event(c, "b", "alarm", "Sensor fehlt", {"sensor": "intern"}, ts=2)
    )
    events = await db.read(history.events)
    assert [e.kind for e in events] == ["b", "a"]
    assert events[0].data == {"sensor": "intern"}
    assert events[0].severity == "alarm"

    assert await db.write(lambda c: history.acknowledge_event(c, first, ts=3))
    assert not await db.write(lambda c: history.acknowledge_event(c, first, ts=4))
    open_events = await db.read(lambda c: history.events(c, unacknowledged_only=True))
    assert [e.kind for e in open_events] == ["b"]


async def test_invalid_severity_is_rejected(db: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        await db.write(lambda c: history.add_event(c, "x", "panic"))  # type: ignore[arg-type]


async def test_measurement_means_for_charts(db: Database) -> None:
    def write(conn: sqlite3.Connection) -> None:
        for i in range(30):
            if 10 <= i < 20:
                continue  # a gap of ten minutes
            history.add_measurement(
                conn, Measurement(1000 + 60 * i, temperature=float(i), humidity=None, meat_1=0.1)
            )

    await db.write(write)
    means = await db.read(lambda c: history.measurement_means(c, 1000, 1000 + 1800, 300))
    assert [m.ts for m in means] == [1120, 1420, 2320, 2620]  # mean time, the gap stays
    assert [m.temperature for m in means] == [2.0, 7.0, 22.0, 27.0]
    assert {m.humidity for m in means} == {None}
    assert {m.meat_1 for m in means} == {0.1}
    assert await db.read(lambda c: history.measurement_means(c, 0, 1000, 300)) == []
    with pytest.raises(ValueError, match="bucket_s"):
        await db.read(lambda c: history.measurement_means(c, 0, 10, 0))


async def test_relay_duty_for_charts(db: Database) -> None:
    def write(conn: sqlite3.Connection) -> None:
        history.add_relay_change(conn, "cooling", True, ts=950)  # on before the chart starts
        history.add_relay_change(conn, "cooling", False, ts=1150)
        history.add_relay_change(conn, "cooling", True, ts=1420)
        history.add_relay_change(conn, "heating", True, ts=1310)
        history.add_relay_change(conn, "heating", False, ts=1330)
        history.add_relay_change(conn, "uv", False, ts=900)

    await db.write(write)
    relays = ["cooling", "heating", "uv", "light"]
    duty = await db.read(lambda c: history.relay_duty(c, relays, 1000, 1950, 100))
    assert duty["cooling"] == [1.0, 0.5, 0.0, 0.0, 0.8, 1.0, 1.0, 1.0, 1.0, 1.0]
    assert duty["heating"] == [0.0, 0.0, 0.0, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    assert duty["uv"] == duty["light"] == [0.0] * 10
    assert await db.read(lambda c: history.relay_state_before(c, "cooling", 1150)) is True
    assert await db.read(lambda c: history.relay_state_before(c, "cooling", 1151)) is False
    with pytest.raises(ValueError, match="bucket_s"):
        await db.read(lambda c: history.relay_duty(c, relays, 0, 10, 0))


async def test_event_pages_and_acknowledge_all(db: Database) -> None:
    def write(conn: sqlite3.Connection) -> None:
        for i in range(5):
            history.add_event(conn, "x", "info", str(i), ts=100 - i)  # times out of order

    await db.write(write)
    page = await db.read(lambda c: history.event_page(c, limit=2))
    assert [e.message for e in page] == ["4", "3"]  # as stored, not by time
    after = await db.read(lambda c: history.event_page(c, limit=10, before_id=page[-1].id))
    assert [e.message for e in after] == ["2", "1", "0"]
    assert await db.write(lambda c: history.acknowledge_event(c, page[0].id, ts=200))
    unseen = await db.read(lambda c: history.event_page(c, unacknowledged_only=True))
    assert [e.message for e in unseen] == ["3", "2", "1", "0"]
    assert await db.write(lambda c: history.acknowledge_all(c, ts=300)) == 4
    assert await db.read(lambda c: history.event_page(c, unacknowledged_only=True)) == []
