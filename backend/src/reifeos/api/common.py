# SPDX-License-Identifier: GPL-3.0-only
"""What the endpoints for operation and settings (step 3.2) share."""

import logging
import sqlite3
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from reifeos.api.auth import NOT_LOGGED_IN, Context
from reifeos.cabinet import Cabinet

logger = logging.getLogger(__name__)

NOT_READY = "Der Schrank ist nicht verbunden."
DATABASE_FAILED = "Die Datenbank meldet einen Fehler, es wurde nichts geändert"

RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"description": NOT_LOGGED_IN},
    500: {"description": f"{DATABASE_FAILED}: ..."},
}
"""Answers every endpoint of step 3.2 can give, for the documentation."""


def get_cabinet(ctx: Context) -> Cabinet:
    if ctx.cabinet is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_READY)
    return ctx.cabinet


CabinetDep = Annotated[Cabinet, Depends(get_cabinet)]


def problem(status_code: int, detail: str) -> HTTPException:
    """An answer with an error, ``{"detail": "..."}`` with the reason in German."""
    return HTTPException(status_code, detail)


async def database_failed(request: Request, exc: Exception) -> JSONResponse:
    """A failed read or write: the caller learns it, the transaction was rolled back."""
    logger.error("%s %s: database error: %s", request.method, request.url.path, exc)
    assert isinstance(exc, sqlite3.Error)
    return JSONResponse(
        {"detail": f"{DATABASE_FAILED}: {exc}"}, status.HTTP_500_INTERNAL_SERVER_ERROR
    )
