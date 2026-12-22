# SPDX-License-Identifier: GPL-3.0-only
"""Aging programs: keep them, start one, see where it is, stop it (step 3.2).

A program is a list of phases; a phase sets what it names (mode, setpoints, fan times)
for its hours, empty values keep what is set (as in Pi-Ager). Starting checks the phases
against the current settings; the service applies the first phase right away. A run has
its own copy of the phases. Changing the program that runs changes that copy too (step
4.5): the service goes on in the same phase and takes changed values of it at once.
Deleting a program does not touch a run that is going.
"""

import sqlite3
from dataclasses import asdict
from typing import Annotated, NoReturn

from fastapi import APIRouter, Path, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from reifeos.api.common import RESPONSES, CabinetDep, problem
from reifeos.cabinet import Cabinet
from reifeos.control import program_commands
from reifeos.control.program import check_phases
from reifeos.control.program_commands import ProgramCommandError
from reifeos.control.settings import (
    SETPOINT_HUMIDITY_MAX,
    SETPOINT_HUMIDITY_MIN,
    SETPOINT_TEMPERATURE_MIN,
    SettingsError,
    load,
)
from reifeos.db import program_runs, programs
from reifeos.db.program_runs import ProgramRun
from reifeos.db.programs import Phase, Program

router = APIRouter(tags=["Reifeprogramme"], responses=RESPONSES)

PHASE_TEMPERATURE_MAX = 60
"""The database takes phases up to 60 °C (the settings up to 70 °C)."""
NOT_FOUND = "Ein Reifeprogramm mit der Nummer {id} gibt es nicht."
NAME_TAKEN = "Es gibt schon ein Reifeprogramm „{name}“."
TOO_FEW_PHASES = (
    "„{name}“ läuft gerade in Phase {phase}. Solange es läuft, braucht es mindestens "
    "{phase} Phasen."
)

Seconds = Annotated[int, Field(ge=0, le=86_400)]


class PhaseModel(BaseModel):
    """One phase. ``null`` keeps the value of the phase before (or what is set)."""

    model_config = ConfigDict(extra="forbid")

    duration_hours: int = Field(ge=1, le=100_000)
    mode: int | None = Field(default=None, ge=0, le=4)
    """0 Kühlen, 1 Kühlen mit Befeuchtung, 2 Heizen mit Befeuchtung, 3 Automatik mit
    Befeuchtung, 4 Automatik mit Be- und Entfeuchtung."""
    temperature: float | None = Field(
        default=None, ge=SETPOINT_TEMPERATURE_MIN, le=PHASE_TEMPERATURE_MAX
    )
    humidity: float | None = Field(default=None, ge=SETPOINT_HUMIDITY_MIN, le=SETPOINT_HUMIDITY_MAX)
    circulation_duration_s: Seconds | None = None
    """Circulation fan on for this long ..."""
    circulation_period_s: Seconds | None = None
    """... then off for this long (Pi-Ager's names)."""
    exhaust_duration_s: Seconds | None = None
    exhaust_period_s: Seconds | None = None
    comment: str = Field(default="", max_length=2000)

    @classmethod
    def of(cls, phase: Phase) -> "PhaseModel":
        return cls.model_validate(asdict(phase))

    def phase(self) -> Phase:
        return Phase(**self.model_dump())


class ProgramIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    description: str = Field(default="", max_length=5000)
    phases: list[PhaseModel] = Field(min_length=1, max_length=200)


class ProgramOut(BaseModel):
    id: int
    name: str
    description: str
    phases: list[PhaseModel]
    hours: int
    """All phases together."""
    created_at: int
    updated_at: int

    @classmethod
    def of(cls, program: Program) -> "ProgramOut":
        return cls(
            id=program.id,
            name=program.name,
            description=program.description,
            phases=[PhaseModel.of(phase) for phase in program.phases],
            hours=sum(phase.duration_hours or 0 for phase in program.phases),
            created_at=program.created_at,
            updated_at=program.updated_at,
        )


class RunOut(BaseModel):
    """A run of a program: the one going, or the one that ended last."""

    id: int
    program_id: int | None
    """``null`` once the program was deleted; the run keeps its copy of the phases."""
    program_name: str
    phases: list[PhaseModel]
    start_phase: int
    start_hour: int
    started_at: int
    running: bool
    ended_at: int | None
    end_reason: str
    """``finished``, ``stopped``, ``failed``; empty while it runs."""
    picked_up: bool
    """The service applied the phase (false for a moment after the start)."""
    phase: int | None
    """Current phase, from 1."""
    hour: int | None
    """Hour of the phase, from 1."""
    phase_elapsed_s: float | None
    phase_remaining_s: float | None
    remaining_s: float | None
    """Until the end of the program. Time while the service does not run does not count."""


def run_out(run: ProgramRun, cabinet: Cabinet) -> RunOut:
    """The run with its position: exact from the service if it runs it, else as stored."""
    runner = cabinet.program
    hour_s = runner.hour_s if runner is not None else 3600.0
    position = runner.position() if runner is not None else None
    phase: int | None = run.phase
    elapsed: float | None = run.phase_elapsed_s if run.phase is not None else None
    if run.running and position is not None and position[0] == run.id:
        phase, elapsed = position[1], position[2]
    hour = remaining = phase_remaining = None
    if phase is not None and elapsed is not None:
        hours = [p.duration_hours or 0 for p in run.phases]
        phase_s = hours[phase - 1] * hour_s
        hour = min(int(elapsed // hour_s) + 1, max(hours[phase - 1], 1))
        phase_remaining = max(phase_s - elapsed, 0.0) if run.running else 0.0
        remaining = phase_remaining + sum(hours[phase:]) * hour_s if run.running else 0.0
    return RunOut(
        id=run.id,
        program_id=run.program_id,
        program_name=run.program_name,
        phases=[PhaseModel.of(p) for p in run.phases],
        start_phase=run.start_phase,
        start_hour=run.start_hour,
        started_at=run.started_at,
        running=run.running,
        ended_at=run.ended_at,
        end_reason=run.end_reason,
        picked_up=phase is not None,
        phase=phase,
        hour=hour,
        phase_elapsed_s=elapsed,
        phase_remaining_s=phase_remaining,
        remaining_s=remaining,
    )


ProgramId = Annotated[int, Path(ge=1, description="Nummer des Reifeprogramms")]


def _get(conn: sqlite3.Connection, program_id: int) -> Program:
    program = programs.get(conn, program_id)
    if program is None:
        raise problem(status.HTTP_404_NOT_FOUND, NOT_FOUND.format(id=program_id))
    return program


def _name_taken(exc: sqlite3.IntegrityError, name: str) -> NoReturn:
    if "UNIQUE" in str(exc) and "programs.name" in str(exc):
        raise problem(status.HTTP_409_CONFLICT, NAME_TAKEN.format(name=name)) from None
    raise exc


@router.get("/api/programs", summary="Alle Reifeprogramme")
async def list_programs(cabinet: CabinetDep) -> list[ProgramOut]:
    return [ProgramOut.of(program) for program in await cabinet.db.read(programs.list_all)]


@router.post(
    "/api/programs",
    status_code=status.HTTP_201_CREATED,
    summary="Reifeprogramm anlegen",
    responses={409: {"description": NAME_TAKEN}},
)
async def create_program(body: ProgramIn, cabinet: CabinetDep) -> ProgramOut:
    def create(conn: sqlite3.Connection) -> Program:
        phases = [phase.phase() for phase in body.phases]
        try:
            program_id = programs.create(conn, body.name, phases, body.description)
        except sqlite3.IntegrityError as exc:
            _name_taken(exc, body.name)
        return _get(conn, program_id)

    return ProgramOut.of(await cabinet.db.write(create))


@router.get(
    "/api/programs/{program_id}",
    summary="Ein Reifeprogramm",
    responses={404: {"description": NOT_FOUND}},
)
async def get_program(program_id: ProgramId, cabinet: CabinetDep) -> ProgramOut:
    return ProgramOut.of(await cabinet.db.read(lambda conn: _get(conn, program_id)))


@router.put(
    "/api/programs/{program_id}",
    summary="Reifeprogramm ändern (Name, Beschreibung, alle Phasen)",
    description=(
        "Läuft das Programm gerade, gelten die neuen Phasen sofort: Es bleibt in seiner "
        "Phase, geänderte Werte dieser Phase stellt der Dienst gleich ein, spätere Phasen "
        "gelten ab ihrem Beginn. Ist die laufende Phase jetzt kürzer als die Zeit, die sie "
        "schon läuft, beginnt die nächste."
    ),
    responses={
        404: {"description": NOT_FOUND},
        409: {"description": f"{NAME_TAKEN} Oder: {TOO_FEW_PHASES}"},
        422: {"description": "Eine Phase passt nicht zu den Einstellungen."},
    },
)
async def update_program(program_id: ProgramId, body: ProgramIn, cabinet: CabinetDep) -> ProgramOut:
    def update(conn: sqlite3.Connection) -> tuple[Program, bool]:
        _get(conn, program_id)
        phases = [phase.phase() for phase in body.phases]
        run = program_runs.running(conn)
        follows = run is not None and run.program_id == program_id
        if run is not None and follows:
            _check_running(conn, run, phases, cabinet.program_phase(run))
        try:
            programs.update(conn, program_id, body.name, phases, body.description)
        except sqlite3.IntegrityError as exc:
            _name_taken(exc, body.name)
        if run is not None and follows:
            program_runs.replace_phases(conn, run.id, phases)
        return _get(conn, program_id), follows

    program, follows = await cabinet.db.write(update)
    if follows:
        cabinet.wake_program()
    return ProgramOut.of(program)


def _check_running(
    conn: sqlite3.Connection, run: ProgramRun, phases: list[Phase], number: int
) -> None:
    """New phases for the run that is going: from its phase on, they must apply."""
    if len(phases) < number:
        raise problem(
            status.HTTP_409_CONFLICT,
            TOO_FEW_PHASES.format(name=run.program_name, phase=number),
        )
    setup = load(conn)
    if setup.climate is None:
        return
    try:
        check_phases(phases, number - 1, setup.climate, setup.timers)
    except SettingsError as exc:
        raise problem(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"„{run.program_name}“ läuft gerade, und die Phasen passen nicht zu den "
            f"Einstellungen: {exc}",
        ) from None


@router.delete(
    "/api/programs/{program_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Reifeprogramm löschen",
    description="Ein laufendes Programm läuft mit seiner Kopie der Phasen weiter.",
    responses={404: {"description": NOT_FOUND}},
)
async def delete_program(program_id: ProgramId, cabinet: CabinetDep) -> Response:
    if not await cabinet.db.write(lambda conn: programs.delete(conn, program_id)):
        raise problem(status.HTTP_404_NOT_FOUND, NOT_FOUND.format(id=program_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- the run ------------------------------------------------------------------------------


class StartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program_id: int = Field(ge=1)
    phase: int = Field(default=1, ge=1)
    """Phase to start with, from 1."""
    hour: int = Field(default=1, ge=1)
    """Hour of that phase to start with, from 1."""


NOT_RUNNING = "Es läuft kein Reifeprogramm."


@router.get(
    "/api/program-run",
    summary="Das laufende Reifeprogramm, sonst das zuletzt beendete",
    description="`null`, wenn noch nie eins lief.",
)
async def get_run(cabinet: CabinetDep) -> RunOut | None:
    run = await cabinet.db.read(program_runs.latest)
    return run_out(run, cabinet) if run is not None else None


@router.post(
    "/api/program-run",
    status_code=status.HTTP_201_CREATED,
    summary="Reifeprogramm starten",
    description=(
        "Prüft die Phasen gegen die aktuellen Einstellungen. Der Dienst stellt die Werte "
        "der Phase sofort ein, auch wenn die Regelung angehalten ist."
    ),
    responses={
        404: {"description": NOT_FOUND},
        409: {"description": "Es läuft schon ein Reifeprogramm."},
        422: {"description": "Phase oder Stunde gibt es nicht, oder sie passt nicht."},
    },
)
async def start_run(body: StartIn, cabinet: CabinetDep) -> RunOut:
    def start(conn: sqlite3.Connection) -> ProgramRun:
        program = _get(conn, body.program_id)
        running = program_runs.running(conn)
        if running is not None:
            raise problem(
                status.HTTP_409_CONFLICT,
                f"Es läuft schon „{running.program_name}“. Erst anhalten.",
            )
        try:
            program_commands.start_checked(conn, program, body.phase, body.hour)
        except ProgramCommandError as exc:
            raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
        run = program_runs.running(conn)
        assert run is not None
        return run

    run = await cabinet.db.write(start)
    cabinet.wake_program()
    return run_out(run, cabinet)


@router.delete(
    "/api/program-run",
    summary="Laufendes Reifeprogramm anhalten",
    description="Die Werte seiner Phase bleiben eingestellt.",
    responses={409: {"description": NOT_RUNNING}},
)
async def stop_run(cabinet: CabinetDep) -> RunOut:
    def stop(conn: sqlite3.Connection) -> ProgramRun | None:
        run = program_runs.stop(conn)
        return program_runs.get(conn, run.id) if run is not None else None

    run = await cabinet.db.write(stop)
    if run is None:
        raise problem(status.HTTP_409_CONFLICT, NOT_RUNNING)
    cabinet.wake_program()
    return run_out(run, cabinet)
