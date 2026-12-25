# SPDX-License-Identifier: GPL-3.0-only
"""What the report of a curing run says (``reifeos.report.data``)."""

import sqlite3
from datetime import datetime

import pytest

from reifeos.db import Database, history, program_runs, programs
from reifeos.db.programs import Phase
from reifeos.report import data
from reifeos.report.data import Report, collect, midnights
from reifeos.translate_en import PHRASES
from reportstory import DAY, HOUR, START, Story, salami

pytestmark = pytest.mark.usefixtures("berlin")

TWO_PHASES = (
    Phase(duration_hours=24, mode=4, temperature=15.0, humidity=80.0, comment="Reifen"),
    Phase(duration_hours=48, humidity=75.0),
)


async def report_of(
    db: Database, story: Story, *, now: float | None = None, switchings: bool = False
) -> Report:
    run_id = await db.write(story.tell)
    report = await collect(
        db,
        run_id,
        story.end if now is None else now,
        store_interval_s=story.every_s,
        switchings=switchings,
    )
    assert report is not None
    return report


def local(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d.%m. %H:%M")


# --- the run and its phases ---------------------------------------------------------------


async def test_a_finished_run(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=72, description="Kaliber 50"))
    assert (report.start, report.end) == (START, START + 3 * DAY)
    assert report.description == "Kaliber 50"
    assert [phase.state for phase in report.phases] == ["done", "done"]
    first, second = (phase.stretch for phase in report.phases)
    assert first is not None and second is not None
    # the first one from the start of the run, not from when the service picked it up
    assert (first.start, first.end) == (START, START + DAY)
    assert (second.start, second.end) == (START + DAY, START + 3 * DAY)
    assert first.extents["temperature"].count == 144
    assert first.extents["temperature"].mean == pytest.approx(15.0)
    assert first.extents["temperature"].low == pytest.approx(15 - 0.866, abs=0.001)
    assert second.extents["humidity"].count == 288
    assert "meat_1" not in first.extents
    assert report.gaps == []


async def test_what_a_phase_leaves_open_comes_from_the_one_before(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=72))
    second = report.phases[1].phase
    assert (second.mode, second.temperature, second.humidity) == (4, 15.0, 75.0)


async def test_days_end_at_midnight_on_the_pi(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=72))
    assert [local(day.stretch.start) for day in report.days] == [
        "01.12. 10:00",
        "02.12. 00:00",
        "03.12. 00:00",
        "04.12. 00:00",
    ]
    assert local(report.days[-1].stretch.end) == "04.12. 10:00"
    assert [day.phases for day in report.days] == [[1], [1, 2], [2], [2]]
    counts = [day.stretch.extents["temperature"].count for day in report.days]
    assert counts == [14 * 6, 24 * 6, 24 * 6, 10 * 6]


def test_midnights_when_the_clocks_change() -> None:
    begin = int(datetime(2027, 3, 27, 12).timestamp())
    days = midnights(begin, begin + 3 * DAY)
    assert [local(ts) for ts in days] == ["28.03. 00:00", "29.03. 00:00", "30.03. 00:00"]
    assert days[1] - days[0] == 23 * HOUR


async def test_a_run_that_is_going(db: Database) -> None:
    story = Story(TWO_PHASES, hours=30, end_reason=None)
    report = await report_of(db, story, now=story.end)
    assert report.run.running
    assert report.end == story.end
    assert [phase.state for phase in report.phases] == ["done", "current"]
    assert report.current is report.phases[1]


async def test_a_stopped_run(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=12, end_reason="stopped"))
    assert [phase.state for phase in report.phases] == ["stopped", "open"]
    assert report.phases[1].stretch is None


async def test_a_run_started_in_a_later_phase(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=48, first_phase=2))
    assert [phase.state for phase in report.phases] == ["skipped", "done"]
    assert report.current is report.phases[1]


async def test_a_run_that_just_began(db: Database) -> None:
    """The service has not picked it up, and there is no measurement yet."""
    run_id = await db.write(
        lambda conn: program_runs.start(conn, _program(conn), ts=START),
    )
    report = await collect(db, run_id, START)
    assert report is not None
    assert report.end == START + 1
    assert report.phases[0].state == "current"
    assert report.buckets == [] and report.duty == {} and report.scales() == []


def _program(conn: sqlite3.Connection) -> programs.Program:
    program = programs.get(conn, programs.create(conn, "Salami", TWO_PHASES))
    assert program is not None
    return program


async def test_a_deleted_program_leaves_its_report(db: Database) -> None:
    run_id = await db.write(Story(TWO_PHASES, hours=72, description="Kaliber 50").tell)
    await db.write(lambda conn: conn.execute("DELETE FROM programs"))
    report = await collect(db, run_id, START + 3 * DAY)
    assert report is not None
    assert report.run.program_name == "Salami"
    assert report.description == ""
    assert len(report.phases) == 2


async def test_there_is_no_such_run(db: Database) -> None:
    assert await collect(db, 7, START) is None


# --- measurements -------------------------------------------------------------------------


async def test_the_weight_and_its_loss(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=72))
    assert report.scales() == [0]
    first, last = report.first_weights[0], report.whole.weights[0]
    assert first == pytest.approx(1000, abs=0.5)
    assert last == pytest.approx(970, abs=0.5)
    assert report.loss(0, last) == pytest.approx(3.0, abs=0.05)
    assert report.loss(1, None) is None


async def test_a_piece_taken_down_for_a_moment_does_not_count(db: Database) -> None:
    def values(elapsed: int) -> dict[str, float]:
        taken_down = elapsed == 0 or elapsed >= 3 * DAY - 600
        return salami(elapsed) | ({"weight_1": 3.0} if taken_down else {})

    report = await report_of(db, Story(TWO_PHASES, hours=72, values=values))
    assert report.first_weights[0] == pytest.approx(1000, abs=0.5)
    assert report.whole.weights[0] == pytest.approx(970, abs=0.5)


async def test_an_empty_scale_is_not_in_the_report(db: Database) -> None:
    def values(elapsed: int) -> dict[str, float]:
        return salami(elapsed) | {"weight_1": 1.5, "weight_2": -2.0}

    report = await report_of(db, Story(TWO_PHASES, hours=72, values=values))
    assert report.scales() == []


async def test_a_gap_in_the_measurements(db: Database) -> None:
    story = Story(TWO_PHASES, hours=72, silent=(20 * HOUR, 30 * HOUR))
    report = await report_of(db, story)
    assert report.gaps == [(START + 20 * HOUR - 600, START + 30 * HOUR)]


async def test_no_measurements_at_all(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=72, silent=(0, 3 * DAY)))
    assert report.gaps == [(START, START + 3 * DAY)]
    assert report.buckets == []


async def test_the_points_of_the_charts(db: Database) -> None:
    report = await report_of(db, Story(TWO_PHASES, hours=72))
    assert report.bucket_s == 600  # not finer than the measurements
    assert len(report.buckets) == 432
    long = await report_of(db, Story([Phase(duration_hours=2400)], hours=2400, name="Schinken"))
    assert long.bucket_s == 18_000
    assert len(long.buckets) == data.CHART_POINTS
    assert long.buckets[0].means["temperature"] == pytest.approx(15.0)
    assert long.buckets[0].temperature == pytest.approx((14.134, 15.866), abs=0.001)


# --- relays -------------------------------------------------------------------------------


async def test_how_long_and_how_often_a_relay_was_on(db: Database) -> None:
    relays = [
        (-HOUR, "cooling", True),  # on already when the run began
        (HOUR, "cooling", False),
        (13 * HOUR, "cooling", True),  # over midnight
        (15 * HOUR, "cooling", False),
        (71 * HOUR, "cooling", True),  # and still at the end
    ]
    report = await report_of(db, Story(TWO_PHASES, hours=72, relays=relays), switchings=True)
    cooling = report.whole.relays["cooling"]
    assert (cooling.on_s, cooling.count) == (4 * HOUR, 2)
    per_day = [day.stretch.relays.get("cooling") for day in report.days]
    assert [(use.on_s / HOUR, use.count) if use else None for use in per_day] == [
        (2, 1),
        (1, 0),
        None,
        (1, 1),
    ]
    assert report.longest_s == {"cooling": 2 * HOUR}
    assert sum(report.duty["cooling"]) * report.bucket_s == pytest.approx(4 * HOUR)
    assert max(report.duty["cooling"]) == 1.0
    assert report.switchings is not None
    assert [(s.start - START, s.end - START) for s in report.switchings] == [
        (0, HOUR),
        (13 * HOUR, 15 * HOUR),
        (71 * HOUR, 72 * HOUR),
    ]


async def test_a_power_cut_ends_what_was_on(db: Database) -> None:
    """Nobody could write down that the relays went off; the last measurement tells it."""
    story = Story(
        TWO_PHASES,
        hours=72,
        silent=(20 * HOUR, 30 * HOUR),
        relays=[(19 * HOUR, "heating", True), (40 * HOUR, "heating", True)],
        events=[(30 * HOUR - 10, "service_started", "info", "ReifeOS 0.3.0 gestartet.")],
    )
    report = await report_of(db, story)
    heating = report.whole.relays["heating"]
    assert heating.on_s == HOUR - 600 + 32 * HOUR
    assert heating.count == 2


async def test_a_restart_without_a_gap(db: Database) -> None:
    story = Story(
        TWO_PHASES,
        hours=72,
        relays=[(19 * HOUR, "heating", True)],
        events=[(20 * HOUR, "service_started", "info", "ReifeOS 0.3.0 gestartet.")],
    )
    report = await report_of(db, story)
    assert report.whole.relays["heating"].on_s == HOUR


async def test_not_more_switchings_than_fit(db: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data, "MAX_SWITCHINGS", 3)
    relays = [(minute * 60, "humidifier", minute % 2 == 0) for minute in range(20)]
    report = await report_of(db, Story(TWO_PHASES, hours=72, relays=relays), switchings=True)
    assert report.switchings is not None
    assert (len(report.switchings), report.more_switchings) == (3, 7)
    assert report.whole.relays["humidifier"].count == 10


# --- events -------------------------------------------------------------------------------


async def test_the_events_of_the_run(db: Database) -> None:
    story = Story(
        TWO_PHASES,
        hours=72,
        events=[
            (-60, "climate_changed", "info", "vorher"),
            (HOUR, "login_blocked", "warning", "gehört nicht zum Fleisch"),
            (2 * HOUR, "defrost_started", "info", "Abtauen"),
            (3 * HOUR, "defrost_stopped", "info", "Abtauen fertig"),
            (4 * HOUR, "temperature_high", "alarm", "Zu warm: 18,0 °C"),
            (72 * HOUR + 10, "temperature_high", "alarm", "nachher"),
        ],
    )
    await db.write(
        lambda conn: history.add_event(
            conn, "program_stopped", "info", "der Lauf davor", {"run": 99}, ts=START + 1
        )
    )
    report = await report_of(db, story)
    assert [(notice.ts - START, notice.severity) for notice in report.notices] == [
        (4, "info"),
        (4 * HOUR, "alarm"),
        (DAY, "info"),
        (72 * HOUR + 3, "info"),  # the service reports the end a moment after it
    ]
    assert report.defrosts == 1
    assert report.more_notices == 0


async def test_a_failed_sensor_has_its_name(db: Database) -> None:
    def write(conn: sqlite3.Connection) -> None:
        history.add_event(
            conn,
            "sensor_failed",
            "alarm",
            "Der Bluetooth-Dienst antwortet nicht.",
            {"sensor": "climate"},
            ts=START + HOUR,
        )

    await db.write(write)
    report = await report_of(db, Story(TWO_PHASES, hours=72))
    assert report.notices[1].text == (
        "Sensor ausgefallen, Klimasensor: Der Bluetooth-Dienst antwortet nicht."
    )
    english = await collect(
        db, report.run.id, START + 72 * HOUR, store_interval_s=600, language="en"
    )
    assert english is not None
    assert english.notices[1].text == (
        "Sensor failed, climate sensor: The Bluetooth service does not answer."
    )


def test_every_sensor_has_a_name_in_both_languages() -> None:
    assert set(data.SENSOR_NAMES.values()) <= PHRASES.keys()


async def test_not_more_events_than_fit(db: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data, "MAX_EVENTS", 5)
    events: list[tuple[int, str, history.Severity, str]] = [
        (HOUR + i, "temperature_high", "alarm", str(i)) for i in range(10)
    ]
    report = await report_of(db, Story(TWO_PHASES, hours=72, events=events))
    assert (len(report.notices), report.more_notices) == (5, 8)
