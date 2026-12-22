# SPDX-License-Identifier: GPL-3.0-only
"""The FastAPI application of the service."""

from fastapi import APIRouter, Depends, FastAPI

from reifeos.api import auth, system
from reifeos.api.context import ApiContext

DOCS_URL = "/api/docs"
OPENAPI_URL = "/api/openapi.json"

DESCRIPTION = """\
Schnittstelle des ReifeOS-Dienstes. Jeder Endpunkt verlangt eine Anmeldung, außer den
drei unter „Anmeldung“, mit denen man sie bekommt.

So geht es hier auf der Seite: beim ersten Start `POST /api/auth/setup`, sonst
`POST /api/auth/login` mit „Try it out“ ausführen. Der Browser bekommt dabei das
Sitzungs-Cookie und schickt es bei allen weiteren Aufrufen mit.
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
    app.include_router(auth.public_router)
    protected = APIRouter(dependencies=[Depends(auth.require_login)])
    protected.include_router(auth.router)
    protected.include_router(system.router)
    app.include_router(protected)
    return app
