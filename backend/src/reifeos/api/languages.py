# SPDX-License-Identifier: GPL-3.0-only
"""More languages than German and English (0.21.0): the language files and what is in them.

Which languages there are and their texts for the interface is public, since the login page
is in the language of the browser too. The files are for admins.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request, Response, status
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from reifeos.api.auth import Context
from reifeos.api.common import RESPONSES, problem
from reifeos.api.page_language import translated
from reifeos.languages.catalog import NoInterfaceError
from reifeos.languages.file import NAME_MAX, LanguageFileError
from reifeos.languages.service import (
    LanguageInfo,
    LanguageInUseError,
    Languages,
    UnknownLanguageError,
)
from reifeos.translate import CODE_PATTERN

PATH = "/api/languages"
TAGS: list[Any] = ["Sprachen"]
public_router = APIRouter(prefix=PATH, tags=TAGS)
router = APIRouter(prefix=PATH, tags=TAGS, responses=RESPONSES)

MAX_BYTES = 4 * 1024 * 1024
"""A complete file has about 0.4 MB."""
BROKEN_SHOWN = 50
UNKNOWN = "Diese Sprache ist nicht hochgeladen."

Code = Annotated[
    str, Path(pattern=CODE_PATTERN, description="Kürzel der Sprache, z. B. `fr` oder `pt-BR`")
]


class LanguageOut(BaseModel):
    code: str
    name: str
    """In the language itself, e.g. "Français"."""
    translated: int
    """Texts that are translated; the others are in English."""
    total: int
    """Texts this version of ReifeOS has."""
    changed_at: int

    @classmethod
    def of(cls, info: LanguageInfo) -> "LanguageOut":
        return cls(
            code=info.code,
            name=info.name,
            translated=info.translated,
            total=info.total,
            changed_at=info.changed_at,
        )


class BrokenText(BaseModel):
    id: str
    german: str
    english: str
    translation: str
    reason: str
    reason_en: str


class UploadOut(BaseModel):
    language: LanguageOut
    added: int
    changed: int
    removed: int
    """Translations the file has empty."""
    unknown: int
    """Texts in the file that this version of ReifeOS does not have."""
    broken: int
    """Translations that would not work; they are left out."""
    broken_texts: list[BrokenText]
    """The first ones of them, and what is wrong."""


def _languages(ctx: Context) -> Languages:
    assert ctx.languages is not None
    return ctx.languages


@public_router.get("", summary="Alle hochgeladenen Sprachen")
async def list_languages(ctx: Context) -> list[LanguageOut]:
    """Deutsch und Englisch sind eingebaut und stehen nicht in der Liste. Ohne Anmeldung
    erreichbar, auch der Login ist in der Sprache des Browsers."""
    return [] if ctx.languages is None else [LanguageOut.of(i) for i in ctx.languages.uploaded]


@public_router.get(
    "/{code}/interface",
    summary="Die übersetzten Texte der Oberfläche",
    responses={404: {"description": UNKNOWN}},
)
async def get_interface(code: Code, ctx: Context) -> dict[str, str]:
    """Nur was übersetzt ist, je Text sein Platz in der Oberfläche. Ohne Anmeldung
    erreichbar."""
    try:
        return await _languages(ctx).interface(code)
    except UnknownLanguageError:
        raise problem(status.HTTP_404_NOT_FOUND, UNKNOWN) from None
    except NoInterfaceError as exc:
        raise problem(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None


@router.get(
    "/{code}/file",
    summary="Sprachdatei herunterladen, für eine neue Sprache die leere Vorlage",
    description=(
        "Alle Texte auf Deutsch und Englisch mit der Übersetzung, soweit es sie gibt. Mit "
        "`missing=true` nur die Texte, denen sie fehlt. Der Aufbau steht in "
        "`docs/sprachdatei.md`."
    ),
    response_class=Response,
    responses={
        200: {"content": {"application/json": {}}, "description": "Die Datei"},
        422: {"description": "Deutsch und Englisch sind eingebaut."},
    },
)
async def get_file(
    code: Code,
    ctx: Context,
    name: Annotated[
        str,
        Query(max_length=NAME_MAX, description="Name einer neuen Sprache, wie sie sich nennt"),
    ] = "",
    missing: Annotated[bool, Query(description="Nur was noch nicht übersetzt ist")] = False,
) -> Response:
    try:
        data = await _languages(ctx).file(code, name or code, missing_only=missing)
    except LanguageFileError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except NoInterfaceError as exc:
        raise problem(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    file_name = f"reifeos-{code}{'-rest' if missing else ''}.json"
    headers = {
        "Content-Disposition": f'attachment; filename="{file_name}"',
        "Cache-Control": "no-store",
    }
    return Response(data, media_type="application/json", headers=headers)


async def _body(request: Request) -> bytes:
    data = bytearray()
    try:
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_BYTES:
                raise problem(
                    status.HTTP_413_CONTENT_TOO_LARGE,
                    f"Die Datei ist größer als {MAX_BYTES // (1024 * 1024)} MB.",
                )
    except ClientDisconnect:
        raise problem(status.HTTP_400_BAD_REQUEST, "Die Übertragung brach ab.") from None
    return bytes(data)


@router.put(
    "",
    summary="Sprachdatei hochladen",
    description=(
        "Die Datei ist der Inhalt der Anfrage. Welche Sprache es ist, steht in ihr. Sie darf "
        "auch nur einen Teil der Texte haben: Was fehlt, bleibt, wie es ist; was leer ist, wird "
        "entfernt. Übersetzungen, die nicht gehen, etwa ohne ihren Platzhalter, lässt ReifeOS "
        "weg und nennt sie. Die Sprache gilt sofort."
    ),
    responses={
        413: {"description": "Die Datei ist zu groß."},
        422: {"description": "Das ist keine brauchbare Sprachdatei; nichts ist geändert."},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {"type": "object"}}},
        }
    },
)
async def put_file(request: Request, ctx: Context) -> UploadOut:
    data = await _body(request)
    try:
        done = await _languages(ctx).upload(data)
    except LanguageFileError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except NoInterfaceError as exc:
        raise problem(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    language = done.language
    await ctx.events.emit(
        "language_changed",
        "info",
        f"Sprache „{language.name}“ hochgeladen (im Browser): {language.translated} von "
        f"{language.total} Texten übersetzt.",
    )
    return UploadOut(
        language=LanguageOut.of(language),
        added=done.added,
        changed=done.changed,
        removed=done.removed,
        unknown=done.unknown,
        broken=len(done.broken),
        broken_texts=[
            BrokenText(
                id=broken.text.id,
                german=broken.text.german,
                english=broken.text.english,
                translation=broken.translation,
                reason=broken.reason,
                reason_en=translated(broken.reason),
            )
            for broken in done.broken[:BROKEN_SHOWN]
        ],
    )


@router.delete(
    "/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Hochgeladene Sprache löschen",
    responses={
        404: {"description": UNKNOWN},
        409: {"description": "Sie ist die Systemsprache."},
    },
)
async def delete_language(code: Code, ctx: Context) -> Response:
    """Browser, die sie benutzen, wechseln beim nächsten Öffnen zu Deutsch oder Englisch."""
    try:
        name = await _languages(ctx).delete(code)
    except UnknownLanguageError:
        raise problem(status.HTTP_404_NOT_FOUND, UNKNOWN) from None
    except LanguageInUseError as exc:
        raise problem(status.HTTP_409_CONFLICT, str(exc)) from None
    await ctx.events.emit("language_changed", "info", f"Sprache „{name}“ gelöscht (im Browser).")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
