# SPDX-License-Identifier: GPL-3.0-only
"""Every text there is to translate, in German and in English, by its id.

An id names where the text belongs and ends with a digest of the German text
(``interface.login.title#1a2b3c4d``). A text that changes with an update gets a new id: its
old translation no longer counts, and it is one of the missing texts until somebody
translates the new one. Until then it is in English, as all missing ones are.

The texts of the interface come from the file :data:`INTERFACE`, which ``npm run build``
puts next to the interface (``frontend/vite.config.ts``).
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from reifeos.report.words import ENGLISH as REPORT
from reifeos.translate import (
    CHANGES,
    DATE,
    DATE_ID,
    NUMBER,
    NUMBER_ID,
    has_words,
    shown,
    text_id,
)

INTERFACE: Final = "texts.json"
INTERFACE_PREFIX: Final = "interface."


@dataclass(frozen=True, slots=True)
class Text:
    id: str
    german: str
    english: str


class NoInterfaceError(Exception):
    """This package has no interface, so its texts are not known; the message is in German."""


def _interface(web_dir: Path) -> Iterator[Text]:
    try:
        texts = json.loads((web_dir / INTERFACE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise NoInterfaceError(
            "In diesem Paket fehlt die Oberfläche, darum gibt es keine Sprachdateien."
        ) from None
    for key, (german, english) in texts.items():
        yield Text(key, german, english)


def _service() -> Iterator[Text]:
    from reifeos.translate_en import EVENTS, PHRASES  # large, and seldom needed

    yield Text(NUMBER_ID, NUMBER, "1,234.5")
    yield Text(DATE_ID, DATE, "Dec 31, 2026")
    groups = [("event", texts) for texts in EVENTS.values()]
    groups += [("service", PHRASES), ("report", REPORT), ("value", CHANGES)]
    for context, texts in groups:
        for german, english in texts.items():
            if has_words(german):
                yield Text(text_id(context, german), shown(german), english)


def load(web_dir: Path) -> dict[str, Text]:
    """All texts by id, those of the interface first."""
    return {text.id: text for texts in (_interface(web_dir), _service()) for text in texts}
