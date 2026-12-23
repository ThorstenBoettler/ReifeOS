# SPDX-License-Identifier: GPL-3.0-only
"""Timelapses and what is known about their pictures; the pictures themselves are files
(:mod:`reifeos.timelapse`)."""

import sqlite3
from dataclasses import dataclass

from reifeos.db._common import now


class RecordingActiveError(Exception):
    """A timelapse is being recorded already; only one can be at a time."""


@dataclass(frozen=True, slots=True)
class Timelapse:
    id: int
    name: str
    run_id: int | None
    """The run of an aging program it records and ends with."""
    started_at: int
    ended_at: int | None
    pictures: int
    bytes: int
    """All pictures together."""
    first_at: int | None
    """When its first picture was taken; ``None`` without any."""
    last_at: int | None
    last_number: int

    @property
    def recording(self) -> bool:
        return self.ended_at is None


@dataclass(frozen=True, slots=True)
class Picture:
    number: int
    """From 1, in the order they were taken."""
    taken_at: int
    bytes: int


_SELECT = (
    "SELECT t.id, t.name, t.run_id, t.started_at, t.ended_at, count(p.number) AS pictures, "
    "coalesce(sum(p.bytes), 0) AS bytes, "
    # by number, not by time: the clock of the Pi may have been wrong for a while
    "(SELECT taken_at FROM timelapse_pictures WHERE timelapse_id = t.id "
    "ORDER BY number LIMIT 1) AS first_at, "
    "(SELECT taken_at FROM timelapse_pictures WHERE timelapse_id = t.id "
    "ORDER BY number DESC LIMIT 1) AS last_at, "
    "coalesce(max(p.number), 0) AS last_number "
    "FROM timelapses t LEFT JOIN timelapse_pictures p ON p.timelapse_id = t.id "
)


def _timelapse(row: sqlite3.Row) -> Timelapse:
    return Timelapse(**dict(row))


def start(
    conn: sqlite3.Connection, name: str, run_id: int | None = None, ts: int | None = None
) -> int:
    """Begin a timelapse; returns its number."""
    try:
        cursor = conn.execute(
            "INSERT INTO timelapses (name, run_id, started_at) VALUES (?, ?, ?)",
            (name, run_id, now() if ts is None else ts),
        )
    except sqlite3.IntegrityError as exc:
        if recording(conn) is not None:
            raise RecordingActiveError("a timelapse is being recorded") from exc
        raise
    timelapse_id = cursor.lastrowid
    assert timelapse_id is not None
    return timelapse_id


def get(conn: sqlite3.Connection, timelapse_id: int) -> Timelapse | None:
    row = conn.execute(f"{_SELECT} WHERE t.id = ? GROUP BY t.id", (timelapse_id,)).fetchone()
    return None if row is None else _timelapse(row)


def recording(conn: sqlite3.Connection) -> Timelapse | None:
    """The one that is being recorded, if any."""
    row = conn.execute(f"{_SELECT} WHERE t.ended_at IS NULL GROUP BY t.id").fetchone()
    return None if row is None else _timelapse(row)


def all_timelapses(conn: sqlite3.Connection) -> list[Timelapse]:
    """Every timelapse, the newest first."""
    return [_timelapse(row) for row in conn.execute(f"{_SELECT} GROUP BY t.id ORDER BY t.id DESC")]


def end(conn: sqlite3.Connection, timelapse_id: int, ts: int | None = None) -> bool:
    """End the recording; ``False`` if it had ended already."""
    cursor = conn.execute(
        "UPDATE timelapses SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
        (now() if ts is None else ts, timelapse_id),
    )
    return cursor.rowcount > 0


def delete(conn: sqlite3.Connection, timelapse_id: int) -> bool:
    """Forget a timelapse and its pictures; ``False`` if there was none."""
    return conn.execute("DELETE FROM timelapses WHERE id = ?", (timelapse_id,)).rowcount > 0


def add_picture(conn: sqlite3.Connection, timelapse_id: int, picture: Picture) -> bool:
    """Note a picture; ``False`` if the recording has ended in the meantime."""
    cursor = conn.execute(
        "INSERT INTO timelapse_pictures (timelapse_id, number, taken_at, bytes) "
        "SELECT id, ?, ?, ? FROM timelapses WHERE id = ? AND ended_at IS NULL",
        (picture.number, picture.taken_at, picture.bytes, timelapse_id),
    )
    return cursor.rowcount > 0


def pictures(conn: sqlite3.Connection, timelapse_id: int) -> list[Picture]:
    """What is known about its pictures, in the order they were taken."""
    rows = conn.execute(
        "SELECT number, taken_at, bytes FROM timelapse_pictures WHERE timelapse_id = ? "
        "ORDER BY number",
        (timelapse_id,),
    )
    return [Picture(row["number"], row["taken_at"], row["bytes"]) for row in rows]


def forget_pictures(conn: sqlite3.Connection, timelapse_id: int) -> None:
    """The files are gone: the timelapse has no pictures any more."""
    conn.execute("DELETE FROM timelapse_pictures WHERE timelapse_id = ?", (timelapse_id,))
