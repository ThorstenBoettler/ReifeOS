# SPDX-License-Identifier: GPL-3.0-only
"""The languages of this Pi: German, English and what an admin has uploaded.

They are in the database, so a backup has them. In memory are only the texts of the service
(:func:`reifeos.translate.use_uploaded`); those of the interface go to the browser as they
are asked for.
"""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from reifeos import translate
from reifeos.control import settings as control_settings
from reifeos.db import Database, settings
from reifeos.db import languages as languages_db
from reifeos.db.languages import StoredLanguage
from reifeos.languages import catalog, file
from reifeos.languages.catalog import INTERFACE_PREFIX, NoInterfaceError, Text
from reifeos.languages.file import Broken, LanguageFileError

logger = logging.getLogger(__name__)

MAX_LANGUAGES = 20


class UnknownLanguageError(Exception):
    """Nobody has uploaded this language."""


class LanguageInUseError(Exception):
    """It is the system language; the message says so, in German."""


@dataclass(frozen=True, slots=True)
class LanguageInfo:
    code: str
    name: str
    translated: int
    total: int
    """How many texts this version of ReifeOS has."""
    changed_at: int


@dataclass(frozen=True, slots=True)
class Upload:
    """What an uploaded file did."""

    language: LanguageInfo
    added: int
    changed: int
    removed: int
    unknown: int
    broken: list[Broken]


def _info(stored: StoredLanguage, texts: Mapping[str, Text]) -> LanguageInfo:
    translated = len(stored.texts.keys() & texts.keys())
    return LanguageInfo(stored.code, stored.name, translated, len(texts), stored.changed_at)


def _for_service(stored: StoredLanguage) -> translate.Uploaded:
    return translate.Uploaded(
        {key: text for key, text in stored.texts.items() if not key.startswith(INTERFACE_PREFIX)}
    )


class Languages:
    def __init__(self, db: Database, web_dir: Path, version: str) -> None:
        self._db = db
        self._web_dir = web_dir
        self._version = version
        self._lock = asyncio.Lock()
        self._infos: dict[str, LanguageInfo] = {}
        self._words: dict[str, translate.Uploaded] = {}

    @property
    def uploaded(self) -> list[LanguageInfo]:
        return sorted(self._infos.values(), key=lambda info: info.name.casefold())

    async def _catalog(self) -> dict[str, Text]:
        return await asyncio.to_thread(catalog.load, self._web_dir)

    async def load(self) -> None:
        """What is stored, at the start of the service. A language is never a reason for the
        cabinet to stand still: without its texts the service writes English."""
        try:
            stored = await self._db.read(languages_db.get_all)
            texts = await self._catalog() if stored else {}
        except NoInterfaceError as exc:
            logger.warning("Uploaded languages not loaded: %s", exc)
            return
        except Exception:
            logger.exception("Could not load the uploaded languages")
            return
        for language in stored:
            self._infos[language.code] = _info(language, texts)
            self._words[language.code] = _for_service(language)
        translate.use_uploaded(self._words)

    async def file(self, code: str, name: str, *, missing_only: bool = False) -> bytes:
        """The language file with the translations there are, or only with the other texts.
        For a language nobody has uploaded yet it is the empty template."""
        stored = await self._db.read(partial(languages_db.get, code=code))
        if stored is None:
            code, name = file.check_language(code, name)
            stored = StoredLanguage(code, name, {}, 0)
        texts = await self._catalog()
        wanted = [t for t in texts.values() if not (missing_only and t.id in stored.texts)]
        return await asyncio.to_thread(
            file.write, stored.code, stored.name, self._version, wanted, stored.texts
        )

    async def interface(self, code: str) -> dict[str, str]:
        """The translated texts of the interface by their place in it (``login.title``)."""
        if code not in self._infos:
            raise UnknownLanguageError(code)
        stored = await self._db.read(partial(languages_db.get, code=code))
        if stored is None:
            raise UnknownLanguageError(code)
        texts = await self._catalog()
        return {
            key.removeprefix(INTERFACE_PREFIX).rpartition("#")[0]: text
            for key, text in stored.texts.items()
            if key.startswith(INTERFACE_PREFIX) and key in texts
        }

    async def upload(self, data: bytes) -> Upload:
        """Take a language file, whole or in part. Raises :class:`LanguageFileError`."""
        async with self._lock:
            texts = await self._catalog()
            new = await asyncio.to_thread(file.read, data, texts)
            stored = await self._db.read(partial(languages_db.get, code=new.code))
            if stored is None and len(self._infos) >= MAX_LANGUAGES:
                raise LanguageFileError(f"Mehr als {MAX_LANGUAGES} Sprachen gehen nicht.")
            before = {} if stored is None else stored.texts
            before = {key: text for key, text in before.items() if key in texts}
            removed = (before.keys() & new.empty) - new.texts.keys()
            after = {key: text for key, text in before.items() if key not in removed} | new.texts
            if not after:
                raise LanguageFileError("In der Datei ist kein brauchbarer Text übersetzt.")
            await self._db.write(
                partial(languages_db.save, code=new.code, name=new.name, texts=after)
            )
            language = await self._db.read(partial(languages_db.get, code=new.code))
            assert language is not None
            info = _info(language, texts)
            self._infos[new.code] = info
            self._words[new.code] = _for_service(language)
            translate.use_uploaded(self._words)
        return Upload(
            info,
            added=len(new.texts.keys() - before.keys()),
            changed=sum(before.get(key, text) != text for key, text in new.texts.items()),
            removed=len(removed),
            unknown=new.unknown,
            broken=new.broken,
        )

    async def delete(self, code: str) -> str:
        """Forget a language; returns its name."""
        async with self._lock:
            info = self._infos.get(code)
            if info is None:
                raise UnknownLanguageError(code)
            system = await self._db.read(partial(settings.get, key=control_settings.SYSTEM_KEY))
            if isinstance(system, dict) and system.get("language") == code:
                raise LanguageInUseError(
                    f"„{info.name}“ ist die Systemsprache. Bitte dort erst eine andere wählen."
                )
            await self._db.write(partial(languages_db.delete, code=code))
            del self._infos[code]
            del self._words[code]
            translate.use_uploaded(self._words)
        return info.name
