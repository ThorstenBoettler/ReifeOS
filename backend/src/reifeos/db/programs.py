# SPDX-License-Identifier: GPL-3.0-only
"""Aging programs (Pi-Ager: "Reifetabellen") with their phases."""

import sqlite3
from collections.abc import Sequence
from dataclasses import astuple, dataclass, fields

from reifeos.db._common import now

PHASE_TEMPERATURE_MAX = 60
"""The table takes phase temperatures up to 60 °C (the settings up to 70 °C)."""


@dataclass(frozen=True, slots=True)
class Phase:
    """One phase of a program. ``None`` keeps the value of the previous phase."""

    duration_hours: int | None
    mode: int | None = None
    temperature: float | None = None
    humidity: float | None = None
    circulation_duration_s: int | None = None
    circulation_period_s: int | None = None
    exhaust_duration_s: int | None = None
    exhaust_period_s: int | None = None
    comment: str = ""


@dataclass(frozen=True, slots=True)
class Program:
    id: int
    name: str
    description: str
    phases: tuple[Phase, ...]
    created_at: int
    updated_at: int


_PHASE_COLUMNS = [f.name for f in fields(Phase)]


def _insert_phases(conn: sqlite3.Connection, program_id: int, phases: Sequence[Phase]) -> None:
    columns = ", ".join(_PHASE_COLUMNS)
    placeholders = ", ".join("?" * (len(_PHASE_COLUMNS) + 2))
    conn.executemany(
        f"INSERT INTO program_phases (program_id, position, {columns}) VALUES ({placeholders})",
        [(program_id, position, *astuple(phase)) for position, phase in enumerate(phases, 1)],
    )


def create(
    conn: sqlite3.Connection,
    name: str,
    phases: Sequence[Phase],
    description: str = "",
    ts: int | None = None,
) -> int:
    """Create a program with its phases and return its id."""
    timestamp = now() if ts is None else ts
    cursor = conn.execute(
        "INSERT INTO programs (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (name, description, timestamp, timestamp),
    )
    program_id = cursor.lastrowid
    assert program_id is not None
    _insert_phases(conn, program_id, phases)
    return program_id


def update(
    conn: sqlite3.Connection,
    program_id: int,
    name: str,
    phases: Sequence[Phase],
    description: str = "",
    ts: int | None = None,
) -> None:
    """Replace name, description and all phases of a program."""
    cursor = conn.execute(
        "UPDATE programs SET name = ?, description = ?, updated_at = ? WHERE id = ?",
        (name, description, now() if ts is None else ts, program_id),
    )
    if cursor.rowcount == 0:
        raise LookupError(f"program {program_id} does not exist")
    conn.execute("DELETE FROM program_phases WHERE program_id = ?", (program_id,))
    _insert_phases(conn, program_id, phases)


def delete(conn: sqlite3.Connection, program_id: int) -> bool:
    """Delete a program and its phases; returns whether it existed."""
    return conn.execute("DELETE FROM programs WHERE id = ?", (program_id,)).rowcount > 0


def get(conn: sqlite3.Connection, program_id: int) -> Program | None:
    row = conn.execute("SELECT * FROM programs WHERE id = ?", (program_id,)).fetchone()
    if row is None:
        return None
    columns = ", ".join(_PHASE_COLUMNS)
    phases = tuple(
        Phase(*phase)
        for phase in conn.execute(
            f"SELECT {columns} FROM program_phases WHERE program_id = ? ORDER BY position",
            (program_id,),
        )
    )
    return Program(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        phases=phases,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def list_all(conn: sqlite3.Connection) -> list[Program]:
    ids = [row["id"] for row in conn.execute("SELECT id FROM programs ORDER BY name")]
    programs = [get(conn, program_id) for program_id in ids]
    return [program for program in programs if program is not None]
