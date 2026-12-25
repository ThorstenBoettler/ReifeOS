# SPDX-License-Identifier: GPL-3.0-only
"""Live data over a WebSocket (step 3.3): ``/api/live``.

Pi-Ager's web pages ask the Pi every 5 to 10 seconds, with six timers: current values,
status, aging program, server time and two charts. Here the browser opens one
WebSocket, and the service sends what changed when it changed. Each message is a JSON
object with ``type`` and ``data``:

* ``status``: as ``GET /api/status``; at once after connecting, then whenever it
  changes (every measurement round, every relay, the switch, settings, programs,
  faults). An unchanged status is not sent again.
* ``event``: every new event, as one entry of ``GET /api/events`` (``id`` is ``null``
  if the database could not store it).
* ``measurement``: every measurement as it is stored, to extend a chart from
  ``GET /api/history/measurements``.
* ``account``: who is logged in (``id``, ``name``, ``role`` as in ``GET /api/auth``); at once
  after connecting, then whenever they get another name or role, so that the page shows what
  they may do now.

All of it is what a viewer may see too (:mod:`reifeos.api.permissions`), so a session of
any role is enough.

The browser sends nothing; what it sends is ignored. Login as everywhere: the browser
sends the session cookie along. Without a valid session the service closes the
connection right after opening it, with code :data:`NOT_LOGGED_IN_CODE` (4401) and the
reason "nicht angemeldet", also later when the session ends (logout, new password, user
removed); the page then shows the login. That is checked at once when something about the
logins changes (:meth:`ApiContext.logins_changed`), and every :data:`SESSION_CHECK_S`. A
page of another web site cannot connect (its ``Origin`` differs from the host), it gets
HTTP 403.

The service never waits for a browser: one that does not take a message within
:data:`SEND_TIMEOUT_S`, or falls behind by more than :data:`reifeos.core.feed.MAX_PENDING`
events and measurements, is disconnected (code 1013) and connects anew. uvicorn checks
every 20 s that the browser is still there (ping).

``GET /api/live/view`` is a plain page to watch it, until the interface of phase 4.
"""

import asyncio
import contextlib
import dataclasses
import json
import logging
from importlib import resources
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from starlette.datastructures import Headers

from reifeos.api import auth
from reifeos.api.common import NOT_READY, RESPONSES
from reifeos.api.context import ApiContext
from reifeos.api.operation import status_of
from reifeos.api.page_language import page_language
from reifeos.cabinet import Cabinet
from reifeos.core.feed import Item, LiveEvent, Watcher
from reifeos.db.auth import Session
from reifeos.translate import event_text

logger = logging.getLogger(__name__)

PATH = "/api/live"
NOT_LOGGED_IN_CODE = 4401
"""Close code without a valid session (4000 to 4999 are for applications)."""
TRY_AGAIN_CODE = 1013
"""Close code when the browser should connect again later (too slow, too many)."""
MAX_CONNECTIONS = 20
"""Browsers watching at once, at most (as many as there can be sessions)."""
SEND_TIMEOUT_S = 10.0
SETTLE_S = 0.1
"""Wait this long after a change, so that a measurement and the relays it switches go
out as one status."""
SESSION_CHECK_S = 60.0
"""How often a connection checks that its session still holds."""

TOO_SLOW = "Zu langsam, bitte neu verbinden."
TOO_MANY = "Zu viele Live-Verbindungen, höchstens {max}."

router = APIRouter()
view_router = APIRouter(prefix=PATH, tags=["Betrieb"], responses=RESPONSES)


def same_origin(headers: Headers) -> bool:
    """The page that opens the WebSocket comes from this service.

    Browsers always send ``Origin`` with a WebSocket; a program without one (a script,
    ``curl``) still needs the session cookie. Behind a reverse proxy the port may differ.
    """
    origin = headers.get("origin")
    if origin is None:
        return True
    parts = urlsplit(origin)
    host = headers.get("host", "")
    if parts.scheme not in {"http", "https"}:
        return False
    if parts.netloc.lower() == host.lower():
        return True
    # A reverse proxy for HTTPS (Nginx Proxy Manager: Host $host) passes the name without
    # the port it listens on, e.g. 8443. A page of another site cannot add the header.
    proxied = "x-forwarded-proto" in headers
    return proxied and parts.hostname == urlsplit(f"//{host}").hostname


def message(kind: str, data: str) -> str:
    return f'{{"type":"{kind}","data":{data}}}'


def item_message(item: Item) -> str:
    """What the browser gets; an event looks as in ``GET /api/events``."""
    kind = "event" if isinstance(item, LiveEvent) else "measurement"
    data = dataclasses.asdict(item)
    if isinstance(item, LiveEvent):
        data["message_en"] = event_text(item.kind, item.message, page_language())
        data["acknowledged_at"] = None
    return message(kind, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


@router.websocket(PATH)
async def live(websocket: WebSocket) -> None:
    ctx: ApiContext = websocket.app.state.context
    if not same_origin(websocket.headers):
        logger.warning(
            "Live connection from another site refused: %s", websocket.headers.get("origin")
        )
        await websocket.close()  # before accepting: HTTP 403
        return
    await websocket.accept()
    token = websocket.cookies.get(auth.COOKIE)
    session = None if token is None else await auth.valid_session(ctx, token)
    if session is None:
        await websocket.close(NOT_LOGGED_IN_CODE, auth.NOT_LOGGED_IN)
        return
    assert token is not None
    cabinet = ctx.cabinet
    if cabinet is None:
        await websocket.close(TRY_AGAIN_CODE, NOT_READY)
        return
    feed = cabinet.core.feed
    if feed.watchers >= MAX_CONNECTIONS:
        await websocket.close(TRY_AGAIN_CODE, TOO_MANY.format(max=MAX_CONNECTIONS))
        return
    with feed.watch() as watcher:
        receiving = asyncio.create_task(_receive(websocket))
        sending = asyncio.create_task(_send(websocket, ctx, cabinet, watcher, token, session))
        try:
            await asyncio.wait({receiving, sending}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (receiving, sending):
                task.cancel()
            for task in (receiving, sending):
                with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect):
                    await task


async def _receive(websocket: WebSocket) -> None:
    """Until the browser goes away; what it sends is ignored."""
    while (await websocket.receive())["type"] != "websocket.disconnect":
        pass


async def _send(
    websocket: WebSocket,
    ctx: ApiContext,
    cabinet: Cabinet,
    watcher: Watcher,
    token: str,
    session: Session,
) -> None:
    loop = asyncio.get_running_loop()
    next_check = loop.time()  # at once: something may have changed since the first check
    seen_changes = ctx.login_changes
    # the page asked who is logged in before it connected: what changed since then, or while the
    # connection was gone, it only learns if the first messages say it
    account: auth.Account | None = None
    last_status = ""
    while True:
        # a login that changed during the pause below has woken this connection already, and
        # what woke it is taken: do not wait for the next one
        if ctx.login_changes == seen_changes:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(watcher.wait(), max(next_check - loop.time(), 0.0))
        texts: list[str] = []
        if loop.time() >= next_check or ctx.login_changes != seen_changes:
            seen_changes = ctx.login_changes
            checked = await auth.valid_session(ctx, token)
            if checked is None:
                await websocket.close(NOT_LOGGED_IN_CODE, auth.NOT_LOGGED_IN)
                return
            session = checked
            await auth.touch(ctx, session)
            next_check = loop.time() + SESSION_CHECK_S
            if auth.Account.of(session.user) != account:
                account = auth.Account.of(session.user)
                texts.append(message("account", account.model_dump_json()))
        await asyncio.sleep(SETTLE_S)
        if watcher.overflowed:
            logger.warning("Live connection too slow, closed")
            await websocket.close(TRY_AGAIN_CODE, TOO_SLOW)
            return
        items, changed = watcher.take()
        texts += [item_message(item) for item in items]
        if changed:
            status = status_of(cabinet, cabinet.wall_clock())
            compared = status.model_dump_json(exclude={"time"})
            if compared != last_status:
                last_status = compared
                texts.append(message("status", status.model_dump_json()))
        for text in texts:
            try:
                await asyncio.wait_for(websocket.send_text(text), SEND_TIMEOUT_S)
            except TimeoutError:
                logger.warning("Live connection took no message for %.0f s, closed", SEND_TIMEOUT_S)
                return  # uvicorn closes the connection


@view_router.get(
    "/view",
    response_class=HTMLResponse,
    summary="Seite zum Ausprobieren der Live-Daten",
    description="Zeigt Status und Nachrichten von `/api/live`, bis die Oberfläche kommt.",
)
async def view() -> HTMLResponse:
    page = resources.files("reifeos.api").joinpath("live_view.html").read_text(encoding="utf-8")
    return HTMLResponse(page)
