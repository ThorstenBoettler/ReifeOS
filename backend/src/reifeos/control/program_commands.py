# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos program``: list, show, start, stop and follow aging programs.

The way to run a program on the Pi itself; the API (step 3.2) uses :func:`start_checked`
as well. Starting and stopping only writes to the database; the service picks it up
within ``PROGRAM_INTERVAL_S`` seconds (:mod:`reifeos.control.program_runner`), so no
restart is needed.
"""

import datetime
import sqlite3
from collections.abc import Sequence

from reifeos.control import describe
from reifeos.control.operation import is_running
from reifeos.control.program import check_phases
from reifeos.control.settings import SettingsError, load
from reifeos.db import program_runs, programs
from reifeos.db.program_runs import ProgramRun, RunActiveError
from reifeos.db.programs import Phase, Program

END_REASONS = {"finished": "fertig", "stopped": "angehalten", "failed": "konnte nicht laufen"}


class ProgramCommandError(ValueError):
    """The command cannot be done; the message says why, in German."""


def _total(hours: int) -> str:
    if hours < 24:
        return f"{hours} h"
    days, rest = divmod(hours, 24)
    text = "1 Tag" if days == 1 else f"{days} Tage"
    return f"{hours} h, {text}" + (f" {rest} h" if rest else "")


def _phases(count: int) -> str:
    return "1 Phase" if count == 1 else f"{count} Phasen"


def _hours(phases: Sequence[Phase]) -> int:
    return sum(phase.duration_hours or 0 for phase in phases)


def _when(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")


def _find(conn: sqlite3.Connection, name: str) -> Program:
    """The program called ``name``; upper and lower case only count if that is ambiguous."""
    available = programs.list_all(conn)
    exact = [p for p in available if p.name == name]
    similar = [p for p in available if p.name.casefold() == name.casefold()]
    for found in (exact, similar):
        if len(found) == 1:
            return found[0]
    names = ", ".join(p.name for p in available) or "keine (Pi-Ager-Datenbank importieren)"
    raise ProgramCommandError(f"Kein Reifeprogramm „{name}“. Vorhanden: {names}")


def _position(run: ProgramRun) -> str:
    if run.phase is None:
        return f"gestartet ab Phase {run.start_phase}, Stunde {run.start_hour}"
    hour = int(run.phase_elapsed_s // 3600) + 1
    return f"Phase {run.phase} von {len(run.phases)}, Stunde {hour}"


def list_lines(conn: sqlite3.Connection) -> list[str]:
    available = programs.list_all(conn)
    if not available:
        return ["Keine Reifeprogramme. Sie kommen mit dem Import aus Pi-Ager."]
    running = program_runs.running(conn)
    width = max(len(p.name) for p in available) + 2
    lines = [f"Reifeprogramme ({len(available)}):"]
    for program in available:
        count = _phases(len(program.phases))
        line = f"  {program.name:<{width}}{count:>10}, {_total(_hours(program.phases))}"
        if running is not None and running.program_id == program.id:
            line += f"; läuft: {_position(running)}"
        lines.append(line)
    lines.append("Anzeigen: reifeos program show NAME, starten: reifeos program start NAME")
    return lines


def show_lines(conn: sqlite3.Connection, name: str) -> list[str]:
    program = _find(conn, name)
    lines = [
        f"Reifeprogramm „{program.name}“: {_phases(len(program.phases))}, "
        f"{_total(_hours(program.phases))}"
    ]
    if program.description:
        lines.append(f"  {program.description}")
    for number, phase in enumerate(program.phases, 1):
        lines.append(
            f"  Phase {number:>2}  {phase.duration_hours or 0:>4} h  {describe.phase_text(phase)}"
        )
        if phase.comment:
            comment = " / ".join(line.strip() for line in phase.comment.splitlines() if line)
            lines.append(f"{'':>18}„{comment}“")
    lines.append(
        "Was eine Phase offen lässt, bleibt, wie es beim Phasenwechsel eingestellt ist. "
        "Nach dem Ende bleiben die Werte der letzten Phase."
    )
    return lines


def start_checked(
    conn: sqlite3.Connection,
    program: Program,
    phase: int = 1,
    hour: int = 1,
    ts: int | None = None,
    *,
    stop_hint: str = "",
) -> int:
    """Start ``program`` at ``phase`` and ``hour`` after checking it against the current
    settings; returns the run's id. :class:`ProgramCommandError` says why not."""
    if not program.phases:
        raise ProgramCommandError(f"„{program.name}“ hat keine Phasen.")
    running = program_runs.running(conn)
    if running is not None:
        raise ProgramCommandError(
            f"Es läuft schon „{running.program_name}“ ({_position(running)}).{stop_hint}"
        )
    setup = load(conn)
    if setup.climate is None:
        raise ProgramCommandError(
            f"Ohne Regelungseinstellungen läuft kein Programm: {setup.problem}"
        )
    if not 1 <= phase <= len(program.phases):
        raise ProgramCommandError(
            f"Phase {phase} gibt es nicht, „{program.name}“ hat {_phases(len(program.phases))}."
        )
    hours = program.phases[phase - 1].duration_hours or 1
    if not 1 <= hour <= hours:
        raise ProgramCommandError(f"Stunde {hour} gibt es nicht, Phase {phase} hat {hours}.")
    try:
        check_phases(program.phases, phase - 1, setup.climate, setup.timers)
    except SettingsError as exc:
        raise ProgramCommandError(
            f"„{program.name}“ passt nicht zu den Einstellungen: {exc}"
        ) from None
    try:
        return program_runs.start(conn, program, phase, hour, ts)
    except RunActiveError:
        raise ProgramCommandError("Es läuft schon ein Reifeprogramm.") from None


def start(
    conn: sqlite3.Connection, name: str, phase: int = 1, hour: int = 1, ts: int | None = None
) -> list[str]:
    """Start the program named ``name``; checks it first against the current settings.

    A phase or hour after the last one starts the last one, with a note.
    """
    program = _find(conn, name)
    if not program.phases:
        raise ProgramCommandError(f"„{program.name}“ hat keine Phasen.")
    index = min(phase, len(program.phases)) - 1
    hours = program.phases[index].duration_hours or 1
    notes = []
    if index + 1 != phase:
        notes.append(f"Phase {phase} gibt es nicht, es beginnt mit der letzten.")
    if hour > hours:
        notes.append(f"Phase {index + 1} hat {hours} Stunden, es beginnt mit der letzten.")
        hour = hours
    start_checked(
        conn, program, index + 1, hour, ts, stop_hint=" Erst anhalten: reifeos program stop"
    )
    rest = _hours(program.phases[index:]) - (hour - 1)
    return [
        *notes,
        f"Reifeprogramm „{program.name}“ gestartet: Phase {index + 1} von "
        f"{len(program.phases)}, Stunde {hour}, noch {_total(rest)}.",
        "Der Dienst übernimmt es innerhalb von 10 s (läuft er nicht, bei seinem nächsten "
        "Start) und stellt die Werte der Phase ein. Verfolgen: reifeos program status",
        *(
            []
            if is_running(conn)
            else [
                "Hinweis: Die Regelung ist angehalten, das Programm stellt nur die Werte ein. "
                "Regeln mit: reifeos control start"
            ]
        ),
    ]


def stop(conn: sqlite3.Connection, ts: int | None = None) -> list[str]:
    run = program_runs.stop(conn, ts)
    if run is None:
        return ["Es läuft kein Reifeprogramm."]
    return [
        f"Reifeprogramm „{run.program_name}“ angehalten ({_position(run)}). "
        "Die Werte der Phase bleiben eingestellt."
    ]


def status_lines(conn: sqlite3.Connection) -> list[str]:
    run = program_runs.latest(conn)
    if run is None:
        return ["Es lief noch kein Reifeprogramm."]
    if not run.running:
        assert run.ended_at is not None
        reason = END_REASONS.get(run.end_reason, run.end_reason)
        return [
            "Es läuft kein Reifeprogramm. Zuletzt: "
            f"„{run.program_name}“, {reason} am {_when(run.ended_at)} ({_position(run)})."
        ]
    if run.phase is None:
        return [f"Reifeprogramm „{run.program_name}“ {_position(run)}, wartet auf den Dienst."]
    phase = run.phases[run.phase - 1]
    duration_s = (phase.duration_hours or 0) * 3600
    next_change = run.updated_at + max(0.0, duration_s - run.phase_elapsed_s)
    end = next_change + _hours(run.phases[run.phase :]) * 3600
    lines = [
        f"Reifeprogramm „{run.program_name}“ läuft: {_position(run)} von "
        f"{phase.duration_hours} (Stand {_when(run.updated_at)}).",
        f"  Diese Phase: {describe.phase_text(phase)}",
    ]
    if run.phase < len(run.phases):
        lines.append(f"  Nächster Phasenwechsel etwa {_when(next_change)}, Ende etwa {_when(end)}.")
    else:
        lines.append(f"  Letzte Phase, Ende etwa {_when(end)}.")
    lines.append("  Zeit, in der der Dienst nicht läuft, zählt nicht mit.")
    return lines


def running_note(conn: sqlite3.Connection) -> str | None:
    """A hint for changes to the settings while a program runs."""
    run = program_runs.running(conn)
    if run is None:
        return None
    return (
        f"Es läuft das Reifeprogramm „{run.program_name}“ ({_position(run)}). Sein nächster "
        "Phasenwechsel stellt Betriebsart, Sollwerte und die Zeiten von Umluft und Abluft "
        "wieder nach dem Programm ein."
    )
