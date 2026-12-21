# SPDX-License-Identifier: GPL-3.0-only
"""Time series: measurements, relay changes and events."""

import sqlite3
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


def acknowledge_event(conn: sqlite3.Connection, event_id: int, ts: int | None = None) -> bool:
    """Mark an event as seen; returns ``False`` if it does not exist or was already seen."""
    cursor = conn.execute(
        "UPDATE events SET acknowledged_at = ? WHERE id = ? AND acknowledged_at IS NULL",
        (now() if ts is None else ts, event_id),
    )
    return cursor.rowcount > 0
