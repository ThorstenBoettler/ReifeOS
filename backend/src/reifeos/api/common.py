# SPDX-License-Identifier: GPL-3.0-only
"""What the endpoints for operation and settings (step 3.2) share."""

import logging
import sqlite3
from collections.abc import Callable, Mapping
from typing import Annotated, Any, ClassVar

from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, computed_field
from starlette.exceptions import HTTPException as StarletteHTTPException

from reifeos.api.auth import NOT_LOGGED_IN, Context
from reifeos.api.page_language import translated
from reifeos.cabinet import Cabinet
from reifeos.helper.client import HelperClient, HelperUnavailableError
from reifeos.helper.protocol import HelperError, InvalidRequestError, Kind
from reifeos.translate import CODE_PATTERN

logger = logging.getLogger(__name__)

NOT_READY = "Der Schrank ist nicht verbunden."
DATABASE_FAILED = "Die Datenbank meldet einen Fehler, es wurde nichts geändert"

RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"description": NOT_LOGGED_IN},
    403: {"description": "Die Rolle des Benutzers reicht dafür nicht."},
    500: {"description": f"{DATABASE_FAILED}: ..."},
}
"""Answers every endpoint of step 3.2 can give, for the documentation."""


def get_cabinet(ctx: Context) -> Cabinet:
    if ctx.cabinet is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_READY)
    return ctx.cabinet


CabinetDep = Annotated[Cabinet, Depends(get_cabinet)]
LanguageQuery = Annotated[
    str,
    Query(
        alias="lang",
        pattern=CODE_PATTERN,
        description="Sprache der Datei: `de`, `en` oder das Kürzel einer hochgeladenen Sprache",
    ),
]


DEMO = "Im Demo-Modus geht das nicht. Bitte erst unter „Hardware“ ausschalten."


def problem(status_code: int, detail: str) -> HTTPException:
    """An answer with an error, with the reason in German; :func:`refused` adds the English."""
    return HTTPException(status_code, detail)


async def refused(request: Request, exc: Exception) -> Response:
    """``{"detail": "...", "detail_en": "..."}``: the reason in German and in English (or
    the language of the page, :mod:`reifeos.api.page_language`)."""
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code in (status.HTTP_204_NO_CONTENT, status.HTTP_304_NOT_MODIFIED):
        return Response(status_code=exc.status_code, headers=exc.headers)
    return _failed(exc.status_code, exc.detail, exc.headers)


def _failed(status_code: int, detail: str, headers: Mapping[str, str] | None = None) -> Response:
    content = {"detail": detail, "detail_en": translated(detail)}
    return JSONResponse(content, status_code, headers)


async def invalid(request: Request, exc: Exception) -> Response:
    """FastAPI's list of the values that are not valid; ``msg_en`` next to every ``msg``."""
    assert isinstance(exc, RequestValidationError)
    errors = [{**error, "msg_en": translated(error["msg"])} for error in exc.errors()]
    return JSONResponse({"detail": jsonable_encoder(errors)}, status.HTTP_422_UNPROCESSABLE_CONTENT)


class Said(BaseModel):
    """An answer with a text of the service."""

    message: str

    EVENTS: ClassVar[tuple[str, ...]] = ()
    """The events whose text ``message`` can be."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def message_en(self) -> str:
        """``message`` in English (or the language of the page); German where there is no
        translation."""
        return translated(self.message, *self.EVENTS)


async def database_failed(request: Request, exc: Exception) -> Response:
    """A failed read or write: the caller learns it, the transaction was rolled back."""
    logger.error("%s %s: database error: %s", request.method, request.url.path, exc)
    assert isinstance(exc, sqlite3.Error)
    return _failed(status.HTTP_500_INTERNAL_SERVER_ERROR, f"{DATABASE_FAILED}: {exc}")


NO_HELPER = "Der Systemhelfer ist in diesem Dienst nicht eingerichtet."
HELPER_STATUS: dict[Kind, int] = {
    Kind.INVALID: status.HTTP_422_UNPROCESSABLE_CONTENT,
    Kind.CONFLICT: status.HTTP_409_CONFLICT,
    Kind.FAILED: status.HTTP_502_BAD_GATEWAY,
    Kind.UNKNOWN: status.HTTP_501_NOT_IMPLEMENTED,
}
HELPER_RESPONSES: dict[int | str, dict[str, Any]] = {
    **RESPONSES,
    502: {"description": "Das System hat die Änderung abgelehnt, der Grund steht dabei."},
    503: {"description": "Der Systemhelfer läuft nicht (auf dem PC mit dem Simulator normal)."},
}
"""Answers of the endpoints that use the system helper (step 3.5)."""


def get_helper(ctx: Context) -> HelperClient:
    if ctx.helper is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NO_HELPER)
    return ctx.helper


HelperDep = Annotated[HelperClient, Depends(get_helper)]


async def ask(helper: HelperClient, action: str, args: dict[str, Any] | None = None) -> Any:
    """The result of ``action`` in the system helper, or the right error answer."""
    try:
        return await helper.call(action, args)
    except HelperUnavailableError as exc:
        raise problem(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    except HelperError as exc:
        raise problem(HELPER_STATUS.get(exc.kind, status.HTTP_502_BAD_GATEWAY), str(exc)) from None


def checked[T](check: Callable[[object], T], value: object) -> T:
    """``check(value)`` from :mod:`reifeos.helper.checks`, its refusal as answer 422."""
    try:
        return check(value)
    except InvalidRequestError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
