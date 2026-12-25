# SPDX-License-Identifier: GPL-3.0-only
"""The FastAPI application of the service."""

import sqlite3
from importlib import resources

from fastapi import APIRouter, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse

from reifeos.api import (
    auth,
    backup,
    calibrations,
    camera,
    display,
    history,
    languages,
    live,
    network,
    notifications,
    operation,
    programs,
    reports,
    restore,
    settings,
    system,
    timelapses,
    update,
    users,
    weight_goals,
)
from reifeos.api.common import database_failed, invalid, refused
from reifeos.api.context import ApiContext
from reifeos.api.page_language import PageLanguage
from reifeos.api.portal import PortalRedirect
from reifeos.api.web import METHODS, PACKAGE_DIR, WebInterface

DOCS_URL = "/api/docs"
OPENAPI_URL = "/api/openapi.json"

DESCRIPTION = """\
Schnittstelle des ReifeOS-Dienstes. Jeder Endpunkt verlangt eine Anmeldung, außer den
drei unter „Anmeldung“, mit denen man sie bekommt, und den Texten für die Login-Seite unter
„Sprachen“.

Was ein Benutzer darf, hängt von seiner Rolle ab: Ein Viewer sieht nur zu, ein User bedient
auch den Schrank (Regelung, Sollwerte, Programme, Licht, Timelapse), ein Admin darf alles.
Reicht die Rolle nicht, kommt 403.

So geht es hier auf der Seite: beim ersten Start `POST /api/auth/setup`, sonst
`POST /api/auth/login` mit „Try it out“ ausführen. Der Browser bekommt dabei das
Sitzungs-Cookie und schickt es bei allen weiteren Aufrufen mit.

Fehler kommen als `{"detail": "...", "detail_en": "..."}` mit dem Grund auf Deutsch und auf
Englisch. Passt ein Wert nicht zu dieser Beschreibung (422), ist `detail` eine Liste, je
Eintrag mit `msg` und `msg_en`. Ändert ein Aufruf etwas und scheitert, ist nichts geändert.
Meldungen, die der Dienst selbst schreibt, haben das Englische in einem Feld mit `_en`
daneben (`message` und `message_en`). Nennt das Cookie `reifeos_language` eine hochgeladene
Sprache (zum Beispiel `fr`), stehen die Felder mit `_en` in dieser. Zeiten sind
Unix-Sekunden (UTC).

Live-Daten: Der WebSocket `/api/live` (nicht in dieser Liste) schickt Status, Ereignisse
und gespeicherte Messwerte, sobald sie sich ändern, jeweils als
`{"type": "status" | "event" | "measurement", "data": {...}}`. Ohne Anmeldung schließt er
sofort mit Code 4401. Zum Ausprobieren: `GET /api/live/view`.
"""


async def docs(_request: Request) -> HTMLResponse:
    """Swagger UI with a way back into the app; FastAPI's own page has none."""
    page = resources.files("reifeos.api").joinpath("docs.html").read_text(encoding="utf-8")
    return HTMLResponse(page)


def create_app(context: ApiContext, *, web: bool = True) -> FastAPI:
    """The API; with ``web`` also the web interface on every other path."""
    app = FastAPI(
        title="ReifeOS",
        version=context.version,
        description=DESCRIPTION,
        docs_url=None,
        redoc_url=None,
        openapi_url=OPENAPI_URL,
    )
    app.state.context = context
    app.add_exception_handler(sqlite3.Error, database_failed)
    app.add_exception_handler(HTTPException, refused)
    app.add_exception_handler(RequestValidationError, invalid)
    app.add_middleware(PageLanguage)
    app.add_middleware(PortalRedirect)
    app.router.add_route(DOCS_URL, docs, include_in_schema=False)
    app.include_router(auth.public_router)
    app.include_router(languages.public_router)
    app.include_router(live.router)  # checks the login itself: WebSockets have no 401
    protected = APIRouter(dependencies=[Depends(auth.require_role)])
    for module in (
        operation,
        settings,
        programs,
        reports,
        calibrations,
        weight_goals,
        history,
        notifications,
        auth,
        system,
        network,
        backup,
        restore,
        update,
        display,
        camera,
        timelapses,
        users,
        languages,
    ):
        protected.include_router(module.router)
    protected.include_router(live.view_router)
    app.include_router(protected)
    if web:  # last: everything the API does not have is the web interface
        interface = WebInterface(context.settings.web_dir or PACKAGE_DIR)
        app.router.add_route(
            "/{path:path}", interface.respond, methods=METHODS, include_in_schema=False
        )
    return app
