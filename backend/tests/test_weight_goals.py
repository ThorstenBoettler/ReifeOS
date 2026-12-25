# SPDX-License-Identifier: GPL-3.0-only
"""Target weights: the forecast, what counts as the same piece, and the API (0.19.0)."""

import asyncio
import math
import sqlite3
from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path

import pytest

from apitest import START, CabinetApi, open_api, simulated_hardware
from reifeos import weight_goals
from reifeos.api.weight_goals import IN_THE_FUTURE, NOT_LIGHTER
from reifeos.control import settings as control_settings
from reifeos.db import Database, history, settings
from reifeos.db._common import JsonValue
from reifeos.db.database import connect
from reifeos.db.history import Measurement
from reifeos.db.migrate import load_migrations, migrate
from reifeos.weight_goals import (
    DAY_S,
    FIRST_FORECAST_S,
    HOUR_S,
    KEEP_S,
    Outlook,
    Weight,
    WeightGoal,
    hourly,
    look_ahead,
    piece_changes,
    smoothed,
)

HUNG = 1_790_000_000


def drying(start_g: float = 2000.0, share: float = 0.06) -> Callable[[float], float]:
    """Grams after so many days: ``share`` lost on the first day, then with the root."""
    return lambda days: start_g * (1 - share * math.sqrt(max(days, 0)))


def hours(
    grams: Callable[[float], float], days: float, start: int = HUNG, first: float = 0
) -> list[Weight]:
    """One weight per hour, with the small swing that every day has."""
    count = round((days - first) * 24)
    result = []
    for hour in range(count + 1):
        at = first + hour / 24
        swing = 0.001 * math.sin(at * 2 * math.pi)
        result.append(Weight(start + round(at * DAY_S), grams(at) * (1 + swing)))
    return result


def ahead(goal_g: float, weights: list[Weight], later_s: float = 0) -> Outlook:
    goal = WeightGoal(weights[0].ts, weights[0].grams, goal_g)
    return look_ahead(goal, weights, weights[-1].ts + later_s)


# --- the forecast -------------------------------------------------------------------------


@pytest.mark.parametrize("days", [3, 5, 9, 14])
def test_the_date_of_a_piece_that_dries_as_meat_does(days: int) -> None:
    grams = drying()
    # 25 % are lost after (0.25 / 0.06)² days
    reached = HUNG + (0.25 / 0.06) ** 2 * DAY_S
    outlook = ahead(1500, hours(grams, days))
    assert outlook.state == "forecast"
    assert outlook.expected_at is not None
    assert outlook.earliest_at is not None
    assert outlook.latest_at is not None
    left = reached - outlook.history[-1].ts
    assert abs(outlook.expected_at - reached) < 0.1 * left + HOUR_S
    assert outlook.earliest_at < outlook.expected_at < outlook.latest_at
    assert outlook.weight_g == pytest.approx(grams(days), rel=0.01)

    # the curve leads from now to the target
    first, last = outlook.forecast[0], outlook.forecast[-1]
    assert first.ts == outlook.history[-1].ts
    assert first.grams == pytest.approx(grams(days), rel=0.01)
    assert last.ts == outlook.expected_at
    assert last.grams == pytest.approx(1500, abs=1)


def test_a_straight_line_would_be_too_early() -> None:
    """The reason for the square root: the loss slows down."""
    weights = hours(drying(), 5)
    outlook = ahead(1500, weights)
    day_before = next(w for w in weights if w.ts >= weights[-1].ts - DAY_S)
    per_day = day_before.grams - weights[-1].grams
    straight = weights[-1].ts + (weights[-1].grams - 1500) / per_day * DAY_S
    assert outlook.expected_at is not None
    assert straight < outlook.expected_at - 3 * DAY_S


def test_the_first_two_days_have_no_date() -> None:
    outlook = ahead(1500, hours(drying(), 1.5))
    assert (outlook.state, outlook.expected_at) == ("early", None)
    assert outlook.forecast_from == HUNG + FIRST_FORECAST_S
    assert outlook.forecast == []
    assert ahead(1500, hours(drying(), 2)).state == "forecast"
    # hung up a moment ago
    assert ahead(1500, [Weight(HUNG, 2000)]).forecast_from == HUNG + FIRST_FORECAST_S


def test_after_a_long_gap_it_takes_a_day_again() -> None:
    before = hours(drying(), 4)
    outlook = ahead(1500, before + hours(drying(), 9.5, first=9))
    assert outlook.state == "early"
    assert outlook.forecast_from == HUNG + 10 * DAY_S
    assert ahead(1500, before + hours(drying(), 10.1, first=9)).state == "forecast"


def test_no_date_while_the_weight_does_not_go_down() -> None:
    steady = hours(lambda days: 1800 + days, 8)
    assert ahead(1500, steady).state == "slow"
    # or if it would take more than a year
    crawling = hours(lambda days: 1800 - 2 * math.sqrt(days), 8)
    outlook = ahead(1500, crawling)
    assert (outlook.state, outlook.expected_at) == ("slow", None)
    assert outlook.weight_g == pytest.approx(1794, abs=3)


def test_reached_stays_reached() -> None:
    weights = hours(drying(), 20)
    outlook = ahead(1500, weights)
    assert outlook.state == "reached"
    assert outlook.reached_at == pytest.approx(HUNG + (0.25 / 0.06) ** 2 * DAY_S, abs=DAY_S / 2)
    # also when it was taken down since
    later = ahead(1500, weights, later_s=5 * DAY_S)
    assert (later.state, later.reached_at) == ("reached", outlook.reached_at)
    # a single hour below does not count: somebody lifted it
    dip = hours(drying(), 5)
    dip[60] = Weight(dip[60].ts, 1400)
    assert ahead(1500, dip).state == "forecast"
    # nor does the last one, until the next hour confirms it
    weights = hours(lambda _: 1502, 5)
    weights.append(Weight(weights[-1].ts + HOUR_S, 1495))
    assert ahead(1500, weights).state != "reached"
    weights.append(Weight(weights[-1].ts + HOUR_S, 1495))
    outlook = ahead(1500, weights)
    assert (outlook.state, outlook.reached_at) == ("reached", weights[-2].ts)


def test_nothing_hangs_there() -> None:
    assert ahead(1500, hours(drying(), 5), later_s=3 * HOUR_S).state == "empty"
    assert look_ahead(WeightGoal(HUNG, 2000, 1500), [], HUNG + 60) == Outlook("empty")


def test_the_last_24_hours() -> None:
    grams = drying()
    outlook = ahead(1500, hours(grams, 6))
    assert outlook.last_day_g == pytest.approx(grams(6) - grams(5), abs=1)
    assert ahead(1500, hours(grams, 0.5)).last_day_g is None


# --- the same piece -----------------------------------------------------------------------


def test_another_piece_on_the_scale() -> None:
    old = hours(drying(), 5)
    new = hours(drying(2600), 3, start=old[-1].ts + HOUR_S)
    between = Weight(old[-1].ts + HOUR_S // 2, 2100)  # an hour with both of them in it
    outlook = ahead(1500, [*old, between, *new])
    assert outlook.state == "changed"
    assert outlook.changed_at == new[0].ts
    assert outlook.changed_from_g == pytest.approx(old[-1].grams, rel=0.01)
    assert outlook.changed_to_g == pytest.approx(2600, rel=0.02)
    assert outlook.reached_at is None
    assert outlook.expected_at is None


def test_another_piece_after_the_goal_was_reached() -> None:
    old = hours(drying(), 20)
    outlook = ahead(1500, old + hours(drying(), 3, start=old[-1].ts + DAY_S))
    assert outlook.state == "changed"
    assert outlook.reached_at is not None


def test_a_part_cut_off_is_a_change() -> None:
    whole = hours(drying(), 5)
    rest = hours(lambda days: 1150.0, 1, start=whole[-1].ts + HOUR_S)
    outlook = ahead(1200, whole + rest)
    assert (outlook.state, outlook.reached_at) == ("changed", None)


def test_washing_and_leaning_are_not_a_change() -> None:
    weights = hours(drying(), 6)
    weights[70] = Weight(weights[70].ts, 2900)
    # washed off the mould on day 4: 3 % water
    weights = [Weight(w.ts, w.grams * 1.03) if 96 <= i < 110 else w for i, w in enumerate(weights)]
    assert ahead(1500, weights).state == "forecast"
    # a jump in the last hour may be somebody at the cabinet: it waits for the next one
    leaning = [*weights, Weight(weights[-1].ts + HOUR_S, 2900)]
    outlook = ahead(1500, leaning)
    assert outlook.state == "forecast"
    assert outlook.weight_g is not None
    assert outlook.weight_g < 1800


def test_a_week_without_the_piece_is_another_piece() -> None:
    first, second = Weight(HUNG, 1500), Weight(HUNG + 8 * DAY_S, 1490)
    assert piece_changes([first, second]) == [1]
    assert piece_changes([first, Weight(HUNG + 3 * DAY_S, 1400)]) == []


def test_an_hour_is_its_median() -> None:
    hour = HUNG // HOUR_S * HOUR_S
    rows = [(hour + 60 * minute, 1500.0) for minute in range(60)]
    rows[10:14] = [(ts, 30.0) for ts, _ in rows[10:14]]  # taken off for a moment
    rows += [(hour + HOUR_S + 60 * minute, 1499.0) for minute in range(5)]
    assert hourly(rows) == [
        Weight(hour + 1770, 1500.0),
        Weight(hour + HOUR_S + 120, 1499.0),
    ]
    assert smoothed([]) == []


# --- the API ------------------------------------------------------------------------------


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db, hardware=simulated_hardware(scales=2)) as api:
        yield api


async def weigh(
    api: CabinetApi, weights: Iterable[tuple[float, float]], every_s: int = 600, scale: int = 1
) -> None:
    """Store measurements: ``(days before now, grams)``, each held until the next one."""
    points = [(round(START - days * DAY_S), grams) for days, grams in weights]

    def store(conn: sqlite3.Connection) -> None:
        ends = [ts for ts, _ in points[1:]] + [int(START)]
        for (ts, grams), end in zip(points, ends, strict=True):
            for at in range(ts, max(end, ts + 1), every_s):
                measured = Measurement(ts=at, **{f"weight_{scale}": grams})
                history.add_measurement(conn, measured)

    await api.db.write(store)


async def hang(api: CabinetApi, days: int = 6, start_g: float = 2000) -> None:
    """A piece that was hung up ``days`` ago and dried since, on scale 1."""
    grams = drying(start_g)
    await weigh(api, [(days - h / 24, grams(h / 24)) for h in range(days * 24)])
    api.cabinet.core.status.weights = (grams(days), None)


async def test_a_goal_and_its_date(api: CabinetApi) -> None:
    assert (await api.client.get("/api/weight-goals")).json() == []
    await weigh(api, [(8, 5.0)])  # empty before
    await hang(api)

    start = (await api.client.get("/api/weight-goals/1/start")).json()
    assert start["start_at"] == pytest.approx(START - 6 * DAY_S, abs=HOUR_S)
    assert start["start_g"] == pytest.approx(2000, abs=30)

    body = {**start, "target_g": 1500}
    response = await api.client.put("/api/weight-goals/1", json=body)
    assert response.status_code == 200, response.text
    [goal] = response.json()
    assert (goal["number"], goal["start_g"], goal["target_g"]) == (1, start["start_g"], 1500)
    assert goal["state"] == "forecast"
    reached = START + ((0.25 / 0.06) ** 2 - 6) * DAY_S
    assert goal["expected_at"] == pytest.approx(reached, abs=1.5 * DAY_S)
    assert goal["earliest_at"] < goal["expected_at"] < goal["latest_at"]
    assert goal["last_day_g"] == pytest.approx(-25, abs=5)
    assert len(goal["history"]["ts"]) == len(goal["history"]["grams"]) > 100
    assert goal["forecast"]["grams"][-1] == pytest.approx(1500, abs=1)
    assert (await api.client.get("/api/weight-goals")).json() == [goal]

    [event] = await api.events("weight_goal_changed")
    assert event.message.startswith("Zielgewicht für Waage 1: 1500 g, 2")
    assert event.data["target_g"] == 1500
    page = (await api.client.get("/api/events")).json()
    english = next(e["message_en"] for e in page if e["kind"] == "weight_goal_changed")
    assert english.startswith("Target weight for scale 1: 1500 g, 2")

    # the same once more changes nothing
    await api.client.put("/api/weight-goals/1", json=body)
    assert len(await api.events("weight_goal_changed")) == 1

    assert (await api.client.delete("/api/weight-goals/1")).json() == []
    assert (await api.client.delete("/api/weight-goals/1")).json() == []
    assert [e.message for e in await api.events("weight_goal_changed")][1:] == [
        "Kein Zielgewicht mehr für Waage 1"
    ]


async def test_a_new_piece_counts_at_once(api: CabinetApi) -> None:
    await hang(api)
    api.cabinet.core.status.weights = (2600.0, None)
    start = (await api.client.get("/api/weight-goals/1/start")).json()
    assert start == {"start_at": START, "start_g": 2600.0}


async def test_nothing_on_the_scale(api: CabinetApi) -> None:
    nothing = {"start_at": None, "start_g": None}
    assert (await api.client.get("/api/weight-goals/1/start")).json() == nothing
    await weigh(api, [(6, 1500.0), (3, 2.0)])
    assert (await api.client.get("/api/weight-goals/1/start")).json() == nothing
    api.cabinet.core.status.weights = (2.0, None)
    assert (await api.client.get("/api/weight-goals/1/start")).json() == nothing

    # weighed in the kitchen, to be hung up soon
    body = {"start_at": int(START), "start_g": 1800, "target_g": 1200}
    [goal] = (await api.client.put("/api/weight-goals/1", json=body)).json()
    assert goal["state"] == "empty"
    # and the scale of a piece that was taken down says nothing any more
    body["start_at"] = int(START - 6 * DAY_S)
    body["start_g"] = 1600
    [goal] = (await api.client.put("/api/weight-goals/1", json=body)).json()
    assert goal["state"] == "empty"


async def test_a_scale_that_does_not_measure(api: CabinetApi) -> None:
    await weigh(api, [(6, 1500.0)], every_s=600)
    api.wall.now = START + DAY_S
    body = {"start_at": int(START - 6 * DAY_S), "start_g": 1600, "target_g": 1200}
    [goal] = (await api.client.put("/api/weight-goals/1", json=body)).json()
    assert (goal["state"], goal["weight_g"]) == ("no_weight", 1500.0)


async def test_the_date_is_kept_for_ten_minutes(
    api: CabinetApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    await hang(api)
    body = {"start_at": int(START - 6 * DAY_S), "start_g": 2000, "target_g": 1500}
    [goal] = (await api.client.put("/api/weight-goals/1", json=body)).json()
    calls = []

    def counted(goal: WeightGoal, weights: list[Weight], now: float) -> Outlook:
        calls.append(goal)
        return look_ahead(goal, weights, now)

    monkeypatch.setattr(weight_goals, "look_ahead", counted)
    assert (await api.client.get("/api/weight-goals")).json() == [goal]
    assert calls == []
    # another target is calculated at once
    await api.client.put("/api/weight-goals/1", json={**body, "target_g": 1400})
    assert len(calls) == 1
    api.wall.now += KEEP_S
    await api.client.get("/api/weight-goals")
    assert len(calls) == 2


# --- the message --------------------------------------------------------------------------

GOAL = {"start_at": int(START - 6 * DAY_S), "start_g": 2000, "target_g": 1700}
"""``hang`` is at 1706 g after its six days."""


async def dry_on(api: CabinetApi, hours: int, grams: float) -> None:
    """The wall clock and the weight of scale 1 go on."""
    begin = api.wall.now

    def store(conn: sqlite3.Connection) -> None:
        for at in range(int(begin), int(begin + hours * HOUR_S), 600):
            history.add_measurement(conn, Measurement(ts=at, weight_1=grams))

    await api.db.write(store)
    api.wall.now = begin + hours * HOUR_S


async def told(api: CabinetApi) -> list[str]:
    await api.cabinet.tell_reached_goals()
    return [event.message for event in await api.events("weight_goal_reached")]


async def test_a_reached_goal_is_told_once(api: CabinetApi) -> None:
    await hang(api)
    await api.client.put("/api/weight-goals/1", json=GOAL)
    assert await told(api) == []
    await dry_on(api, 1, 1698)
    assert await told(api) == []  # the next hour has to confirm it
    await dry_on(api, 2, 1698)
    message = (
        "Das Stück an Waage 1 wiegt noch 1698 g, 15,1 % weniger als am Anfang. "
        "Das Zielgewicht war 1700 g."
    )
    assert await told(api) == [message]
    [event] = await api.events("weight_goal_reached")
    assert event.severity == "info"
    assert (event.data["scale"], event.data["weight_g"]) == (1, 1698)

    # not again, neither later nor after a restart
    await dry_on(api, 3, 1690)
    assert await told(api) == [message]
    api.cabinet.goals = weight_goals.WeightGoals(api.db, api.wall)
    assert await told(api) == [message]

    # a lower one is a new goal
    await api.client.put("/api/weight-goals/1", json={**GOAL, "target_g": 1600})
    assert await told(api) == [message]
    await dry_on(api, 3, 1599)
    assert len(await told(api)) == 2


async def test_a_goal_that_is_reached_when_entered_is_not_told(api: CabinetApi) -> None:
    await hang(api)
    [goal] = (await api.client.put("/api/weight-goals/1", json={**GOAL, "target_g": 1800})).json()
    assert goal["state"] == "reached"
    assert await told(api) == []
    # nor if only its start is corrected afterwards
    await api.client.put("/api/weight-goals/1", json={**GOAL, "start_g": 2050, "target_g": 1800})
    assert await told(api) == []
    await api.client.delete("/api/weight-goals/1")
    assert await told(api) == []


async def test_a_goal_far_away_costs_no_calculation(
    api: CabinetApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    await hang(api)
    await api.client.put("/api/weight-goals/1", json={**GOAL, "target_g": 1500})
    api.wall.now += KEEP_S

    def never(*_: object) -> Outlook:
        raise AssertionError("calculated")

    monkeypatch.setattr(weight_goals, "look_ahead", never)
    assert await told(api) == []


async def test_the_service_looks_every_ten_minutes(
    api: CabinetApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    real_sleep = asyncio.sleep

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) > 1:
            raise asyncio.CancelledError
        await real_sleep(0)

    await hang(api)
    await api.client.put("/api/weight-goals/1", json=GOAL)
    await dry_on(api, 3, 1690)
    monkeypatch.setattr("reifeos.cabinet.asyncio.sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await api.cabinet.watch_weight_goals()
    monkeypatch.undo()
    assert waits == [KEEP_S, KEEP_S]
    assert len(await api.events("weight_goal_reached")) == 1


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            {"power_failed": ["pushover", "email"], "sensor_failed": ["email", "webpush"]},
            ["email", "pushover", "webpush"],
        ),
        ({}, None),
        (None, None),
    ],
)
def test_the_channels_in_use_get_the_message(
    tmp_path: Path, before: dict[str, JsonValue] | None, after: list[str] | None
) -> None:
    conn = connect(tmp_path / "alt.sqlite3")
    try:
        migrate(conn, load_migrations()[:9])
        if before is not None:
            settings.save(conn, {"notifications": {"events": before}}, 100)
        migrate(conn)
        setup = control_settings.load(conn)
        assert setup.notifications_problem == ""
        if before is None:
            assert setup.notifications is None
            return
        assert setup.notifications is not None
        events = setup.notifications.model_dump(mode="json")["events"]
        assert events == before | ({} if after is None else {"weight_goal_reached": after})
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"target_g": 1600}, NOT_LIGHTER),
        ({"target_g": 1700}, NOT_LIGHTER),
        ({"start_at": int(START) + 3600}, IN_THE_FUTURE),
        ({"target_g": 0}, None),
        ({"start_g": None}, None),
    ],
)
async def test_a_goal_that_makes_no_sense(
    api: CabinetApi, body: dict[str, object], reason: str | None
) -> None:
    good = {"start_at": int(START - DAY_S), "start_g": 1600, "target_g": 1200}
    response = await api.client.put("/api/weight-goals/1", json={**good, **body})
    assert response.status_code == 422
    if reason is not None:
        assert response.json()["detail"] == reason
    assert (await api.client.get("/api/weight-goals")).json() == []


async def test_both_scales_and_one_that_is_gone(db: Database) -> None:
    body = {"start_at": int(START - DAY_S), "start_g": 1600, "target_g": 1200}
    async with open_api(db, hardware=simulated_hardware(scales=2)) as api:
        await api.client.put("/api/weight-goals/2", json=body)
        both = (await api.client.put("/api/weight-goals/1", json=body)).json()
        assert [goal["number"] for goal in both] == [1, 2]
        assert (await api.client.put("/api/weight-goals/3", json=body)).status_code == 422
        api.cabinet.core.hardware = simulated_hardware(scales=1)
        assert [g["number"] for g in (await api.client.get("/api/weight-goals")).json()] == [1]
        refused = await api.client.put("/api/weight-goals/2", json=body)
        assert refused.status_code == 409
        assert refused.json()["detail"] == "Waage 2 gibt es nicht, nur 1 bis 1."
        assert (await api.client.get("/api/weight-goals/2/start")).json()["start_at"] is None


async def test_unreadable_goals_do_not_count(db: Database) -> None:
    good = {"start_at": 5, "start_g": 1600, "target_g": 1200.5}
    stored = {"1": good, "2": {**good, "start_g": "viel"}, "x": good, "3": 7}
    await db.write(lambda conn: settings.save(conn, {weight_goals.KEY: stored}))  # type: ignore[dict-item]
    assert await db.read(weight_goals.load) == {1: WeightGoal(5, 1600.0, 1200.5)}
    await db.write(lambda conn: settings.save(conn, {weight_goals.KEY: [1]}))
    assert await db.read(weight_goals.load) == {}
