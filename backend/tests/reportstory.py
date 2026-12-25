# SPDX-License-Identifier: GPL-3.0-only
"""Runs of an aging program for the tests of the report, with all that belongs to them."""

import math
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from reifeos.db import history, program_runs, programs
from reifeos.db._common import JsonValue
from reifeos.db.history import Measurement
from reifeos.db.program_runs import EndReason
from reifeos.db.programs import Phase

HOUR = 3600
DAY = 24 * HOUR
START = 1_796_115_600
"""Tuesday, 2026-12-01 10:00 in Berlin."""

type Values = Callable[[int], dict[str, float]]


def salami(elapsed: int) -> dict[str, float]:
    """The cabinet ``elapsed`` seconds after the start: a little up and down every hour, and
    a piece that loses 10 g a day."""
    swing = math.sin(elapsed / HOUR * 2 * math.pi)
    return {
        "temperature": 15.0 + swing,
        "humidity": 80.0 - 5 * swing,
        "setpoint_temperature": 15.0,
        "setpoint_humidity": 80.0,
        "weight_1": 1000.0 - 10 * elapsed / DAY,
    }


@dataclass
class Story:
    """A run that began at ``start``, had the ``phases`` and ended after ``hours``."""

    phases: Sequence[Phase]
    hours: float
    name: str = "Salami"
    description: str = ""
    end_reason: EndReason | None = "finished"
    """``None``: it is still running."""
    start: int = START
    first_phase: int = 1
    values: Values = salami
    every_s: int = 600
    silent: tuple[int, int] = (0, 0)
    """Seconds after the start without measurements."""
    relays: Sequence[tuple[int, str, bool]] = ()
    """Seconds after the start, relay, on or off."""
    events: Sequence[tuple[int, str, history.Severity, str]] = ()
    """Seconds after the start, kind, severity, text."""
    begins: dict[int, int] = field(default_factory=dict)
    """Phase -> seconds after the start; by default each begins when the one before ends."""

    @property
    def end(self) -> int:
        return self.start + round(self.hours * HOUR)

    def tell(self, conn: sqlite3.Connection) -> int:
        """Writes it into the database; returns the number of the run."""
        program_id = programs.create(conn, self.name, self.phases, self.description)
        program = programs.get(conn, program_id)
        assert program is not None
        run_id = program_runs.start(conn, program, self.first_phase, ts=self.start)
        self._phases(conn, run_id)
        for ts in range(self.start, self.end, self.every_s):
            elapsed = ts - self.start
            if not self.silent[0] <= elapsed < self.silent[1]:
                history.add_measurement(conn, Measurement(ts, **self.values(elapsed)))
        for elapsed, relay, on in self.relays:
            history.add_relay_change(conn, relay, on, ts=self.start + elapsed)
        for elapsed, kind, severity, text in self.events:
            history.add_event(conn, kind, severity, text, ts=self.start + elapsed)
        if self.end_reason is not None:
            program_runs.end(conn, run_id, self.end_reason, self.end)
            kind = f"program_{self.end_reason}"
            data: dict[str, JsonValue] = {"run": run_id}
            history.add_event(conn, kind, "info", self._ending(), data, ts=self.end + 3)
        return run_id

    def _ending(self) -> str:
        own = f"Reifeprogramm „{self.name}“"
        return {
            "finished": f"{own} ist fertig. Es bleibt bei 12 °C, 80 %.",
            "stopped": f"{own} angehalten in Phase 1 von 3, Stunde 5. Die Werte der Phase bleiben.",
            "failed": f"{own} kann nicht laufen: „{self.name}“ hat keine Phasen.",
        }[self.end_reason or "finished"]

    def _phases(self, conn: sqlite3.Connection, run_id: int) -> None:
        begin, kind = 0, "program_started"
        for number in range(self.first_phase, len(self.phases) + 1):
            begin = self.begins.get(number, begin)
            if begin >= self.hours * HOUR:
                break
            phase = self.phases[number - 1]
            started = " gestartet" if kind == "program_started" else ""
            text = (
                f"Reifeprogramm „{self.name}“{started}: Phase {number} von {len(self.phases)} "
                f"({phase.duration_hours} h). Neue Werte: 15,0 °C (vorher 14,0 °C), "
                "Umluft 10 min an, 1 h Pause (vorher aus)"
            )
            data: dict[str, JsonValue] = {"run": run_id, "phase": number}
            # the service picks a new run up some seconds after its start
            ts = self.start + begin + (4 if kind == "program_started" else 0)
            history.add_event(conn, kind, "info", text, data, ts=ts)
            program_runs.save_progress(conn, run_id, number, 0.0, ts)
            begin += (phase.duration_hours or 0) * HOUR
            kind = "program_phase"
