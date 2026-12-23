# SPDX-License-Identifier: GPL-3.0-only
"""Time series: measurements, relay changes and events."""

import math
import sqlite3
from collections.abc import Sequence
from dataclasses import astuple, dataclass, fields
from typing import Literal

from reifeos.db._common import JsonValue, from_json, now, to_json

type Severity = Literal["info", "warning", "alarm"]


@dataclass(frozen=True, slots=True)
class Measurement:
    """One sample of all sensors; ``None`` where a sensor is missing or failed."""

    ts: int
    temperature: float | None = None
    humidity: float | None = None
    temperature_ext: float | None = None
    humidity_ext: float | None = None
    meat_1: float | None = None
    meat_2: float | None = None
    meat_3: float | None = None
    meat_4: float | None = None
    weight_1: float | None = None
    weight_2: float | None = None
    compressor_current: float | None = None
    """Amperes, from the current sensor (step 2.8)."""
    setpoint_temperature: float | None = None
    setpoint_humidity: float | None = None
    """The setpoints at the time; ``None`` without climate settings (step 4.4)."""
    defrosting: float | None = None
    """1 while defrosting, else 0; as a mean the share of the time spent defrosting."""


@dataclass(frozen=True, slots=True)
class RelayChange:
    id: int
    ts: int
    relay: str
    state: bool
    reason: str


@dataclass(frozen=True, slots=True)
class Event:
    id: int
    ts: int
    kind: str
    severity: Severity
    message: str
    data: dict[str, JsonValue]
    acknowledged_at: int | None


_MEASUREMENT_COLUMNS = [f.name for f in fields(Measurement)]


def add_measurement(conn: sqlite3.Connection, measurement: Measurement) -> int:
    columns = ", ".join(_MEASUREMENT_COLUMNS)
    placeholders = ", ".join("?" * len(_MEASUREMENT_COLUMNS))
    cursor = conn.execute(
        f"INSERT INTO measurements ({columns}) VALUES ({placeholders})", astuple(measurement)
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def measurements(conn: sqlite3.Connection, start: int, end: int) -> list[Measurement]:
    """All measurements with ``start <= ts < end``, oldest first."""
    columns = ", ".join(_MEASUREMENT_COLUMNS)
    rows = conn.execute(
        f"SELECT {columns} FROM measurements WHERE ts >= ? AND ts < ? ORDER BY ts, id",
        (start, end),
    )
    return [Measurement(*row) for row in rows]


def _average(column: str) -> str:
    digits = 3 if column == "compressor_current" else 2
    return f"ROUND(AVG({column}), {digits})"


def measurement_means(
    conn: sqlite3.Connection, start: int, end: int, bucket_s: int
) -> list[Measurement]:
    """The measurements with ``start <= ts < end``, thinned out for a chart.

    One mean per ``bucket_s`` seconds, at the mean time of what it averages; buckets
    without a measurement are left out, so a gap stays visible. The database does the
    work: only the means are held in memory.
    """
    if bucket_s < 1:
        raise ValueError("bucket_s must be at least 1")
    values = ", ".join(_average(column) for column in _MEASUREMENT_COLUMNS[1:])
    rows = conn.execute(
        f"SELECT CAST(AVG(ts) AS INTEGER), {values} FROM measurements "
        "WHERE ts >= ? AND ts < ? GROUP BY (ts - ?) / ? ORDER BY MIN(ts)",
        (start, end, start, bucket_s),
    )
    return [Measurement(*row) for row in rows]


def relay_state_before(conn: sqlite3.Connection, relay: str, ts: int) -> bool:
    """Whether ``relay`` was on just before ``ts`` (off if it never switched)."""
    row = conn.execute(
        "SELECT state FROM relay_changes WHERE relay = ? AND ts < ? "
        "ORDER BY ts DESC, id DESC LIMIT 1",
        (relay, ts),
    ).fetchone()
    return bool(row[0]) if row is not None else False


def relay_duty(
    conn: sqlite3.Connection, relays: Sequence[str], start: int, end: int, bucket_s: int
) -> dict[str, list[float]]:
    """How much of each ``bucket_s`` from ``start`` to ``end`` each relay was on, 0 to 1.

    The relay changes are read one by one; only the sums per bucket are held in memory.
    The last bucket may be shorter than ``bucket_s``.
    """
    if bucket_s < 1:
        raise ValueError("bucket_s must be at least 1")
    count = max(math.ceil((end - start) / bucket_s), 0)
    on_s = {relay: [0.0] * count for relay in relays}
    state = {relay: relay_state_before(conn, relay, start) for relay in relays}
    since = dict.fromkeys(relays, start)

    def add(relay: str, begin: int, until: int) -> None:
        sums = on_s[relay]
        while begin < until:
            index = (begin - start) // bucket_s
            stop = min(until, start + (index + 1) * bucket_s)
            sums[index] += stop - begin
            begin = stop

    rows = conn.execute(
        "SELECT ts, relay, state FROM relay_changes WHERE ts >= ? AND ts < ? ORDER BY ts, id",
        (start, end),
    )
    for ts, relay, on in rows:
        if relay not in state:
            continue
        if state[relay]:
            add(relay, since[relay], ts)
        state[relay], since[relay] = bool(on), ts
    for relay in relays:
        if state[relay]:
            add(relay, since[relay], end)
    lengths = [min(bucket_s, end - start - index * bucket_s) for index in range(count)]
    return {
        relay: [round(on / length, 3) for on, length in zip(sums, lengths, strict=True)]
        for relay, sums in on_s.items()
    }


def add_relay_change(
    conn: sqlite3.Connection, relay: str, state: bool, reason: str = "", ts: int | None = None
) -> int:
    cursor = conn.execute(
        "INSERT INTO relay_changes (ts, relay, state, reason) VALUES (?, ?, ?, ?)",
        (now() if ts is None else ts, relay, int(state), reason),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def relay_changes(conn: sqlite3.Connection, start: int, end: int) -> list[RelayChange]:
    """All relay changes with ``start <= ts < end``, in the order they happened."""
    rows = conn.execute(
        "SELECT id, ts, relay, state, reason FROM relay_changes "
        "WHERE ts >= ? AND ts < ? ORDER BY ts, id",
        (start, end),
    )
    return [RelayChange(r["id"], r["ts"], r["relay"], bool(r["state"]), r["reason"]) for r in rows]


def add_event(
    conn: sqlite3.Connection,
    kind: str,
    severity: Severity,
    message: str = "",
    data: dict[str, JsonValue] | None = None,
    ts: int | None = None,
) -> int:
    cursor = conn.execute(
        "INSERT INTO events (ts, kind, severity, message, data) VALUES (?, ?, ?, ?, ?)",
        (now() if ts is None else ts, kind, severity, message, to_json(data or {})),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def _event(row: sqlite3.Row) -> Event:
    data = from_json(row["data"])
    return Event(
        id=row["id"],
        ts=row["ts"],
        kind=row["kind"],
        severity=row["severity"],
        message=row["message"],
        data=data if isinstance(data, dict) else {},
        acknowledged_at=row["acknowledged_at"],
    )


def events(
    conn: sqlite3.Connection, limit: int = 100, unacknowledged_only: bool = False
) -> list[Event]:
    """The newest events first."""
    where = "WHERE acknowledged_at IS NULL" if unacknowledged_only else ""
    rows = conn.execute(f"SELECT * FROM events {where} ORDER BY ts DESC, id DESC LIMIT ?", (limit,))
    return [_event(row) for row in rows]


def events_between(conn: sqlite3.Connection, start: int, end: int) -> list[Event]:
    """All events with ``start <= ts < end``, oldest first."""
    rows = conn.execute(
        "SELECT * FROM events WHERE ts >= ? AND ts < ? ORDER BY ts, id", (start, end)
    )
    return [_event(row) for row in rows]


def event_page(
    conn: sqlite3.Connection,
    limit: int = 100,
    before_id: int | None = None,
    unacknowledged_only: bool = False,
) -> list[Event]:
    """The newest events first, in the order they were stored; with ``before_id`` the
    ones stored before that event (the next page)."""
    where = ["acknowledged_at IS NULL"] if unacknowledged_only else []
    parameters: list[int] = []
    if before_id is not None:
        where.append("id < ?")
        parameters.append(before_id)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    rows = conn.execute(
        f"SELECT * FROM events {clause} ORDER BY id DESC LIMIT ?", (*parameters, limit)
    )
    return [_event(row) for row in rows]


def acknowledge_all(conn: sqlite3.Connection, ts: int | None = None) -> int:
    """Mark every event as seen; returns how many were not seen yet."""
    cursor = conn.execute(
        "UPDATE events SET acknowledged_at = ? WHERE acknowledged_at IS NULL",
        (now() if ts is None else ts,),
    )
    return cursor.rowcount


def acknowledge_event(conn: sqlite3.Connection, event_id: int, ts: int | None = None) -> bool:
    """Mark an event as seen; returns ``False`` if it does not exist or was already seen."""
    cursor = conn.execute(
        "UPDATE events SET acknowledged_at = ? WHERE id = ? AND acknowledged_at IS NULL",
        (now() if ts is None else ts, event_id),
    )
    return cursor.rowcount > 0
