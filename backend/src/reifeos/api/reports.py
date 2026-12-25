# SPDX-License-Identifier: GPL-3.0-only
"""The runs of aging programs, and the report of each as a PDF file.

:mod:`reifeos.report` gathers and draws it. Making one takes the Pi some seconds: the
database works in short steps, and the drawing happens in a thread, so that the control
and the other browsers go on meanwhile.
"""

import asyncio
import re
import socket
import unicodedata
from datetime import datetime
from functools import partial
from typing import Annotated, Final
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Response, status
from pydantic import BaseModel

from reifeos.api.auth import Context
from reifeos.api.common import RESPONSES, CabinetDep, LanguageQuery, problem
from reifeos.db import program_runs
from reifeos.db.program_runs import ProgramRun
from reifeos.report import collect, render
from reifeos.report.words import Words, printable
from reifeos.translate import Language

router = APIRouter(prefix="/api/program-runs", tags=["Reifeprogramme"], responses=RESPONSES)

NOT_FOUND = "Einen Reifeprozess mit der Nummer {id} gibt es nicht."


class RunSummary(BaseModel):
    """A run in the list: what ran and when."""

    id: int
    program_id: int | None
    """``null`` once the program was deleted."""
    program_name: str
    started_at: int
    running: bool
    ended_at: int | None
    end_reason: str
    """``finished``, ``stopped``, ``failed``; empty while it runs."""
    phase: int | None
    """The last phase it reached, from 1; ``null`` if it did not reach any."""
    phases: int
    """How many phases it has."""

    @classmethod
    def of(cls, run: ProgramRun) -> "RunSummary":
        return cls(
            id=run.id,
            program_id=run.program_id,
            program_name=run.program_name,
            started_at=run.started_at,
            running=run.running,
            ended_at=run.ended_at,
            end_reason=run.end_reason,
            phase=run.phase,
            phases=len(run.phases),
        )


@router.get(
    "",
    summary="Alle Reifeprozesse, der neueste zuerst",
    description="Jeder Lauf eines Reifeprogramms, auch der laufende.",
)
async def list_runs(
    cabinet: CabinetDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: Annotated[
        int | None, Query(ge=1, description="Nur Reifeprozesse vor dieser Nummer")
    ] = None,
) -> list[RunSummary]:
    runs = await cabinet.db.read(partial(program_runs.page, limit=limit, before_id=before))
    return [RunSummary.of(run) for run in runs]


def _clean(name: str) -> str:
    """``name`` without what file systems refuse."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', " ", name)
    return " ".join(name.split()).strip(". ")[:60].rstrip()


def file_name(program_name: str, started_at: int, language: Language = "de") -> str:
    """``Reifeprotokoll Salami 2026-11-24.pdf``"""
    title = _clean(Words(language)("Reifeprotokoll"))
    day = datetime.fromtimestamp(started_at).strftime("%Y-%m-%d")
    return " ".join(part for part in (title, _clean(program_name), day) if part) + ".pdf"


_PLAIN: Final = str.maketrans(
    {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}
)


def attachment(name: str) -> str:
    """The header that makes a browser save the file as ``name`` (RFC 6266), with a plain
    name for those that know only ASCII."""
    plain = unicodedata.normalize("NFKD", name.translate(_PLAIN)).encode("ascii", "ignore")
    return f"attachment; filename=\"{plain.decode()}\"; filename*=UTF-8''{quote(name, safe='')}"


@router.get(
    "/{run_id}/report",
    summary="Reifeprotokoll als PDF",
    description=(
        "Beginn und Ende, die Phasen mit Soll- und Istwerten, der Verlauf als Diagramme, "
        "Messwerte und Schaltungen je Tag und die Ereignisse. Läuft der Reifeprozess noch, "
        "ist es ein Zwischenstand. Name und Kommentare des Programms bleiben in jeder Sprache, "
        "wie sie eingegeben wurden. In einer Schrift, die das PDF nicht hat (Griechisch, "
        "Kyrillisch), ist es auf Englisch. Der Pi braucht dafür einige Sekunden; es entsteht "
        "immer nur ein Protokoll zur gleichen Zeit."
    ),
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Die Datei"},
        404: {"description": NOT_FOUND},
    },
)
async def get_report(
    run_id: Annotated[int, Path(ge=1, description="Nummer des Reifeprozesses")],
    cabinet: CabinetDep,
    ctx: Context,
    switchings: Annotated[
        bool,
        Query(description="Jede einzelne Schaltung als Anhang, das können viele Seiten sein"),
    ] = False,
    language: LanguageQuery = "de",
) -> Response:
    if not printable(language):
        language = "en"
    async with ctx.reports:
        report = await collect(
            cabinet.db,
            run_id,
            cabinet.wall_clock(),
            store_interval_s=cabinet.core.settings.store_interval_s,
            switchings=switchings,
            language=language,
        )
        if report is None:
            raise problem(status.HTTP_404_NOT_FOUND, NOT_FOUND.format(id=run_id))
        pdf = await asyncio.to_thread(render, report, ctx.version, socket.gethostname())
    name = file_name(report.run.program_name, report.start, language)
    headers = {"Content-Disposition": attachment(name), "Cache-Control": "no-store"}
    return Response(pdf, media_type="application/pdf", headers=headers)
