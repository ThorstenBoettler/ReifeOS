# SPDX-License-Identifier: GPL-3.0-only
"""Timelapses of the curing (0.5.0), see :mod:`reifeos.timelapse`."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from pydantic import BaseModel, ConfigDict, Field

from reifeos.api.auth import Context
from reifeos.api.common import RESPONSES, problem
from reifeos.api.page_language import translated
from reifeos.db import timelapses
from reifeos.db.timelapses import Timelapse
from reifeos.timelapse import (
    MIN_FREE_BYTES,
    NAME_MAX,
    NO_CAMERA,
    NOT_FOUND,
    NoCameraError,
    NotFoundError,
    TimelapseError,
    TimelapseRecorder,
    TimelapseSettings,
)

router = APIRouter(prefix="/api/timelapses", tags=["Webcam"], responses=RESPONSES)

NO_RECORDER = "Timelapses sind in diesem Dienst nicht eingerichtet."
NO_PICTURE = "Dieses Bild gibt es nicht."
PICTURE_CACHE = "private, max-age=31536000, immutable"
"""A picture never changes, and the number of a timelapse is never used again."""


def get_recorder(ctx: Context) -> TimelapseRecorder:
    if ctx.timelapse is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_RECORDER)
    return ctx.timelapse


RecorderDep = Annotated[TimelapseRecorder, Depends(get_recorder)]
IdPath = Annotated[int, Path(ge=1, description="Nummer der Timelapse")]


class TimelapseOut(BaseModel):
    id: int
    name: str
    run_id: int | None
    """The run of an aging program it belongs to; it ends with it."""
    started_at: int
    ended_at: int | None
    """``null`` while it is being recorded."""
    pictures: int
    bytes: int
    """All pictures together."""
    first_at: int | None
    last_at: int | None
    """When its latest picture was taken."""
    last_number: int
    """The number of its latest picture, 0 without any."""

    @classmethod
    def of(cls, timelapse: Timelapse) -> "TimelapseOut":
        return cls(
            id=timelapse.id,
            name=timelapse.name,
            run_id=timelapse.run_id,
            started_at=timelapse.started_at,
            ended_at=timelapse.ended_at,
            pictures=timelapse.pictures,
            bytes=timelapse.bytes,
            first_at=timelapse.first_at,
            last_at=timelapse.last_at,
            last_number=timelapse.last_number,
        )


class TimelapsesOut(BaseModel):
    settings: TimelapseSettings
    camera: bool
    """There is a webcam; without one nothing is recorded."""
    recording: TimelapseOut | None
    next_at: float | None
    """When its next picture is due."""
    problem: str | None
    """Why it gets no new picture right now."""
    problem_en: str | None
    """``problem`` in English."""
    timelapses: list[TimelapseOut]
    """All of them, the newest first, also the one that is being recorded."""
    free_bytes: int
    """Free space on the SD card."""
    min_free_bytes: int
    """With less than this left there are no new pictures."""


class NewTimelapse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="", max_length=NAME_MAX)
    """Empty: the name of the aging program that runs, or the date."""


class PictureOut(BaseModel):
    number: int
    taken_at: int


async def _out(recorder: TimelapseRecorder) -> TimelapsesOut:
    known = await recorder.db.read(timelapses.all_timelapses)
    config = await recorder.settings()
    recording = next((t for t in known if t.recording), None)
    going = recording is not None and recorder.camera is not None
    next_at = None
    if going and recording is not None:
        next_at = recorder.next_at(recording, config, recorder.wall_clock())
    trouble = recorder.problem if going else None
    return TimelapsesOut(
        settings=config,
        camera=recorder.camera is not None,
        recording=TimelapseOut.of(recording) if recording is not None else None,
        next_at=next_at,
        problem=trouble,
        problem_en=translated(trouble) if trouble is not None else None,
        timelapses=[TimelapseOut.of(timelapse) for timelapse in known],
        free_bytes=await recorder.free_bytes(),
        min_free_bytes=MIN_FREE_BYTES,
    )


def _refused(exc: TimelapseError) -> HTTPException:
    match exc:
        case NoCameraError():
            code = status.HTTP_503_SERVICE_UNAVAILABLE
        case NotFoundError():
            code = status.HTTP_404_NOT_FOUND
        case _:
            code = status.HTTP_409_CONFLICT
    return problem(code, str(exc))


@router.get("", summary="Alle Timelapses, die laufende Aufnahme und die Einstellungen")
async def get_timelapses(recorder: RecorderDep) -> TimelapsesOut:
    return await _out(recorder)


@router.put(
    "/settings",
    summary="Abstand der Bilder und Aufnahme mit jedem Reifeprogramm",
    description=(
        "`interval_min`: Minuten von Bild zu Bild, gilt auch für die laufende Aufnahme. "
        "`with_program`: Mit jedem Reifeprogramm beginnt und endet eine Timelapse von selbst, "
        "auch mit dem, das gerade läuft."
    ),
)
async def put_settings(body: TimelapseSettings, recorder: RecorderDep) -> TimelapsesOut:
    await recorder.configure(body)
    return await _out(recorder)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Timelapse jetzt beginnen",
    description=(
        "Das erste Bild kommt sofort. Läuft ein Reifeprogramm, gehört die Timelapse dazu und "
        "endet mit ihm, sonst läuft sie, bis man sie beendet. Vor jedem Bild geht kurz das "
        "Licht an."
    ),
    responses={409: {"description": "Es läuft schon eine."}, 503: {"description": NO_CAMERA}},
)
async def start_timelapse(body: NewTimelapse, recorder: RecorderDep) -> TimelapsesOut:
    try:
        await recorder.start(body.name)
    except TimelapseError as exc:
        raise _refused(exc) from None
    return await _out(recorder)


@router.post(
    "/{timelapse_id}/stop",
    summary="Aufnahme beenden",
    description="Die Bilder bleiben. Ohne ein einziges Bild verschwindet die Timelapse.",
    responses={404: {"description": NOT_FOUND}, 409: {"description": "Schon beendet."}},
)
async def stop_timelapse(timelapse_id: IdPath, recorder: RecorderDep) -> TimelapsesOut:
    try:
        await recorder.stop(timelapse_id)
    except TimelapseError as exc:
        raise _refused(exc) from None
    return await _out(recorder)


@router.delete(
    "/{timelapse_id}",
    summary="Timelapse mit allen Bildern löschen",
    responses={404: {"description": NOT_FOUND}, 409: {"description": "Wird noch aufgenommen."}},
)
async def delete_timelapse(timelapse_id: IdPath, recorder: RecorderDep) -> TimelapsesOut:
    try:
        await recorder.delete(timelapse_id)
    except TimelapseError as exc:
        raise _refused(exc) from None
    return await _out(recorder)


@router.get(
    "/{timelapse_id}/pictures",
    summary="Wann die Bilder einer Timelapse entstanden sind, das älteste zuerst",
    responses={404: {"description": NOT_FOUND}},
)
async def get_pictures(timelapse_id: IdPath, recorder: RecorderDep) -> list[PictureOut]:
    known = await recorder.db.read(
        lambda conn: (timelapses.get(conn, timelapse_id), timelapses.pictures(conn, timelapse_id))
    )
    timelapse, pictures = known
    if timelapse is None:
        raise problem(status.HTTP_404_NOT_FOUND, NOT_FOUND.format(id=timelapse_id))
    return [PictureOut(number=p.number, taken_at=p.taken_at) for p in pictures]


@router.get(
    "/{timelapse_id}/pictures/{number}",
    summary="Ein Bild einer Timelapse (JPEG)",
    response_class=Response,
    responses={
        200: {"content": {"image/jpeg": {}}, "description": "Das Bild"},
        404: {"description": NO_PICTURE},
    },
)
async def get_picture(
    timelapse_id: IdPath,
    number: Annotated[int, Path(ge=1, description="Nummer des Bildes, ab 1")],
    recorder: RecorderDep,
) -> Response:
    # without asking the database: the browser fetches hundreds of them for a film
    path = recorder.picture_path(timelapse_id, number)
    try:
        picture = await asyncio.to_thread(path.read_bytes)
    except OSError:
        raise problem(status.HTTP_404_NOT_FOUND, NO_PICTURE) from None
    return Response(picture, media_type="image/jpeg", headers={"Cache-Control": PICTURE_CACHE})
