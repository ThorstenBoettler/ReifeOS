# SPDX-License-Identifier: GPL-3.0-only
"""New firmware for the Nextion display (step 3.5), see :mod:`reifeos.firmware`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from reifeos.api.auth import Context
from reifeos.api.common import RESPONSES, Said, problem
from reifeos.display_firmware import Look
from reifeos.firmware import (
    FAILED_KIND,
    FINISHED_KIND,
    MAX_BYTES,
    DisplayFirmware,
    FirmwareError,
    FirmwareTooLargeError,
    NewLook,
    too_large,
)

router = APIRouter(prefix="/api/display", tags=["Display"], responses=RESPONSES)

NO_DISPLAY = "Es ist kein Nextion-Display eingerichtet."


def get_firmware(ctx: Context) -> DisplayFirmware:
    if ctx.firmware is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_DISPLAY)
    return ctx.firmware


FirmwareDep = Annotated[DisplayFirmware, Depends(get_firmware)]


class LastUpload(Said):
    EVENTS = (FINISHED_KIND, FAILED_KIND)

    at: int
    ok: bool
    bytes: int
    seconds: float


class FirmwareOut(BaseModel):
    connected: bool
    """The display answers (only then can firmware go over)."""
    model: str | None
    """As the display reports it, e.g. ``NX3224T024_011R``."""
    firmware: str | None
    """The display's own firmware number from the start of the connection."""
    look: Look | None
    """Whose pages the display shows: ReifeOS' own ones, or Pi-Ager's, because its firmware
    is Pi-Ager's or from another ReifeOS version (``outdated``)."""
    looks: list[NewLook]
    """What `POST` has for this display, without a file."""
    running: bool
    sent: int
    """Bytes the display confirmed so far."""
    total: int
    last: LastUpload | None
    """The last upload since the service started."""


def _out(firmware: DisplayFirmware) -> FirmwareOut:
    info = firmware.target.info
    look = firmware.target.look
    last = firmware.last
    return FirmwareOut(
        connected=firmware.target.connected,
        model=info.model or None if info is not None else None,
        firmware=info.firmware or None if info is not None else None,
        look=look,
        looks=firmware.looks,
        running=firmware.running,
        sent=firmware.sent,
        total=firmware.total,
        last=LastUpload.model_validate(last.as_dict()) if last is not None else None,
    )


@router.get("/firmware", summary="Display und Stand des Firmware-Uploads")
async def get_display_firmware(firmware: FirmwareDep) -> FirmwareOut:
    return _out(firmware)


@router.post(
    "/firmware",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Passende Firmware aufs Display spielen",
    description=(
        "Nimmt die Firmware, die ReifeOS für das Modell des Displays mitbringt: "
        "`look=reifeos` („ReifeOS“) mit den Seiten von ReifeOS, `look=original` („Classic "
        "Pi-Ager“) wie sie bei Pi-Ager ist. Was es für das Display gibt, steht unter `looks`. "
        "Fortschritt und Ergebnis wie bei einer eigenen Datei (`PUT`)."
    ),
    responses={
        409: {"description": "Kein Display verbunden oder es läuft schon ein Upload."},
        422: {"description": "Für dieses Display gibt es die gewünschte Firmware nicht."},
    },
)
async def post_display_firmware(firmware: FirmwareDep, look: NewLook) -> FirmwareOut:
    _check_ready(firmware)
    try:
        size = await firmware.take(look)
    except FirmwareError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return _start(firmware, size)


def _check_ready(firmware: DisplayFirmware) -> None:
    try:
        firmware.check_ready()
    except FirmwareError as exc:
        raise problem(status.HTTP_409_CONFLICT, str(exc)) from None


def _start(firmware: DisplayFirmware, size: int) -> FirmwareOut:
    try:
        firmware.start(size)
    except FirmwareError as exc:  # the display went away meanwhile
        raise problem(status.HTTP_409_CONFLICT, str(exc)) from None
    return _out(firmware)


@router.put(
    "/firmware",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Eigene Firmware-Datei aufs Display spielen",
    description=(
        "Die Datei kommt als Inhalt der Anfrage (`application/octet-stream`): eine "
        "`.tft`-Datei für das Modell des Displays oder eine `.zip` mit genau einer `.tft`, "
        f"wie die `pi-ager.zip` von Pi-Ager, höchstens {MAX_BYTES // (1024 * 1024)} MB. "
        "Antwortet, sobald die Datei angekommen ist; das Display zeigt so lange nichts an. "
        "Fortschritt unter `sent`/`total`, das Ergebnis unter `last` und als Ereignis "
        "(`display_firmware_finished` oder `display_firmware_failed`).\n\n"
        "Mit `look=reifeos` („ReifeOS“) bekommt Pi-Agers `pi-ager.tft` vorher die Seiten von "
        "ReifeOS (Displays mit K oder T im Namen, zum Beispiel NX3224K028); ohne Angabe "
        "(`original`, „Classic Pi-Ager“) geht die Datei unverändert aufs Display.\n\n"
        "Mit curl: `curl -b cookies.txt -T pi-ager.tft http://<pi>:8080/api/display/firmware`"
    ),
    responses={
        409: {"description": "Kein Display verbunden oder es läuft schon ein Upload."},
        413: {"description": "Die Datei ist zu groß."},
        422: {
            "description": "Keine brauchbare Datei (leer, ZIP ohne genau eine .tft, mit "
            "`look=reifeos` nicht die von Pi-Ager)."
        },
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
async def put_display_firmware(
    request: Request,
    firmware: FirmwareDep,
    look: Annotated[
        NewLook,
        Query(description="`reifeos`: Seiten von ReifeOS einbauen, `original`: Datei wie sie ist"),
    ] = "original",
) -> FirmwareOut:
    _check_ready(firmware)
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_BYTES:
        raise problem(status.HTTP_413_CONTENT_TOO_LARGE, too_large())
    try:
        size = await firmware.receive(request.stream(), look)
    except FirmwareTooLargeError as exc:
        raise problem(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from None
    except ClientDisconnect:
        raise problem(status.HTTP_400_BAD_REQUEST, "Die Übertragung brach ab.") from None
    except FirmwareError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return _start(firmware, size)
