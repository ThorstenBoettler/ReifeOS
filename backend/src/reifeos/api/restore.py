# SPDX-License-Identifier: GPL-3.0-only
"""Putting back a backup from the browser (0.17.0), see :mod:`reifeos.restore`."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from reifeos.api.auth import Context
from reifeos.api.common import (
    DEMO,
    HELPER_RESPONSES,
    HELPER_STATUS,
    RESPONSES,
    Said,
    checked,
    problem,
)
from reifeos.api.page_language import translated
from reifeos.backup import BackupError
from reifeos.helper import checks
from reifeos.helper.client import HelperUnavailableError
from reifeos.helper.protocol import HelperError
from reifeos.restore.archive import NoSpaceError, RestoreError
from reifeos.restore.service import FINAL_EVENTS, Restore, RestoreBusyError, Staged

router = APIRouter(prefix="/api/system/restore", tags=["System"], responses=RESPONSES)

NO_RESTORE = "Das Einspielen von Backups ist in diesem Dienst nicht eingerichtet."


def get_restore(ctx: Context) -> Restore:
    if ctx.demo:
        raise problem(status.HTTP_409_CONFLICT, DEMO)
    if ctx.restore is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_RESTORE)
    return ctx.restore


RestoreDep = Annotated[Restore, Depends(get_restore)]


class RestoreContents(BaseModel):
    """What is in the backup, to look at before it replaces everything."""

    created_at: int
    """When it was made, unix seconds."""
    host: str
    """The name of the Pi that made it."""
    version: str
    """The ReifeOS version that made it."""
    users: list[str]
    """Who can log in afterwards, with the passwords of that time."""
    measured_from: int | None
    measured_to: int | None
    """The first and the last measurement in it, unix seconds; ``null``: there are none."""
    control: bool
    """The control runs afterwards; ``false``: it was stopped."""
    program: str | None
    """The aging program that goes on afterwards, where it was when the backup was made."""
    program_phase: int | None
    program_phases: int
    credentials: bool
    """The access data of the messages and the share are in it; otherwise those on the Pi stay."""
    config: Literal["missing", "same", "different", "unusable"]
    """Its configuration (parts, connections), compared with the one on the Pi."""
    config_changes: list[str]
    """What differs, e.g. ``hardware.scales``."""


class RestoreStatusOut(Said):
    EVENTS = tuple(kind for kind, _ in FINAL_EVENTS.values())

    created_at: int | None
    stage: Literal["prepare", "switch", "check", "done", "failed", "rolled_back"]
    started_at: int
    updated_at: int


class RestoreOut(BaseModel):
    impossible: str
    """Why no backup can be put back on this computer; empty if one can."""
    impossible_en: str
    phase: Literal["idle", "loading", "checking", "ready"]
    """Whether a backup is on its way, being checked or ready to be put back."""
    source: Literal["nas", "upload"] | None
    file: str | None
    received: int
    """Bytes that have arrived."""
    total: int | None
    """… of so many; ``null``: not known."""
    problem: str
    """Why the last file could not be used; empty if it could."""
    problem_en: str
    contents: RestoreContents | None
    """Only when it is ready."""
    running: bool
    """A backup is being put back right now, ``last`` says how far it is."""
    last: RestoreStatusOut | None
    """The last time, or the one that runs."""


class RestoreFile(BaseModel):
    name: str
    bytes: int
    at: int
    """When it was made, unix seconds."""
    auto: bool
    """Made by the schedule, not by hand."""


class RestoreFiles(BaseModel):
    files: list[RestoreFile]
    """The newest first."""


def _contents(staged: Staged | None) -> RestoreContents | None:
    if staged is None or staged.manifest is None or staged.contents is None:
        return None
    manifest, contents = staged.manifest, staged.contents
    return RestoreContents(
        created_at=manifest.created_at,
        host=manifest.host,
        version=manifest.version,
        users=list(contents.users),
        measured_from=contents.measured_from,
        measured_to=contents.measured_to,
        control=contents.control,
        program=contents.program,
        program_phase=contents.program_phase,
        program_phases=contents.program_phases,
        credentials=contents.credentials,
        config=contents.config,
        config_changes=list(contents.config_changes),
    )


async def _out(restore: Restore) -> RestoreOut:
    state = await restore.state()
    staged, last = state.staged, state.last
    impossible = restore.impossible()
    return RestoreOut(
        impossible=impossible,
        impossible_en=translated(impossible),
        phase=state.phase.value,
        source=None if staged is None else staged.source,
        file=None if staged is None else staged.file,
        received=0 if staged is None else staged.received,
        total=None if staged is None else staged.total,
        problem=state.problem,
        problem_en=translated(state.problem),
        contents=_contents(staged),
        running=state.running,
        last=None
        if last is None
        else RestoreStatusOut(
            created_at=last.created_at,
            stage=last.stage.value,
            message=last.message,
            started_at=last.started_at,
            updated_at=last.updated_at,
        ),
    )


def _refused(exc: RestoreError | BackupError | HelperError) -> HTTPException:
    """The answer for something that cannot be done, or not now."""
    if isinstance(exc, HelperUnavailableError):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif isinstance(exc, HelperError):
        code = HELPER_STATUS.get(exc.kind, status.HTTP_502_BAD_GATEWAY)
    elif isinstance(exc, NoSpaceError):
        code = status.HTTP_507_INSUFFICIENT_STORAGE
    elif isinstance(exc, RestoreBusyError | BackupError):
        code = status.HTTP_409_CONFLICT
    else:
        code = status.HTTP_422_UNPROCESSABLE_CONTENT
    return problem(code, str(exc))


LOAD_RESPONSES: dict[int | str, dict[str, Any]] = {
    409: {"description": "Es wird schon ein Backup geladen, gemacht oder eingespielt."},
    507: {"description": "Auf der SD-Karte ist zu wenig Platz."},
}


@router.get(
    "",
    summary="Geladenes Backup und das letzte Einspielen",
    description=(
        "Laden, Prüfen und Einspielen laufen im Hintergrund; hier steht, wie weit sie sind. Ist "
        "`phase` `ready`, steht unter `contents`, was in dem Backup ist."
    ),
)
async def get_restore_state(restore: RestoreDep) -> RestoreOut:
    return await _out(restore)


@router.get(
    "/files",
    summary="Backups auf dem NAS",
    description=(
        "Alle Backups auf der Freigabe aus `PUT /api/system/backup`, das neueste zuerst, auch die "
        "von einem Pi mit anderem Namen. Bei einem NAS, das nicht antwortet, dauert es bis zu "
        "einer Minute."
    ),
    responses={
        **HELPER_RESPONSES,
        409: {"description": "Es ist keine Freigabe eingerichtet, oder es läuft ein Backup."},
    },
)
async def get_restore_files(restore: RestoreDep) -> RestoreFiles:
    try:
        files = await restore.files()
    except (BackupError, HelperError) as exc:
        raise _refused(exc) from None
    return RestoreFiles(
        files=[RestoreFile(name=f.name, bytes=f.bytes, at=f.at, auto=f.auto) for f in files]
    )


class FetchIn(BaseModel):
    name: str = Field(examples=["ReifeOS-schrank_2026-12-25-030000_auto.tar.gz"])
    bytes: int | None = Field(default=None, ge=0)
    """Its size from the list, to show how far it is."""


@router.post(
    "/fetch",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ein Backup vom NAS laden und prüfen",
    description=(
        "Antwortet sofort und ändert noch nichts: Das Backup kommt auf die SD-Karte und wird "
        "geprüft, die Regelung läuft weiter."
    ),
    responses={**HELPER_RESPONSES, **LOAD_RESPONSES},
)
async def fetch_restore(body: FetchIn, restore: RestoreDep) -> RestoreOut:
    name = checked(checks.backup_file, body.name)
    try:
        await restore.fetch(name, body.bytes)
    except (RestoreError, BackupError) as exc:
        raise _refused(exc) from None
    return await _out(restore)


@router.put(
    "/upload",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Eine Backup-Datei hochladen und prüfen",
    description=(
        "Die Datei (`….tar.gz`, wie sie auf dem NAS liegt) kommt als Inhalt der Anfrage "
        "(`application/octet-stream`). Antwortet, sobald sie angekommen ist, und ändert noch "
        "nichts: Sie wird geprüft, die Regelung läuft weiter.\n\n"
        "Mit curl: `curl -b cookies.txt -T backup.tar.gz "
        "'http://<pi>:8080/api/system/restore/upload?name=backup.tar.gz'`"
    ),
    responses={
        **LOAD_RESPONSES,
        400: {"description": "Die Übertragung brach ab."},
        422: {"description": "Es kam keine Datei an."},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_restore(
    request: Request,
    restore: RestoreDep,
    name: Annotated[str, Query(max_length=255, description="Name der Datei, zum Anzeigen")] = "",
) -> RestoreOut:
    length = request.headers.get("content-length", "")
    total = int(length) if length.isdigit() else None
    try:
        await restore.receive(request.stream(), name, total)
    except ClientDisconnect:
        raise problem(status.HTTP_400_BAD_REQUEST, "Die Übertragung brach ab.") from None
    except RestoreError as exc:
        raise _refused(exc) from None
    return await _out(restore)


@router.delete(
    "",
    summary="Das geladene Backup verwerfen",
    responses={409: {"description": "Es wird gerade geladen, geprüft oder eingespielt."}},
)
async def discard_restore(restore: RestoreDep) -> RestoreOut:
    try:
        await restore.discard()
    except RestoreError as exc:
        raise _refused(exc) from None
    return await _out(restore)


class RestoreIn(BaseModel):
    config: bool = False
    """Also take over the configuration (parts, connections) from the backup."""


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Das geladene Backup einspielen",
    description=(
        "Antwortet sofort. ReifeOS hält dann an, ersetzt Datenbank und Zugangsdaten durch die aus "
        "dem Backup und startet wieder, das dauert ein bis zwei Minuten. Läuft es damit nicht, "
        "kommt der Stand von vorher zurück. Danach muss sich jeder neu anmelden, mit Benutzer und "
        "Passwort aus dem Backup. Timelapses bleiben, wie sie auf dem Pi sind. Ergebnis unter "
        "`last` und als Ereignis (`restore_finished`, `restore_failed` oder "
        "`restore_rolled_back`)."
    ),
    responses={
        **HELPER_RESPONSES,
        409: {"description": "Es läuft gerade ein Backup, ein Update oder ein Einspielen."},
        422: {"description": "Es ist kein Backup geladen, oder hier geht das nicht."},
    },
)
async def start_restore(body: RestoreIn, restore: RestoreDep) -> RestoreOut:
    try:
        await restore.start(with_config=body.config)
    except (RestoreError, HelperError) as exc:
        raise _refused(exc) from None
    return await _out(restore)
