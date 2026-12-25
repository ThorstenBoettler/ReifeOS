# SPDX-License-Identifier: GPL-3.0-only
"""New versions without a new SD card (step 5.2), see :mod:`reifeos.update`."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from reifeos.api.auth import Context
from reifeos.api.common import HELPER_RESPONSES, RESPONSES, HelperDep, Said, ask, problem
from reifeos.api.page_language import translated
from reifeos.update.releases import Release
from reifeos.update.status import UpdateStatus
from reifeos.update.versions import is_newer
from reifeos.update.watch import FINAL_EVENTS, UpdateWatch

router = APIRouter(prefix="/api/system/update", tags=["System"], responses=RESPONSES)

NO_UPDATES = "Updates sind in diesem Dienst nicht eingerichtet."


def get_watch(ctx: Context) -> UpdateWatch:
    if ctx.update is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_UPDATES)
    return ctx.update


WatchDep = Annotated[UpdateWatch, Depends(get_watch)]


class ReleaseOut(BaseModel):
    version: str
    name: str
    published_at: str
    """As GitHub writes it, e.g. ``2026-12-24T10:00:00Z``."""
    url: str
    """The release page on GitHub, with everything that changed."""
    notes: str
    """What changed, from ``CHANGELOG.md`` (Markdown), newest version first."""
    notes_since: str | None
    """The version that runs, if ``notes`` have everything since then, with a heading per
    version; ``None``: they are just the text of the release on GitHub."""
    notes_en: str
    """``notes`` in English, from ``CHANGELOG.en.md``; empty: there are only the German ones."""
    size: int | None
    """Bytes of the update file; ``None``: the release has none (yet)."""


class StatusOut(Said):
    EVENTS = tuple(kind for kind, _ in FINAL_EVENTS.values())

    from_version: str
    to_version: str | None
    stage: Literal[
        "download", "install", "test", "switch", "check", "done", "failed", "rolled_back"
    ]
    started_at: int
    updated_at: int


class UpdateInfo(BaseModel):
    current: str
    """The version that runs."""
    problem: str
    """Why no update can be installed here; empty if one can."""
    problem_en: str
    """``problem`` in English."""
    auto_check: bool
    """Whether the service looks once a day itself."""
    latest: ReleaseOut | None
    """The newest version on GitHub, as of the last look; ``None`` before the first."""
    newer: bool
    """``latest`` is newer than the version that runs and can be installed."""
    checked_at: int | None
    check_error: str
    """Why the last look did not work; empty if it did."""
    check_error_en: str
    """``check_error`` in English."""
    running: bool
    """An update runs right now; ``last`` says how far it is."""
    last: StatusOut | None
    """The last update, or the one that runs."""


def _release(release: Release | None) -> ReleaseOut | None:
    if release is None:
        return None
    return ReleaseOut(
        version=release.version,
        name=release.name,
        published_at=release.published_at,
        url=release.url,
        notes=release.notes,
        notes_since=release.notes_since,
        notes_en=release.notes_en,
        size=None if release.asset is None else release.asset.size,
    )


def _status(status: UpdateStatus | None) -> StatusOut | None:
    if status is None:
        return None
    return StatusOut(
        from_version=status.from_version,
        to_version=status.to_version,
        stage=status.stage.value,
        message=status.message,
        started_at=status.started_at,
        updated_at=status.updated_at,
    )


async def _info(watch: UpdateWatch, ctx: Context) -> UpdateInfo:
    last = await watch.last()
    latest = watch.latest
    problem_text = watch.problem() if ctx.helper is not None else "Kein Systemhelfer"
    return UpdateInfo(
        current=ctx.version,
        problem=problem_text,
        problem_en=translated(problem_text),
        auto_check=watch.settings.check,
        latest=_release(latest),
        newer=latest is not None
        and latest.asset is not None
        and is_newer(latest.version, ctx.version),
        checked_at=watch.checked_at,
        check_error=watch.check_error,
        check_error_en=translated(watch.check_error),
        running=watch.running(last),
        # just started: the status from before belongs to the last update
        last=None if watch.waiting(last) else _status(last),
    )


@router.get("", summary="Laufende Version, neueste auf GitHub, letztes Update")
async def get_update(watch: WatchDep, ctx: Context) -> UpdateInfo:
    return await _info(watch, ctx)


@router.post(
    "/check",
    summary="Jetzt auf GitHub nach einer neuen Version sehen",
    description="Klappt das nicht, steht der Grund in `check_error`.",
)
async def check_update(watch: WatchDep, ctx: Context) -> UpdateInfo:
    await watch.check()
    return await _info(watch, ctx)


class UpdateIn(BaseModel):
    version: str = Field(pattern=r"^\d{1,4}\.\d{1,4}\.\d{1,4}$", examples=["0.8.1"])


class UpdateStarted(BaseModel):
    version: str


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Eine neue Version installieren",
    description=(
        "Antwortet sofort; das Update läuft im Hintergrund und steht unter `last` in "
        "GET /api/system/update. Es lädt die Version von GitHub, installiert sie neben der "
        "laufenden, hält dann die Regelung für ein bis zwei Minuten an, sichert die "
        "Datenbank und schaltet um. Läuft die neue Version nicht, kommt die alte mit der "
        "Datenbank von vorher zurück. Ergebnis als Ereignis (`update_finished`, "
        "`update_failed` oder `update_rolled_back`)."
    ),
    responses={
        **HELPER_RESPONSES,
        409: {"description": "Es läuft schon ein Update, oder hier geht keines."},
        422: {"description": "Die Version ist nicht neuer als die laufende."},
    },
)
async def start_update(
    body: UpdateIn, watch: WatchDep, helper: HelperDep, ctx: Context
) -> UpdateStarted:
    before = await watch.last()
    if watch.running(before):
        raise problem(status.HTTP_409_CONFLICT, "Es läuft schon ein Update.")
    if not is_newer(body.version, ctx.version):
        raise problem(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"ReifeOS {body.version} ist nicht neuer als {ctx.version}.",
        )
    if why := watch.problem():
        raise problem(status.HTTP_409_CONFLICT, f"Kein Update möglich: {why}.")
    await ask(helper, "update.start", {"version": body.version})
    watch.started(before)
    await ctx.events.emit(
        "update_started",
        "info",
        f"Update von {ctx.version} auf {body.version} gestartet (im Browser).",
        {"version": body.version},
    )
    return UpdateStarted(version=body.version)
