# SPDX-License-Identifier: GPL-3.0-only
"""The data backup onto an NFS or SMB share (step 3.5), see :mod:`reifeos.backup`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from reifeos.api.auth import Context
from reifeos.api.common import RESPONSES, problem
from reifeos.backup import Backup, BackupError, BackupSetup, BackupView
from reifeos.notify.credentials import CredentialsError

router = APIRouter(prefix="/api/system/backup", tags=["System"], responses=RESPONSES)

NO_BACKUP = "Das Backup ist in diesem Dienst nicht eingerichtet."


def get_backup(ctx: Context) -> Backup:
    if ctx.backup is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_BACKUP)
    return ctx.backup


BackupDep = Annotated[Backup, Depends(get_backup)]


class LastBackup(BaseModel):
    at: int
    ok: bool
    message: str
    file: str | None
    bytes: int | None
    removed: list[str]
    seconds: float


class BackupOut(BaseModel):
    settings: BackupView
    file_name: str
    """How the files start: the name, or ``ReifeOS-<host>`` without one."""
    running: bool
    last: LastBackup | None
    """The last backup since the service started."""


async def _out(backup: Backup) -> BackupOut:
    config = await backup.view()
    last = backup.last
    return BackupOut(
        settings=config,
        file_name=config.file_name(backup.host),
        running=backup.running,
        last=LastBackup.model_validate(last.as_dict()) if last is not None else None,
    )


@router.get("", summary="Einstellungen und letztes Backup")
async def get_backup_state(backup: BackupDep) -> BackupOut:
    return await _out(backup)


@router.put(
    "",
    summary="Backup einrichten",
    responses={
        422: {"description": "Ein Wert ist ungültig, oder „***“ ohne gespeichertes Passwort."},
        500: {"description": "Die Datei mit den Zugangsdaten lässt sich nicht schreiben."},
    },
    description=(
        "Wohin: `protocol` ist `nfs` oder `smb`, `share` die Freigabe (`null`: kein Backup), bei "
        "NFS als Adresse:/Pfad, bei SMB als //Adresse/Freigabe. SMB braucht `user` (bei Bedarf "
        "DOMÄNE\\\\Name) und `password`; ein gespeichertes Passwort zeigt die API als `***`, "
        "zurückgeschickt bleibt es erhalten. `options` kommen aus einer festen Liste (Standard "
        "`soft`; `nosuid,nodev,noexec` gelten immer, NFS ohne `nfsvers` heißt Version 3), `name` "
        "ist der Anfang des Dateinamens, `keep` wie viele Backups bleiben."
    ),
)
async def put_backup(body: BackupSetup, backup: BackupDep) -> BackupOut:
    try:
        await backup.configure(body)
    except ValueError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except CredentialsError as exc:
        raise problem(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None
    return await _out(backup)


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Backup jetzt machen",
    description=(
        "Sichert Datenbank, Konfiguration und Zugangsdaten als eine Datei auf die "
        "Freigabe, die Regelung läuft weiter. Antwortet sofort; das Ergebnis steht unter "
        "`last` und kommt als Ereignis (`backup_finished` oder `backup_failed`)."
    ),
    responses={409: {"description": "Läuft schon oder ist nicht eingerichtet."}},
)
async def start_backup(backup: BackupDep, ctx: Context) -> BackupOut:
    try:
        await backup.start()
    except BackupError as exc:
        raise problem(status.HTTP_409_CONFLICT, str(exc)) from None
    await ctx.events.emit("backup_started", "info", "Backup gestartet (im Browser).")
    return await _out(backup)
