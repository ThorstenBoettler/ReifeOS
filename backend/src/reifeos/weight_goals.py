# SPDX-License-Identifier: GPL-3.0-only
"""The target weight of what hangs on a scale, and when it will be reached (0.19.0).

**The rule.** Meat dries from the inside: the water has to find its way out, and that way
gets longer. The loss therefore grows with the square root of the time, not with the time
(diffusion). So the forecast draws a straight line through the last three days over the
square root of the time the piece hangs, and sees where it meets the target.

It was tried on the four pieces a Pi-Ager database had weighed (240 g to 5.3 kg, 14 to 39 %
loss), standing on every half day and asking for every later one:

* From the third day on it misses by 14 % of the time that is left (the median), four times
  out of five by 30 % at most. A straight line over the time itself misses by 33 % and is
  nearly always too early.
* In the first two days it is of no use: the surface dries at another pace. The first day
  never counts, and before :data:`FIRST_FORECAST_S` there is no date.
* Between :data:`EARLIEST` and :data:`LATEST` lay four of five real dates.

**What hangs there.** One value per hour is enough: the median of the hour, without the
times the scale was empty, so taking a piece down for a moment does not show. Drying is
slow; a weight that changes faster than :func:`same_piece` allows is another piece, or one
that was cut.
"""

import asyncio
import math
import sqlite3
import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import partial
from itertools import groupby, pairwise
from typing import Final, Literal

from reifeos.db import Database, settings
from reifeos.db._common import JsonValue

KEY: Final = "weight_goals"
"""In the settings: ``{"1": {"start_at": ..., "start_g": ..., "target_g": ...}}``."""
TOLD_KEY: Final = "weight_goals_told"
"""The same for the goals that need no message any more: everybody knows they are reached."""

HOUR_S: Final = 3600
DAY_S: Final = 86_400
COLUMNS: Final = {1: "weight_1", 2: "weight_2"}
"""Where the measurements of each scale are."""
EMPTY_SCALE_G: Final = 20.0
"""Below this nothing hangs on the scale (as in the report of a curing run)."""

WINDOW_S: Final = 3 * DAY_S
"""The forecast looks at the weights of this time: whole days, since every day has its rhythm."""
SETTLING_S: Final = DAY_S
"""The first day does not count."""
FIRST_FORECAST_S: Final = 2 * DAY_S
MIN_HOURS: Final = 12
"""Fewer weights than this in the window say nothing."""
HORIZON_S: Final = 365 * DAY_S
"""No date further away than this."""
EARLIEST: Final = 0.8
LATEST: Final = 1.4
"""The span of the forecast, as shares of the time that is left."""

SILENT_S: Final = 2 * HOUR_S
"""Without a weight for this long, nothing hangs there any more (or nobody weighs)."""
LOOK_BACK_S: Final = 180 * DAY_S
"""How far back to look for the day a piece was hung up."""
AWAY_S: Final = 7 * DAY_S
"""A scale that was empty for longer holds another piece, whatever it weighs."""
CHUNK_S: Final = AWAY_S
"""Read at a time; others get their turn in between (there is one reading connection)."""
KEEP_S: Final = 600.0
"""An outlook is good for this long: the weights hardly change in between."""
RECENT_S: Final = 6 * HOUR_S
"""A goal is worth a look if a weight of this time was down at the target; all others need no
calculation, which reads every weight since the start."""

HISTORY_POINTS: Final = 240
FORECAST_POINTS: Final = 40

type State = Literal["early", "forecast", "slow", "reached", "changed", "empty", "no_weight"]


@dataclass(frozen=True, slots=True)
class WeightGoal:
    start_at: int
    """When the piece was hung up."""
    start_g: float
    target_g: float


@dataclass(frozen=True, slots=True)
class Weight:
    ts: int
    grams: float


@dataclass(frozen=True, slots=True)
class Outlook:
    """What becomes of a goal. The times are unix seconds."""

    state: State
    """``early``: the first forecast comes at ``forecast_from``. ``forecast``: ``expected_at``
    holds. ``slow``: the weight does not go down, or not within a year. ``reached``:
    at ``reached_at``. ``changed``: at ``changed_at`` the weight jumped, the goal does not
    fit any more. ``empty``: nothing hangs there. ``no_weight``: the scale does not
    measure."""
    weight_g: float | None = None
    """The latest weight."""
    last_day_g: float | None = None
    """What the last 24 hours changed; negative: it got lighter."""
    forecast_from: int | None = None
    expected_at: int | None = None
    earliest_at: int | None = None
    latest_at: int | None = None
    reached_at: int | None = None
    changed_at: int | None = None
    changed_from_g: float | None = None
    changed_to_g: float | None = None
    history: list[Weight] = field(default_factory=list)
    forecast: list[Weight] = field(default_factory=list)
    """The way to the target, from now on."""


# --- storing ------------------------------------------------------------------------------


def _goal(value: JsonValue) -> WeightGoal | None:
    if not isinstance(value, dict):
        return None
    numbers = [value.get(name) for name in ("start_at", "start_g", "target_g")]
    if any(not isinstance(n, int | float) or isinstance(n, bool) for n in numbers):
        return None
    start_at, start_g, target_g = (float(n) for n in numbers if isinstance(n, int | float))
    return WeightGoal(int(start_at), start_g, target_g)


def load(conn: sqlite3.Connection, key: str = KEY) -> dict[int, WeightGoal]:
    """The goal of each scale (from 1) that has one."""
    stored = settings.get(conn, key, None)
    if not isinstance(stored, dict):
        return {}
    goals = {int(n): _goal(value) for n, value in stored.items() if n.isdecimal()}
    return {number: goal for number, goal in sorted(goals.items()) if goal is not None}


def save(conn: sqlite3.Connection, number: int, goal: WeightGoal | None, key: str = KEY) -> bool:
    """Store the goal of a scale, or remove it; returns whether anything changed."""
    goals = load(conn, key)
    if goals.get(number) == goal:
        return False
    if goal is None:
        del goals[number]
    else:
        goals[number] = goal
    value: dict[str, JsonValue] = {
        str(n): {"start_at": g.start_at, "start_g": g.start_g, "target_g": g.target_g}
        for n, g in goals.items()
    }
    settings.save(conn, {key: value})
    return True


# --- the weights --------------------------------------------------------------------------


def hourly(rows: Iterable[tuple[int, float]]) -> list[Weight]:
    """The median of every hour something hung on the scale; ``rows`` in order of time."""
    hours = []
    for _, group in groupby(rows, key=lambda row: row[0] // HOUR_S):
        measured = list(group)
        middle = measured[0][0] + (measured[-1][0] - measured[0][0]) // 2
        hours.append(Weight(middle, statistics.median(row[1] for row in measured)))
    return hours


def _read(conn: sqlite3.Connection, scale: int, start: int, end: int) -> list[Weight]:
    column = COLUMNS[scale]
    return hourly(
        (row[0], row[1])
        for row in conn.execute(
            f"SELECT ts, {column} FROM measurements "
            f"WHERE ts >= ? AND ts < ? AND {column} >= ? ORDER BY ts",
            (start, end, EMPTY_SCALE_G),
        )
    )


def _measured_since(conn: sqlite3.Connection, scale: int, start: int) -> bool:
    """Whether the scale said anything since ``start``, be it that it is empty."""
    column = COLUMNS[scale]
    query = f"SELECT 1 FROM measurements WHERE ts >= ? AND {column} IS NOT NULL LIMIT 1"
    return conn.execute(query, (start,)).fetchone() is not None


def _down_at(conn: sqlite3.Connection, scale: int, start: int, grams: float) -> bool:
    """Whether something of at most ``grams`` hung there since ``start``."""
    column = COLUMNS[scale]
    query = f"SELECT 1 FROM measurements WHERE ts >= ? AND {column} BETWEEN ? AND ? LIMIT 1"
    return conn.execute(query, (start, EMPTY_SCALE_G, grams)).fetchone() is not None


def same_piece(older: Weight, newer: Weight) -> bool:
    """Whether drying (or washing off the mould) can explain the difference."""
    if newer.ts - older.ts > AWAY_S:
        return False
    days = (newer.ts - older.ts) / DAY_S
    allowed = 10 + (0.05 + 0.04 * days) * max(older.grams, newer.grams)
    return abs(newer.grams - older.grams) <= allowed


def smoothed(weights: Sequence[Weight]) -> list[Weight]:
    """Each the median of itself and its neighbours: a single hour cannot stand out."""
    if len(weights) < 3:
        return list(weights)
    middle = [
        Weight(b.ts, statistics.median((a.grams, b.grams, c.grams)))
        for a, b, c in zip(weights, weights[1:], weights[2:], strict=False)
    ]
    return [weights[0], *middle, weights[-1]]


def piece_changes(weights: Sequence[Weight]) -> list[int]:
    """Where another piece hangs than at the weight before."""
    return [i for i, (a, b) in enumerate(pairwise(weights), 1) if not same_piece(a, b)]


# --- the forecast -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Line:
    """``grams = at_start + slope * sqrt(seconds since start)``"""

    start: int
    at_start: float
    slope: float

    def grams(self, ts: float) -> float:
        return self.at_start + self.slope * math.sqrt(max(ts - self.start, 0))

    def when(self, grams: float) -> float:
        """When it gets down to ``grams``; needs a slope below 0."""
        return self.start + max((grams - self.at_start) / self.slope, 0.0) ** 2


def _window(weights: Sequence[Weight]) -> list[Weight]:
    """What the forecast looks at."""
    begin = max(weights[0].ts + SETTLING_S, weights[-1].ts - WINDOW_S)
    return [weight for weight in weights if weight.ts >= begin]


def _fit(start: int, weights: Sequence[Weight]) -> _Line:
    roots = [math.sqrt(weight.ts - start) for weight in weights]
    slope, at_start = statistics.linear_regression(roots, [weight.grams for weight in weights])
    return _Line(start, at_start, slope)


def _thinned(weights: Sequence[Weight], points: int) -> list[Weight]:
    step = max(math.ceil(len(weights) / points), 1)
    kept = list(weights[::step])
    if kept and kept[-1] != weights[-1]:
        kept.append(weights[-1])
    return kept


def _last_day(weights: Sequence[Weight]) -> float | None:
    """The change of the last 24 hours, if there was a weight about 24 hours ago."""
    last = weights[-1]
    before = min(weights, key=lambda weight: abs(last.ts - DAY_S - weight.ts))
    return last.grams - before.grams if abs(last.ts - DAY_S - before.ts) <= SILENT_S else None


def _reached(weights: Sequence[Weight], goal: WeightGoal) -> int | None:
    return next((weight.ts for weight in weights if weight.grams <= goal.target_g), None)


def look_ahead(goal: WeightGoal, measured: Sequence[Weight], now: float) -> Outlook:
    """When the goal is reached, from the hourly weights since the piece hangs."""
    if not measured:
        return Outlook("empty")
    weights = smoothed(measured)
    changes = [index for index in piece_changes(weights) if index < len(weights) - 1]
    if changes:  # a jump in the last hour alone may be somebody leaning on it
        after = before = changes[-1]
        while before - 1 in changes:  # an hour with both pieces in it lies between them
            before -= 1
        return Outlook(
            "changed",
            weight_g=weights[-1].grams,
            reached_at=_reached(weights[: changes[0]], goal),
            changed_at=weights[after].ts,
            changed_from_g=weights[before - 1].grams,
            changed_to_g=weights[after].grams,
            history=_thinned(weights, HISTORY_POINTS),
        )
    if len(weights) > 1 and not same_piece(*weights[-2:]):
        weights.pop()

    last = weights[-1]
    # the last hour has no neighbour yet that confirms it: a hand under the piece is enough
    reached = _reached(weights[:-1], goal)
    outlook = partial(
        Outlook,
        weight_g=last.grams,
        last_day_g=_last_day(weights),
        history=_thinned(weights, HISTORY_POINTS),
    )
    if reached is not None:
        return outlook("reached", reached_at=reached)
    if now - last.ts > SILENT_S:
        return outlook("empty")

    window = _window(weights)
    hung = weights[0].ts
    early = hung + FIRST_FORECAST_S
    if window:
        early = max(early, window[0].ts + FIRST_FORECAST_S - SETTLING_S)
    if last.ts < early or len(window) < MIN_HOURS:
        # with too few weights in the window it takes some hours more
        soonest = last.ts + (MIN_HOURS - min(len(window), MIN_HOURS)) * HOUR_S
        return outlook("early", forecast_from=max(early, soonest))
    line = _fit(hung, window)
    if line.slope >= 0 or (when := line.when(goal.target_g)) - now > HORIZON_S:
        return outlook("slow")
    left = max(when - now, 0.0)
    expected = now + left
    return outlook(
        "forecast",
        expected_at=int(expected),
        earliest_at=int(now + EARLIEST * left),
        latest_at=int(now + LATEST * left),
        forecast=[
            Weight(int(ts), line.grams(ts))
            for ts in (now + left * i / FORECAST_POINTS for i in range(FORECAST_POINTS + 1))
        ],
    )


# --- in the service -----------------------------------------------------------------------


class WeightGoals:
    """The goals and their outlooks, for the API."""

    def __init__(self, db: Database, wall_clock: Callable[[], float]) -> None:
        self._db = db
        self._wall_clock = wall_clock
        self._lock = asyncio.Lock()
        """Several browsers asking at once wait for one calculation."""
        self._known: dict[int, tuple[WeightGoal, float, Outlook]] = {}

    async def outlooks(self, scales: int) -> dict[int, tuple[WeightGoal, Outlook]]:
        """Per scale with a goal, for the first ``scales`` scales."""
        async with self._lock:
            goals = await self._db.read(load)
            self._known = {n: known for n, known in self._known.items() if n in goals}
            return {
                number: (goal, await self._outlook(number, goal))
                for number, goal in goals.items()
                if 1 <= number <= scales
            }

    async def store(self, number: int, goal: WeightGoal | None) -> bool:
        """Store the goal of a scale, or remove it; returns whether anything changed.

        One that is reached already needs no message: whoever entered it sees that.
        """
        async with self._lock:
            if not await self._db.write(partial(save, number=number, goal=goal)):
                return False
            reached = goal is not None and (await self._outlook(number, goal)).state == "reached"
            await self._tell(number, goal if reached else None)
            return True

    async def newly_reached(self, scales: int) -> list[tuple[int, WeightGoal, Outlook]]:
        """The goals that are reached and not :meth:`told` yet."""
        async with self._lock:
            goals = await self._db.read(load)
            told = await self._db.read(partial(load, key=TOLD_KEY))
            since = int(self._wall_clock()) - RECENT_S
            found = []
            for number, goal in goals.items():
                if number > scales or told.get(number) == goal:
                    continue
                down = partial(_down_at, scale=number, start=since, grams=goal.target_g)
                if not await self._db.read(down):
                    continue
                outlook = await self._outlook(number, goal)
                if outlook.state == "reached":
                    found.append((number, goal, outlook))
            return found

    async def told(self, number: int, goal: WeightGoal) -> None:
        """There was a message about ``goal``; the next one needs another goal."""
        await self._tell(number, goal)

    async def _tell(self, number: int, goal: WeightGoal | None) -> None:
        await self._db.write(partial(save, number=number, goal=goal, key=TOLD_KEY))

    async def _outlook(self, number: int, goal: WeightGoal) -> Outlook:
        now = self._wall_clock()
        known = self._known.get(number)
        if known is not None and known[0] == goal and 0 <= now - known[1] < KEEP_S:
            return known[2]
        weights: list[Weight] = []
        begin = max(goal.start_at, int(now) - HORIZON_S)
        for start in range(begin, int(now) + 1, CHUNK_S):
            end = min(start + CHUNK_S, int(now) + 1)
            weights += await self._db.read(partial(_read, scale=number, start=start, end=end))
        outlook = look_ahead(goal, weights, now)
        if outlook.state == "empty":
            since = int(now) - SILENT_S
            if not await self._db.read(partial(_measured_since, scale=number, start=since)):
                outlook = Outlook("no_weight", weight_g=outlook.weight_g, history=outlook.history)
        self._known[number] = (goal, now, outlook)
        return outlook

    async def hanging(self, number: int, live: float | None) -> Weight | None:
        """Since when the piece on a scale hangs there, and what it weighed then.

        ``live`` is the weight right now: a piece that was just hung up counts at once.
        """
        now = int(self._wall_clock())
        if live is not None and live < EMPTY_SCALE_G:
            return None
        weights = [] if live is None else [Weight(now, live)]
        end = now + 1
        while end > now - LOOK_BACK_S:
            start = end - CHUNK_S
            hours = await self._db.read(partial(_read, scale=number, start=start, end=end))
            if not hours:
                break
            weights = hours + weights
            if now - weights[-1].ts > SILENT_S:
                return None
            steady = smoothed(weights)
            if changes := piece_changes(steady):
                return steady[changes[-1]]
            end = start
        return smoothed(weights)[0] if weights else None
