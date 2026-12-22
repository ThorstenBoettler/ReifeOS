# SPDX-License-Identifier: GPL-3.0-only
"""The FastAPI application of the service."""

import sqlite3

from fastapi import APIRouter, Depends, FastAPI

from reifeos.api import auth, calibrations, history, operation, programs, settings, system
from reifeos.api.common import database_failed
from reifeos.api.context import ApiContext

DOCS_URL = "/api/docs"
OPENAPI_URL = "/api/openapi.json"

DESCRIPTION = """\
Schnittstelle des ReifeOS-Dienstes. Jeder Endpunkt verlangt eine Anmeldung, außer den
drei unter „Anmeldung“, mit denen man sie bekommt.

So geht es hier auf der Seite: beim ersten Start `POST /api/auth/setup`, sonst
`POST /api/auth/login` mit „Try it out“ ausführen. Der Browser bekommt dabei das
Sitzungs-Cookie und schickt es bei allen weiteren Aufrufen mit.

Fehler kommen als `{"detail": "..."}` mit dem Grund auf Deutsch. Ändert ein Aufruf
etwas und scheitert, ist nichts geändert. Zeiten sind Unix-Sekunden (UTC).
"""


def create_app(context: ApiContext) -> FastAPI:
    app = FastAPI(
        title="ReifeOS",
        version=context.version,
        description=DESCRIPTION,
        docs_url=DOCS_URL,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        openapi_url=OPENAPI_URL,
    )
    app.state.context = context
    app.add_exception_handler(sqlite3.Error, database_failed)
    app.include_router(auth.public_router)
    protected = APIRouter(dependencies=[Depends(auth.require_login)])
    for module in (operation, settings, programs, calibrations, history, auth, system):
        protected.include_router(module.router)
    app.include_router(protected)
    return app
