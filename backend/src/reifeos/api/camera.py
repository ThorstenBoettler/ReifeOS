# SPDX-License-Identifier: GPL-3.0-only
"""The picture of the webcam (step 3.6), see :mod:`reifeos.hardware.webcam`."""

import logging

from fastapi import APIRouter, Response, status

from reifeos.api.auth import NOT_LOGGED_IN, Context
from reifeos.api.common import problem
from reifeos.hardware import CameraError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/camera", tags=["Webcam"])

NO_CAMERA = "Es ist keine Webcam eingerichtet."


@router.get(
    "",
    summary="Ein aktuelles Bild der Webcam",
    description=(
        "Nimmt jetzt ein Bild auf (JPEG, Größe aus `[hardware] camera_width` und "
        "`camera_height`, wie bei Pi-Ager 640 x 480) und schickt es direkt, ohne es zu "
        "speichern. Das dauert etwa eine Sekunde, weil die Webcam erst 20 Bilder lang Licht "
        "und Farbe einstellt. Fragen mehrere Browser gleichzeitig, bekommen alle dasselbe Bild."
    ),
    response_class=Response,
    responses={
        200: {"content": {"image/jpeg": {}}, "description": "Das Bild"},
        401: {"description": NOT_LOGGED_IN},
        502: {"description": "Die Webcam liefert kein Bild, mit dem Grund"},
        503: {"description": NO_CAMERA},
    },
)
async def get_picture(ctx: Context) -> Response:
    if ctx.camera is None:
        raise problem(status.HTTP_503_SERVICE_UNAVAILABLE, NO_CAMERA)
    try:
        picture = await ctx.camera.snapshot()
    except CameraError as exc:
        logger.warning("No webcam picture: %s", exc)
        raise problem(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return Response(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
