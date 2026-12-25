# SPDX-License-Identifier: GPL-3.0-only
"""The language of the page a request comes from, for the texts of the service in an answer.

The API sends its own texts in German and, in a field with ``_en`` beside it, in English:
the page shows the one that fits and can change between both at once. With an uploaded
language (:mod:`reifeos.languages`) the page says which one in the cookie :data:`COOKIE`,
and the fields with ``_en`` are in that language. A cookie, because it comes along with
everything the page asks for, the live WebSocket and files included.
"""

from contextvars import ContextVar
from typing import Final

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from reifeos.translate import Language, exists, phrase_text

COOKIE: Final = "reifeos_language"

_language: ContextVar[Language] = ContextVar("page language", default="en")


def page_language() -> Language:
    """What the fields with ``_en`` are written in: the uploaded language, else English."""
    return _language.get()


def translated(text: str, *kinds: str) -> str:
    """:func:`~reifeos.translate.phrase_text` for a field with ``_en``."""
    return phrase_text(text, *kinds, language=page_language())


class PageLanguage:
    """Notes the language of the page for everything that answers the request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            wanted = HTTPConnection(scope).cookies.get(COOKIE, "en")
            _language.set("en" if wanted == "de" or not exists(wanted) else wanted)
        await self.app(scope, receive, send)
