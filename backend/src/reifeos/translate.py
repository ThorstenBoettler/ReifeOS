# SPDX-License-Identifier: GPL-3.0-only
"""The texts of the service in English: events, messages and what went wrong.

The service writes every text in German, and stores events that way. As with gettext the
German text is the key: :mod:`reifeos.translate_en` has the English for every one, with
placeholders where a value stands. So events from before an update read in English too, and
nothing but the German text goes into the database and the log. The API sends both
(``message`` and ``message_en``), a message goes out in the language of the settings
(:class:`~reifeos.control.monitoring_settings.NotificationSettings`).

Placeholders of a template:

- ``{name}``: any text, taken over as it is (names, versions, what the system says).
- ``{name:n}``: a number, maybe with a unit: ``1,5 MB`` becomes ``1.5 MB``.
- ``{name:d}``: a date, maybe with a time.
- ``{name:t}``: a text with a template of its own in ``PHRASES``; as it is without one.
- ``{name:f}``: the name of a field or setting (``climate.setpoint_humidity``).
- ``{name:c}``: changed values as :func:`reifeos.control.describe.changes_text` and
  :func:`reifeos.control.edit.changes_text` write them.

What has no template stays German. ``tests/test_translate.py`` finds every text in the code
that lacks one.
"""

import functools
import re
from collections.abc import Callable, Mapping
from string import Formatter
from typing import Final, Literal

Templates = Mapping[str, str]
"""German text to English text."""
type Language = Literal["de", "en"]

_MONTHS: Final = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
)  # fmt: skip
_PATTERNS: Final = {
    "": r".+?",
    "n": r"[+-]?\d+(?:,\d+)?(?: \w+)?",
    "d": r"\d\d\.\d\d\.\d{4}(?: \d\d:\d\d(?::\d\d)?)?",
    "f": r"[a-z0-9_.]+",
    "t": r".*?",
    "c": r".*?",
}
_CHANGES: Final = {
    "Automatik mit Be- und Entfeuchtung": "Automatic with humidifying and dehumidifying",
    "Automatik mit Befeuchtung": "Automatic with humidifying",
    "Heizen mit Befeuchtung": "Heating with humidifying",
    "Kühlen mit Befeuchtung": "Cooling with humidifying",
    "Kühlen": "Cooling",
    "Betriebsart": "Mode",
    "Umluft": "Circulation",
    "Abluft": "Exhaust",
    "Pause": "pause",
    "immer an": "always on",
    "an": "on",
    "aus": "off",
    "vorher ohne Timer": "was without timer",
    "vorher": "was",
    "Regelung eingerichtet mit": "Control set up with",
    "eingerichtet": "set up",
    "außerdem": "also",
    "und": "and",
    "weitere": "more",
}
"""The words in the description of changed values; the rest are numbers and settings paths."""
_CHANGE_WORDS: Final = re.compile(rf"(?<![\w.])(?:{'|'.join(_CHANGES)})(?![\w.])|(?<=\d),(?=\d)")


class _Template:
    """One German text with placeholders and its English."""

    def __init__(self, german: str, english: str) -> None:
        self.german = german
        self.english = english
        parts = list(Formatter().parse(german))
        self._literal = max((literal for literal, *_ in parts), key=len)
        self._kinds = {name: spec or "" for _, name, spec, _ in parts if name is not None}

    @functools.cached_property
    def _pattern(self) -> re.Pattern[str]:
        pattern = ""
        for literal, name, spec, _ in Formatter().parse(self.german):
            pattern += re.escape(literal)
            if name is not None:
                pattern += f"(?P<{name}>{_PATTERNS[spec or '']})"
        return re.compile(pattern, re.DOTALL)

    def translate(self, text: str) -> str | None:
        """The English if ``text`` is this one, else ``None``."""
        if self._literal not in text:  # saves compiling patterns that are never needed
            return None
        match = self._pattern.fullmatch(text)
        if match is None:
            return None
        values = {
            name: _CONVERT[self._kinds[name]](value) for name, value in match.groupdict().items()
        }
        return self.english.format(**values)


def _number(text: str) -> str:
    return text.replace(",", ".")


def date_text(text: str) -> str:
    """``24.12.2026 10:00`` as the English interface writes it: ``Dec 24, 2026, 10:00``."""
    day, month, rest = text.split(".")
    year, _, time = rest.partition(" ")
    date = f"{_MONTHS[(int(month) - 1) % 12]} {int(day)}, {year}"
    return f"{date}, {time}" if time else date


def values_text(text: str) -> str:
    """Changed values, or the mode and the fans of a phase, in English."""
    return _CHANGE_WORDS.sub(lambda match: _CHANGES.get(match[0], "."), text)


_SEVERAL: Final = re.compile(r"; (?=„|[a-z0-9_.]+: )")
"""Between the reasons of several devices, or of several fields that are not valid."""


def _phrase(text: str) -> str:
    """A text inside another one, e.g. the reason of a failure."""
    parts = _SEVERAL.split(text)
    if len(parts) > 1:
        return "; ".join(map(_phrase, parts))
    return _find(_phrases(), text) or text


_CONVERT: Final[dict[str, Callable[[str], str]]] = {
    "": str,
    "n": _number,
    "d": date_text,
    "f": str,
    "t": _phrase,
    "c": values_text,
}


def _find(templates: tuple[_Template, ...], text: str) -> str | None:
    return next((t for template in templates if (t := template.translate(text)) is not None), None)


# loaded with the first text that needs it: a Pi that nobody watches does without them


@functools.cache
def _phrases() -> tuple[_Template, ...]:
    from reifeos.translate_en import PHRASES

    return tuple(_Template(german, english) for german, english in PHRASES.items())


@functools.cache
def _event(kind: str) -> tuple[_Template, ...]:
    from reifeos.translate_en import EVENTS

    return tuple(_Template(german, english) for german, english in EVENTS.get(kind, {}).items())


def find_event_text(kind: str, message: str) -> str | None:
    """The English text of an event, ``None`` if there is no template for it."""
    return _find(_event(kind), message)


def event_text(kind: str, message: str) -> str:
    """The English text of an event; the German one if there is no template for it."""
    return find_event_text(kind, message) or message


def find_phrase(text: str) -> str | None:
    """The English of any other text of the service, ``None`` if there is no template."""
    return _find(_phrases(), text)


def phrase_text(text: str, *kinds: str) -> str:
    """The English of any other text of the service, e.g. why something did not work; the
    German one if there is no template for it. ``kinds``: events whose text it can be too."""
    english = _phrase(text)
    if english == text:
        for kind in kinds:
            english = find_event_text(kind, text) or english
    return english
