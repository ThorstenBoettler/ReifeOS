# SPDX-License-Identifier: GPL-3.0-only
"""Runs of aging programs: started by the user, advanced and ended by the service."""

import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Literal

from reifeos.db._common import JsonValue, from_json, now, to_json
from reifeos.db.programs import Phase, Program

type EndReason = Literal["finished", "stopped", "failed"]


class RunActiveError(Exception):
    """A program is already running; only one can run at a time."""


@dataclass(frozen=True, slots=True)
class ProgramRun:
    id: int
    program_id: int | None
    """``None`` once the program was deleted; the run keeps its copy of the phases."""
    program_name: str
    phases: tuple[Phase, ...]
    start_phase: int
    """Where the user started it, counted from 1 like ``phase``."""
    start_hour: int
    started_at: int
    phase: int | None
    """Current phase, counted from 1; ``None`` until the service picked the run up."""
    phase_elapsed_s: float
    """Time spent in ``phase`` when the service last saved it."""
    updated_at: int
    ended_at: int | None
    end_reason: EndReason | Literal[""]

    @property
    def running(self) -> bool:
        return self.ended_at is None


def _int(value: JsonValue) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _float(value: JsonValue) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _phases(text: str) -> tuple[Phase, ...]:
    """The copy of the phases, as :func:`start` wrote it."""
    value = from_json(text)
    assert isinstance(value, list)
    phases = []
    for item in value:
        assert isinstance(item, dict)
        phases.append(
            Phase(
                duration_hours=_int(item.get("duration_hours")),
                mode=_int(item.get("mode")),
                temperature=_float(item.get("temperature")),
                humidity=_float(item.get("humidity")),
                circulation_duration_s=_int(item.get("circulation_duration_s")),
                circulation_period_s=_int(item.get("circulation_period_s")),
                exhaust_duration_s=_int(item.get("exhaust_duration_s")),
                exhaust_period_s=_int(item.get("exhaust_period_s")),
                comment=str(item.get("comment") or ""),
            )
        )
    return tuple(phases)


def _run(row: sqlite3.Row) -> ProgramRun:
    return ProgramRun(
        id=row["id"],
        program_id=row["program_id"],
        program_name=row["program_name"],
        phases=_phases(row["phases"]),
        start_phase=row["start_phase"],
        start_hour=row["start_hour"],
        started_at=row["started_at"],
        phase=row["phase"],
        phase_elapsed_s=row["phase_elapsed_s"],
        updated_at=row["updated_at"],
        ended_at=row["ended_at"],
        end_reason=row["end_reason"],
    )


def start(
    conn: sqlite3.Connection,
    program: Program,
    phase: int = 1,
    hour: int = 1,
    ts: int | None = None,
    *,
    elapsed_s: float | None = None,
) -> int:
    """Start ``program`` at ``phase`` and ``hour`` (counted from 1); returns the run's id.

    With ``elapsed_s`` the run counts as already picked up, at ``phase`` with that much
    time spent in it (used to carry over a program that was running in Pi-Ager).
    """
    if not program.phases:
        raise ValueError(f"program {program.name!r} has no phases")
    timestamp = now() if ts is None else ts
    phases = to_json([asdict(p) for p in program.phases])
    try:
        cursor = conn.execute(
            "INSERT INTO program_runs (program_id, program_name, phases, start_phase, "
            "start_hour, started_at, phase, phase_elapsed_s, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                program.id,
                program.name,
                phases,
                phase,
                hour,
                timestamp,
                None if elapsed_s is None else phase,
                elapsed_s or 0.0,
                timestamp,
            ),
        )
    except sqlite3.IntegrityError as exc:
        if running(conn) is not None:
            raise RunActiveError("a program is already running") from exc
        raise
    run_id = cursor.lastrowid
    assert run_id is not None
    return run_id


def get(conn: sqlite3.Connection, run_id: int) -> ProgramRun | None:
    row = conn.execute("SELECT * FROM program_runs WHERE id = ?", (run_id,)).fetchone()
    return None if row is None else _run(row)


def running(conn: sqlite3.Connection) -> ProgramRun | None:
    """The run that is going, if any."""
    row = conn.execute("SELECT * FROM program_runs WHERE ended_at IS NULL").fetchone()
    return None if row is None else _run(row)


def latest(conn: sqlite3.Connection) -> ProgramRun | None:
    """The run that is going, or else the one that ended last."""
    row = conn.execute(
        "SELECT * FROM program_runs ORDER BY ended_at IS NULL DESC, id DESC LIMIT 1"
    ).fetchone()
    return None if row is None else _run(row)


def page(
    conn: sqlite3.Connection, limit: int = 50, before_id: int | None = None
) -> list[ProgramRun]:
    """The runs, the one started last first; with ``before_id`` those started before it."""
    rows = conn.execute(
        "SELECT * FROM program_runs WHERE ? IS NULL OR id < ? ORDER BY id DESC LIMIT ?",
        (before_id, before_id, limit),
    )
    return [_run(row) for row in rows]


def save_progress(
    conn: sqlite3.Connection, run_id: int, phase: int, elapsed_s: float, ts: int | None = None
) -> bool:
    """Store where the run is; ``False`` if it has ended in the meantime."""
    cursor = conn.execute(
        "UPDATE program_runs SET phase = ?, phase_elapsed_s = ?, updated_at = ? "
        "WHERE id = ? AND ended_at IS NULL",
        (phase, max(0.0, elapsed_s), now() if ts is None else ts, run_id),
    )
    return cursor.rowcount > 0


def replace_phases(
    conn: sqlite3.Connection, run_id: int, phases: Sequence[Phase], ts: int | None = None
) -> bool:
    """Give a running run new phases (its program was changed); ``False`` if it ended."""
    if not phases:
        raise ValueError("a run needs at least one phase")
    cursor = conn.execute(
        "UPDATE program_runs SET phases = ?, updated_at = ? WHERE id = ? AND ended_at IS NULL",
        (to_json([asdict(p) for p in phases]), now() if ts is None else ts, run_id),
    )
    return cursor.rowcount > 0


def end(conn: sqlite3.Connection, run_id: int, reason: EndReason, ts: int | None = None) -> bool:
    """End the run; ``False`` if it had ended already."""
    timestamp = now() if ts is None else ts
    cursor = conn.execute(
        "UPDATE program_runs SET ended_at = ?, end_reason = ?, updated_at = ? "
        "WHERE id = ? AND ended_at IS NULL",
        (timestamp, reason, timestamp, run_id),
    )
    return cursor.rowcount > 0


def stop(conn: sqlite3.Connection, ts: int | None = None) -> ProgramRun | None:
    """End the running run as stopped by the user; returns it as it was, if there was one."""
    run = running(conn)
    if run is not None:
        end(conn, run.id, "stopped", ts)
    return run
