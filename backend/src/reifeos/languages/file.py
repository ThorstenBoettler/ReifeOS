# SPDX-License-Identifier: GPL-3.0-only
"""The language file: all texts in German and English, with room for the translation.

It is JSON, so that a text editor and an AI can both work with it::

    {
        "format": "reifeos-sprache",
        "version": 1,
        "language": "fr",
        "name": "Français",
        "texts": [{"id": "...", "de": "Anmelden", "en": "Log in", "translation": "Se connecter"}],
    }

Only ``id`` and ``translation`` count when it comes back. It may be a part of the texts: what
is not in the file stays as it is, an empty translation removes the one there was. A text
that would not work (a placeholder is missing) is left out and reported, the others count.

``version`` counts up when an older ReifeOS could not read a file any more.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from reifeos.languages.catalog import Text
from reifeos.translate import (
    BUILT_IN,
    CODE_PATTERN,
    DATE_ID,
    NUMBER_ID,
    is_date_sample,
    is_number_sample,
)

FORMAT: Final = "reifeos-sprache"
VERSION: Final = 1
NAME_MAX: Final = 40
HINTS: Final = [
    "Die Übersetzung kommt in „translation“, alles andere bleibt, wie es ist. Was leer bleibt, "
    "zeigt ReifeOS auf Englisch.",
    "Wörter in geschweiften Klammern sind Platzhalter wie {name}: genau so übernehmen. Ein „ | “ "
    "trennt Einzahl und Mehrzahl. Bei „format.“ steht, wie Zahl und Datum aussehen (nur Ziffern).",
    "Die Datei darf in mehreren Teilen zurückkommen, jeder mit „format“, „language“, „name“ und "
    "„texts“. Je Text reichen „id“ und „translation“.",
    "Put the translation into “translation” and leave everything else as it is. ReifeOS shows "
    "what stays empty in English.",
    "Words in curly brackets are placeholders such as {name}: keep them exactly. A “ | ” separates "
    "singular and plural. “format.” says how a number and a date look (digits only).",
    "The file may come back in several parts, each with “format”, “language”, “name” and “texts”. "
    "“id” and “translation” are enough for a text.",
]
"""For whoever translates, human or not."""
_PLACEHOLDER: Final = re.compile(r"\{(\w+)\}")
PLURAL: Final = " | "


class LanguageFileError(Exception):
    """The whole file is of no use; the message says why, in German."""


@dataclass(frozen=True, slots=True)
class Broken:
    """A translation that would not work, and why (in German)."""

    text: Text
    translation: str
    reason: str


@dataclass(slots=True)
class LanguageFile:
    code: str
    name: str
    texts: dict[str, str] = field(default_factory=dict)
    empty: set[str] = field(default_factory=set)
    """Ids in the file without a translation."""
    broken: list[Broken] = field(default_factory=list)
    unknown: int = 0
    """Texts this version of ReifeOS does not have (any more)."""


def write(
    code: str, name: str, version: str, texts: Iterable[Text], translations: Mapping[str, str]
) -> bytes:
    content = {
        "format": FORMAT,
        "version": VERSION,
        "language": code,
        "name": name,
        "reifeos": version,
        "hints": HINTS,
        "texts": [
            {
                "id": text.id,
                "de": text.german,
                "en": text.english,
                "translation": translations.get(text.id, ""),
            }
            for text in texts
        ],
    }
    return (json.dumps(content, ensure_ascii=False, indent=2) + "\n").encode()


def _placeholders(text: str) -> set[str]:
    return set(_PLACEHOLDER.findall(text))


def problem(text: Text, translation: str) -> str | None:
    """Why ``translation`` would not work for ``text``."""
    if text.id == NUMBER_ID:
        if not is_number_sample(translation):
            return "Hier steht die Zahl 1.234,5 so, wie man sie in der Sprache schreibt."
        return None
    if text.id == DATE_ID:
        if not is_date_sample(translation):
            return (
                "Hier steht das Datum 31.12.2026 so, wie man es in der Sprache schreibt, nur mit "
                "Ziffern."
            )
        return None
    german, english = _placeholders(text.german), _placeholders(text.english)
    there = _placeholders(translation)
    if missing := sorted((german & english) - there):
        return f"Der Platzhalter „{missing[0]}“ fehlt."
    if unknown := sorted(there - (german | english)):
        return f"Den Platzhalter „{unknown[0]}“ gibt es in diesem Text nicht."
    if re.search(r"[{}]", _PLACEHOLDER.sub("", translation)):
        return "Geschweifte Klammern stehen nur um Platzhalter."
    forms = text.german.count(PLURAL) + 1
    if forms > 1 and translation.count(PLURAL) + 1 != forms:
        return f"Hier stehen {forms} Formen, getrennt durch „ | “."
    return None


def _with_edges(source: str, translation: str) -> str:
    """``translation`` with the blanks and line breaks around ``source``, which are easily
    lost: such a text goes on with a value."""
    core = source.strip()
    before, _, after = source.partition(core)
    return before + translation.strip() + after


def _parse(data: bytes) -> dict[str, Any]:
    try:
        content = json.loads(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise LanguageFileError("Die Datei ist kein Text in UTF-8.") from None
    except json.JSONDecodeError as exc:
        raise LanguageFileError(
            f"Die Datei ist kein gültiges JSON, Zeile {exc.lineno}, Spalte {exc.colno}: {exc.msg}"
        ) from None
    except RecursionError:
        content = None
    if not isinstance(content, dict) or content.get("format") != FORMAT:
        raise LanguageFileError("Das ist keine Sprachdatei von ReifeOS.")
    version = content.get("version")
    if isinstance(version, int) and version > VERSION:
        raise LanguageFileError("Die Sprachdatei ist für eine neuere Version von ReifeOS.")
    return content


def check_language(code: object, name: object) -> tuple[str, str]:
    """The code and the name of a language, if they are good for one."""
    if not isinstance(code, str) or not re.fullmatch(CODE_PATTERN, code):
        raise LanguageFileError(
            "Das Kürzel der Sprache („language“) fehlt oder ist ungültig. Beispiele: fr, nl, pt-BR."
        )
    if code in BUILT_IN:
        raise LanguageFileError("Deutsch und Englisch sind eingebaut und bleiben, wie sie sind.")
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name.isprintable() or not 1 <= len(name) <= NAME_MAX:
        raise LanguageFileError(
            f"Der Name der Sprache („name“) fehlt oder ist länger als {NAME_MAX} Zeichen."
        )
    return code, name


def read(data: bytes, catalog: Mapping[str, Text]) -> LanguageFile:
    """What is in an uploaded file, each text checked."""
    content = _parse(data)
    code, name = check_language(content.get("language"), content.get("name"))
    entries = content.get("texts")
    if not isinstance(entries, list):
        raise LanguageFileError("In der Sprachdatei fehlt die Liste „texts“.")
    found = LanguageFile(code, name)
    for entry in entries:
        key = entry.get("id") if isinstance(entry, dict) else None
        text = catalog.get(key) if isinstance(key, str) else None
        if text is None:
            found.unknown += 1
            continue
        translation = entry.get("translation", "")
        if not isinstance(translation, str):
            found.broken.append(Broken(text, "", "Die Übersetzung ist kein Text."))
        elif not translation.strip():
            found.empty.add(text.id)
        elif reason := problem(text, translation.strip()):
            found.broken.append(Broken(text, translation, reason))
        else:
            found.texts[text.id] = _with_edges(text.german, translation)
    return found
