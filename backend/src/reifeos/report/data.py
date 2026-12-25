# SPDX-License-Identifier: GPL-3.0-only
"""What the report of a curing run says, gathered from the database.

A run takes weeks: tens of thousands of measurements and switchings. The database does the
sums, a day at a time, and hands over only the results. Between two of these short reads
others get their turn (the aging program, the browsers), since the service has one reading
connection; the control itself never waits for the database at all.

The phases have no table of their own for when they began; the events of the run tell it
(``program_started``, ``program_phase``), see :mod:`reifeos.control.program_runner`.
"""

import bisect
import math
import sqlite3
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from itertools import pairwise
from typing import Final, Literal

from reifeos.db import Database, history, program_runs, programs
from reifeos.db._common import JsonValue
from reifeos.db.history import Event, Severity
from reifeos.db.program_runs import ProgramRun
from reifeos.db.programs import Phase
from reifeos.hardware import Relay
from reifeos.notify.routing import EVENT_TITLES
from reifeos.report.words import Words
from reifeos.translate import Language, event_text, phrase_text

PROBES: Final = ("meat_1", "meat_2", "meat_3", "meat_4")
WEIGHTS: Final = ("weight_1", "weight_2")
EXTENT_COLUMNS: Final = (
    "temperature",
    "humidity",
    *PROBES,
    "setpoint_temperature",
    "setpoint_humidity",
)
"""Measurements with mean, lowest and highest value per phase and day."""
CHART_MEANS: Final = (
    "temperature",
    "humidity",
    "temperature_ext",
    "humidity_ext",
    "setpoint_temperature",
    "setpoint_humidity",
    *PROBES,
    *WEIGHTS,
)
CHART_POINTS: Final = 480
"""Points across a chart: about one per printed third of a millimetre."""
WEIGHT_SPAN_S: Final = 3600
"""A weight is the middle one of an hour, so that taking a piece down for a moment does
not show."""
EMPTY_SCALE_G: Final = 20.0
"""Below this nothing hangs on the scale."""
MIN_GAP_S: Final = 600
"""No measurement for longer than this is a gap worth telling."""
MAX_EVENTS: Final = 1000
MAX_SWITCHINGS: Final = 20_000

UNRELATED_EVENTS: Final = frozenset(
    {
        "login_blocked",
        "password_set",
        "user_added",
        "user_changed",
        "user_removed",
        "api_unavailable",
        "network_changed",
        "backup_started",
        "backup_finished",
        "backup_failed",
        "notification_failed",
        "notifications_changed",
        "push_device_gone",
        "credentials_unreadable",
        "display_firmware_started",
        "display_firmware_finished",
        "display_firmware_failed",
        "timelapse_started",
        "timelapse_stopped",
        "timelapse_failed",
        "update_available",
        "update_started",
        "update_finished",
        "update_failed",
        "update_rolled_back",
        "restore_started",
        "restore_finished",
        "restore_failed",
        "restore_rolled_back",
    }
)
"""Events that say nothing about the meat."""
DEFROST_STARTED: Final = "defrost_started"
ROUTINE_EVENTS: Final = frozenset({DEFROST_STARTED, "defrost_stopped"})
"""Several times a day; the report counts them instead of listing them."""
SENSOR_NAMES: Final[dict[Language, dict[str, str]]] = {
    "de": {
        "climate": "Klimasensor",
        "climate_external": "Außensensor",
        "meat_probes": "Fleischfühler",
        "scale_1": "Waage 1",
        "scale_2": "Waage 2",
        "current_sensor": "Stromsensor",
        "inputs": "Schalter und USV",
    },
    "en": {
        "climate": "climate sensor",
        "climate_external": "outside sensor",
        "meat_probes": "meat probes",
        "scale_1": "scale 1",
        "scale_2": "scale 2",
        "current_sensor": "current sensor",
        "inputs": "switch and UPS",
    },
}

type PhaseState = Literal["done", "current", "stopped", "skipped", "open"]


@dataclass(slots=True)
class Extent:
    """Mean, lowest and highest value of a measurement over a stretch of time."""

    count: int = 0
    total: float = 0.0
    low: float = math.inf
    high: float = -math.inf

    @property
    def mean(self) -> float:
        return self.total / self.count

    def add(self, other: "Extent") -> None:
        self.count += other.count
        self.total += other.total
        self.low = min(self.low, other.low)
        self.high = max(self.high, other.high)


@dataclass(slots=True)
class RelayUse:
    on_s: float = 0.0
    count: int = 0
    """How often it was switched on."""

    def add(self, other: "RelayUse") -> None:
        self.on_s += other.on_s
        self.count += other.count


@dataclass(slots=True)
class Stretch:
    """What happened between ``start`` and ``end``: a phase, a day or the whole run."""

    start: int
    end: int
    extents: dict[str, Extent] = field(default_factory=dict)
    """Only measurements with at least one value."""
    weights: tuple[float | None, float | None] = (None, None)
    """At the end, in grams."""
    relays: dict[str, RelayUse] = field(default_factory=dict)

    @property
    def length_s(self) -> int:
        return self.end - self.start

    def add(self, later: "Stretch") -> None:
        """Take in the stretch that follows."""
        self.end = later.end
        for name, extent in later.extents.items():
            self.extents.setdefault(name, Extent()).add(extent)
        first, second = self.weights
        self.weights = (
            first if later.weights[0] is None else later.weights[0],
            second if later.weights[1] is None else later.weights[1],
        )
        for name, use in later.relays.items():
            self.relays.setdefault(name, RelayUse()).add(use)


@dataclass(slots=True)
class PhaseReport:
    number: int
    phase: Phase
    """As planned, with the values it left open taken from the phase before."""
    state: PhaseState
    stretch: Stretch | None
    """``None`` for a phase that did not run."""


@dataclass(slots=True)
class DayReport:
    phases: list[int]
    stretch: Stretch


@dataclass(frozen=True, slots=True)
class Bucket:
    """One point of the charts."""

    ts: float
    means: dict[str, float]
    temperature: tuple[float, float] | None
    """Lowest and highest."""
    humidity: tuple[float, float] | None


@dataclass(frozen=True, slots=True)
class Switching:
    """A relay was on from ``start`` to ``end``."""

    relay: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Notice:
    ts: int
    severity: Severity
    text: str


@dataclass(slots=True)
class Report:
    run: ProgramRun
    description: str
    created: int
    words: Words
    """The language it is written in."""
    whole: Stretch
    first_weights: tuple[float | None, float | None]
    phases: list[PhaseReport]
    days: list[DayReport]
    bucket_s: int
    buckets: list[Bucket]
    duty: dict[str, list[float]]
    """Per relay that was on at all: the share of each ``bucket_s`` it was on."""
    longest_s: dict[str, int]
    defrosts: int
    gaps: list[tuple[int, int]]
    """From the last measurement before to the first one after."""
    notices: list[Notice]
    more_notices: int
    """Left out, because there are too many."""
    switchings: list[Switching] | None
    """Every single one, if asked for."""
    more_switchings: int

    @property
    def start(self) -> int:
        return self.whole.start

    @property
    def end(self) -> int:
        """When it ended; now, while it runs."""
        return self.whole.end

    @property
    def current(self) -> PhaseReport | None:
        """The last phase it reached."""
        reached = [phase for phase in self.phases if phase.stretch is not None]
        return reached[-1] if reached else None

    def scales(self) -> list[int]:
        """The scales something hung on, from 0."""
        stretches = [day.stretch for day in self.days]
        return [
            index
            for index in range(len(WEIGHTS))
            if any(
                (weight := weights[index]) is not None and weight >= EMPTY_SCALE_G
                for weights in (self.first_weights, *(s.weights for s in stretches))
            )
        ]

    def loss(self, index: int, weight: float | None) -> float | None:
        """Percent the piece on scale ``index`` has lost when it weighs ``weight``."""
        first = self.first_weights[index]
        if first is None or weight is None or first < EMPTY_SCALE_G:
            return None
        return (first - weight) / first * 100


# --- the run and its phases ---------------------------------------------------------------


def _number(value: JsonValue) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def phase_starts(run: ProgramRun, events: Iterable[Event]) -> dict[int, int]:
    """Phase (from 1) -> when it began, for every phase the run reached."""
    starts: dict[int, int] = {}
    for event in events:
        number = _number(event.data.get("phase"))
        if number is not None and event.kind.startswith("program_"):
            starts.setdefault(number, event.ts)
    if not starts and run.end_reason != "failed":
        starts[min(run.start_phase, len(run.phases))] = run.started_at
    if starts:  # the service takes a few seconds to pick a run up
        starts[min(starts)] = run.started_at
    return starts


def _filled(phase: Phase, before: Phase | None) -> Phase:
    """``phase`` with the values it leaves open as the phase before set them."""
    if before is None:
        return phase

    def value[T](own: T | None, earlier: T | None) -> T | None:
        return earlier if own is None else own

    return Phase(
        duration_hours=phase.duration_hours,
        mode=value(phase.mode, before.mode),
        temperature=value(phase.temperature, before.temperature),
        humidity=value(phase.humidity, before.humidity),
        circulation_duration_s=value(phase.circulation_duration_s, before.circulation_duration_s),
        circulation_period_s=value(phase.circulation_period_s, before.circulation_period_s),
        exhaust_duration_s=value(phase.exhaust_duration_s, before.exhaust_duration_s),
        exhaust_period_s=value(phase.exhaust_period_s, before.exhaust_period_s),
        comment=phase.comment,
    )


def _phases(
    run: ProgramRun, starts: dict[int, int], stretches: Sequence[Stretch]
) -> list[PhaseReport]:
    reached = sorted(starts)
    ends = dict(zip(reached, [starts[n] for n in reached[1:]], strict=False))
    result: list[PhaseReport] = []
    before: Phase | None = None
    for number, phase in enumerate(run.phases, 1):
        if number not in starts:
            skipped = bool(reached) and number < reached[-1]
            result.append(PhaseReport(number, phase, "skipped" if skipped else "open", None))
            continue
        before = _filled(phase, before)
        begin, until = starts[number], ends.get(number)
        inside = [s for s in stretches if s.start >= begin and (until is None or s.end <= until)]
        stretch = Stretch(begin, begin if until is None else until)
        for part in inside:
            stretch.add(part)
        state: PhaseState = "done"
        if until is None and run.end_reason != "finished":
            state = "current" if run.running else "stopped"
        result.append(PhaseReport(number, before, state, stretch))
    return result


def _run_events(conn: sqlite3.Connection, run: ProgramRun, end: int) -> list[Event]:
    """The events from the start of the run to its end, oldest first.

    The service reports the end of a run a moment after it, so the run's own events count
    for a minute longer; those of the run before or after it do not count at all.
    """
    events = []
    for event in history.events_between(conn, run.started_at, end + 60):
        if event.kind.startswith("program_"):
            if event.data.get("run") == run.id:
                events.append(event)
        elif event.ts <= end:
            events.append(event)
    return events


def _notice(event: Event, language: Language) -> Notice:
    title = EVENT_TITLES.get(event.kind)
    text = event.message
    if language == "en":
        title, text = title and phrase_text(title), event_text(event.kind, text)
    if event.kind in ("sensor_failed", "sensor_recovered"):
        sensor = str(event.data.get("sensor", ""))
        title = f"{title}, {SENSOR_NAMES[language].get(sensor, sensor)}"
        text = f"{title}: {text}" if text else title
    elif event.kind == "task_crashed":
        text = f"{title}: {text}"
    return Notice(event.ts, event.severity, text or title or event.kind)


# --- measurements -------------------------------------------------------------------------


def midnights(start: int, end: int) -> list[int]:
    """The beginnings of the days between ``start`` and ``end``, in the Pi's time zone."""
    result = []
    day = datetime.fromtimestamp(start).replace(hour=0, minute=0, second=0) + timedelta(days=1)
    while (ts := int(day.timestamp())) < end:
        if ts > start:
            result.append(ts)
        day += timedelta(days=1)
    return result


@dataclass(slots=True)
class _Measured:
    stretch: Stretch
    first_ts: int | None
    last_ts: int | None
    gaps: list[tuple[int, int]]


def _median_weights(
    conn: sqlite3.Connection, start: int, end: int
) -> tuple[float | None, float | None]:
    rows = conn.execute(
        "SELECT weight_1, weight_2 FROM measurements WHERE ts >= ? AND ts < ?", (start, end)
    ).fetchall()

    def middle(index: int) -> float | None:
        values = [row[index] for row in rows if row[index] is not None]
        return statistics.median(values) if values else None

    return middle(0), middle(1)


_EXTENTS_SQL: Final = ", ".join(
    f"COUNT({name}), SUM({name}), MIN({name}), MAX({name})" for name in EXTENT_COLUMNS
)


def _measure(conn: sqlite3.Connection, start: int, end: int, gap_s: int) -> _Measured:
    first_ts, last_ts, *values = conn.execute(
        f"SELECT MIN(ts), MAX(ts), {_EXTENTS_SQL} FROM measurements WHERE ts >= ? AND ts < ?",
        (start, end),
    ).fetchone()
    stretch = Stretch(start, end)
    if last_ts is None:
        return _Measured(stretch, None, None, [])
    for index, name in enumerate(EXTENT_COLUMNS):
        count, total, low, high = values[4 * index : 4 * index + 4]
        if count:
            stretch.extents[name] = Extent(count, total, low, high)
    stretch.weights = _median_weights(conn, max(start, last_ts - WEIGHT_SPAN_S), end)
    gaps = conn.execute(
        "SELECT earlier, ts FROM (SELECT ts, LAG(ts) OVER (ORDER BY ts) AS earlier "
        "FROM measurements WHERE ts >= ? AND ts < ?) WHERE ts - earlier > ?",
        (start, end, gap_s),
    ).fetchall()
    return _Measured(stretch, first_ts, last_ts, [(row[0], row[1]) for row in gaps])


def _all_gaps(
    parts: Sequence[_Measured], start: int, end: int, gap_s: int
) -> list[tuple[int, int]]:
    """The gaps within the parts, and those between them and at both ends."""
    gaps = []
    last = start
    for part in parts:
        if part.first_ts is None or part.last_ts is None:
            continue
        if part.first_ts - last > gap_s:
            gaps.append((last, part.first_ts))
        gaps += part.gaps
        last = part.last_ts
    if end - last > gap_s:
        gaps.append((last, end))
    return gaps


_BUCKET_SQL: Final = (
    "SELECT AVG(ts), MIN(temperature), MAX(temperature), MIN(humidity), MAX(humidity), "
    + ", ".join(f"AVG({name})" for name in CHART_MEANS)
    + " FROM measurements WHERE ts >= ? AND ts < ? GROUP BY (ts - ?) / ? ORDER BY MIN(ts)"
)


def _buckets(conn: sqlite3.Connection, start: int, end: int, bucket_s: int) -> list[Bucket]:
    result = []
    for ts, t_low, t_high, h_low, h_high, *means in conn.execute(
        _BUCKET_SQL, (start, end, start, bucket_s)
    ):
        result.append(
            Bucket(
                ts=ts,
                means={
                    name: value
                    for name, value in zip(CHART_MEANS, means, strict=True)
                    if value is not None
                },
                temperature=None if t_low is None else (t_low, t_high),
                humidity=None if h_low is None else (h_low, h_high),
            )
        )
    return result


# --- relays -------------------------------------------------------------------------------


class RelayLog:
    """Adds up how long and how often each relay was on.

    The changes come one by one. A start of the service switches every relay off without a
    change in the database (after a power cut nobody could write one): a relay that was on
    counts until the last measurement before.
    """

    def __init__(
        self,
        stretches: Sequence[Stretch],
        bucket_s: int,
        gaps: Sequence[tuple[int, int]] = (),
        keep: int = 0,
    ) -> None:
        self.stretches = stretches
        self.start, self.end = stretches[0].start, stretches[-1].end
        self.bucket_s = bucket_s
        self.gaps = gaps
        self.keep = keep
        """Every switching is kept in :attr:`switchings`, up to this many."""
        self.switchings: list[Switching] = []
        self.more = 0
        self.longest_s: dict[str, int] = {}
        self._starts = [stretch.start for stretch in stretches]
        self._since: dict[str, int] = {}
        self._on_s: dict[str, list[float]] = {}
        self._count = math.ceil((self.end - self.start) / bucket_s)

    def on_before(self, relay: str) -> None:
        """``relay`` was already on at the start."""
        self._since[relay] = self.start

    def change(self, ts: int, relay: str, on: bool) -> None:
        since = self._since.pop(relay, None)
        if since is not None:
            self._add(relay, since, ts)
        if on:
            self._since[relay] = ts
            if since is None:
                index = bisect.bisect_right(self._starts, ts) - 1
                self.stretches[index].relays.setdefault(relay, RelayUse()).count += 1

    def restart(self, ts: int) -> None:
        """The service started at ``ts``."""
        until = next((begin for begin, end in self.gaps if begin <= ts <= end), ts)
        for relay, since in self._since.items():
            self._add(relay, since, max(since, until))
        self._since.clear()

    def finish(self) -> dict[str, list[float]]:
        """Ends what is still on; returns the share of each bucket each relay was on."""
        for relay, since in self._since.items():
            self._add(relay, since, self.end)
        self._since.clear()
        lengths = [
            min(self.bucket_s, self.end - self.start - index * self.bucket_s)
            for index in range(self._count)
        ]
        return {
            relay: [on / length for on, length in zip(sums, lengths, strict=True)]
            for relay, sums in self._on_s.items()
        }

    def _add(self, relay: str, start: int, end: int) -> None:
        if end <= start:
            return
        self.longest_s[relay] = max(self.longest_s.get(relay, 0), end - start)
        if self.keep:
            if len(self.switchings) < self.keep:
                self.switchings.append(Switching(relay, start, end))
            else:
                self.more += 1
        index = bisect.bisect_right(self._starts, start) - 1
        begin = start
        while begin < end:
            stretch = self.stretches[index]
            stop = min(end, stretch.end)
            stretch.relays.setdefault(relay, RelayUse()).on_s += stop - begin
            begin, index = stop, index + 1
        sums = self._on_s.setdefault(relay, [0.0] * self._count)
        while start < end:
            bucket = (start - self.start) // self.bucket_s
            stop = min(end, self.start + (bucket + 1) * self.bucket_s)
            sums[bucket] += stop - start
            start = stop


# --- everything ---------------------------------------------------------------------------


async def collect(
    db: Database,
    run_id: int,
    now: float,
    *,
    store_interval_s: float = 60.0,
    switchings: bool = False,
    language: Language = "de",
) -> Report | None:
    """The report of a run, up to now if it is still going; ``None`` if there is no such run."""
    words = Words(language)

    def begin(conn: sqlite3.Connection) -> tuple[ProgramRun, str, list[Event]] | None:
        run = program_runs.get(conn, run_id)
        if run is None:
            return None
        program = None if run.program_id is None else programs.get(conn, run.program_id)
        end = int(now) if run.ended_at is None else run.ended_at
        return run, program.description if program else "", _run_events(conn, run, end)

    found = await db.read(begin)
    if found is None:
        return None
    run, description, events = found
    start = run.started_at
    end = max(int(now) if run.ended_at is None else run.ended_at, start + 1)
    gap_s = max(MIN_GAP_S, round(3 * store_interval_s))
    bucket_s = max(math.ceil((end - start) / CHART_POINTS), math.ceil(store_interval_s), 1)

    # the run in pieces that belong to one day and one phase each
    starts = {n: min(max(ts, start), end - 1) for n, ts in phase_starts(run, events).items()}
    days = midnights(start, end)
    cuts = sorted({start, end, *days, *starts.values()})
    parts = [
        await db.read(partial(_measure, start=a, end=b, gap_s=gap_s)) for a, b in pairwise(cuts)
    ]
    stretches = [part.stretch for part in parts]
    gaps = _all_gaps(parts, start, end, gap_s)
    first_weights = await db.read(
        partial(_median_weights, start=start, end=min(start + WEIGHT_SPAN_S, end))
    )

    # the points of the charts, about a day at a time, always whole buckets
    step = bucket_s * max(1, 86_400 // bucket_s)
    buckets: list[Bucket] = []
    for a in range(start, end, step):
        buckets += await db.read(
            partial(_buckets, start=a, end=min(a + step, end), bucket_s=bucket_s)
        )

    # the relays
    log = RelayLog(stretches, bucket_s, gaps, MAX_SWITCHINGS if switchings else 0)

    def before(conn: sqlite3.Connection) -> list[str]:
        return [str(r) for r in Relay if history.relay_state_before(conn, str(r), start)]

    for relay in await db.read(before):
        log.on_before(relay)
    restarts = [event.ts for event in events if event.kind == "service_started"]
    for a, b in pairwise([start, *days, end]):
        changes = await db.read(partial(history.relay_changes, start=a, end=b))
        for change in changes:
            while restarts and restarts[0] <= change.ts:
                log.restart(restarts.pop(0))
            log.change(change.ts, change.relay, change.state)
    for ts in restarts:
        log.restart(ts)
    duty = log.finish()

    whole = Stretch(start, start)
    for stretch in stretches:
        whole.add(stretch)
    listed = [
        event
        for event in events
        if event.kind not in UNRELATED_EVENTS
        and not (event.kind in ROUTINE_EVENTS and event.severity == "info")
    ]
    return Report(
        run=run,
        description=description,
        created=int(now),
        words=words,
        whole=whole,
        first_weights=first_weights,
        phases=_phases(run, starts, stretches),
        days=_days([start, *days, end], stretches, starts),
        bucket_s=bucket_s,
        buckets=buckets,
        duty={str(relay): duty[str(relay)] for relay in Relay if str(relay) in duty},
        longest_s=log.longest_s,
        defrosts=sum(event.kind == DEFROST_STARTED for event in events),
        gaps=gaps,
        notices=[_notice(event, language) for event in listed[:MAX_EVENTS]],
        more_notices=max(0, len(listed) - MAX_EVENTS),
        switchings=sorted(log.switchings, key=lambda s: (s.start, s.relay)) if switchings else None,
        more_switchings=log.more,
    )


def _days(
    cuts: Sequence[int], stretches: Sequence[Stretch], starts: dict[int, int]
) -> list[DayReport]:
    days = []
    order = sorted(starts, key=lambda number: starts[number])
    for a, b in pairwise(cuts):
        day = DayReport([], Stretch(a, a))
        for stretch in stretches:
            if a <= stretch.start < b:
                day.stretch.add(stretch)
        for number, following in zip(order, [*order[1:], None], strict=True):
            until = math.inf if following is None else starts[following]
            if starts[number] < b and until > a:
                day.phases.append(number)
        days.append(day)
    return days
