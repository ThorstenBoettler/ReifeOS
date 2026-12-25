# SPDX-License-Identifier: GPL-3.0-only
"""The texts of the service in other languages: events, messages and what went wrong.

The service writes every text in German, and stores events that way. As with gettext the
German text is the key: :mod:`reifeos.translate_en` has the English for every one, with
placeholders where a value stands. So events from before an update read in English too, and
nothing but the German text goes into the database. The API sends both (``message`` and
``message_en``); messages and the log are in the system language
(:class:`~reifeos.control.monitoring_settings.SystemSettings`).

An admin can upload more languages (:mod:`reifeos.languages`, since 0.21.0). They say the
same templates in their words; a text they lack is in English.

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
import hashlib
import re
from collections.abc import Iterable, Mapping
from string import Formatter
from typing import Final, override

Templates = Mapping[str, str]
"""German text to English text."""
type Language = str
"""``de``, ``en`` or the code of an uploaded language, such as ``fr`` or ``pt-BR``."""
CODE_PATTERN: Final = r"^[a-z]{2,3}(-[A-Z][a-z]{3})?(-[A-Z]{2})?$"
"""How the code of a language looks: as browsers name it (BCP 47)."""
BUILT_IN: Final = ("de", "en")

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
CHANGES: Final = {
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
_CHANGE_WORDS: Final = re.compile(rf"(?<![\w.])(?:{'|'.join(CHANGES)})(?![\w.])|(?<=\d),(?=\d)")


def shown(german: str) -> str:
    """A German template as people read it: without what kind of value stands there."""
    return re.sub(r"\{(\w+):\w\}", r"{\1}", german)


def text_id(context: str, german: str) -> str:
    """The name of a text in a language file: it changes with the German text."""
    digest = hashlib.sha1(shown(german).encode(), usedforsecurity=False).hexdigest()
    return f"{context}#{digest[:8]}"


def has_words(german: str) -> bool:
    """There is something to translate beside the placeholders."""
    return re.search(r"[^\W\d_]", re.sub(r"\{[^}]*\}", "", german)) is not None


class _Template:
    """One German text with placeholders and its English."""

    def __init__(self, context: str, german: str, english: str) -> None:
        self.context = context
        self.german = german
        self.english = english
        parts = list(Formatter().parse(german))
        self._literal = max((literal for literal, *_ in parts), key=len)
        self.kinds = {name: spec or "" for _, name, spec, _ in parts if name is not None}

    @functools.cached_property
    def id(self) -> str:
        return text_id(self.context, self.german)

    @functools.cached_property
    def has_words(self) -> bool:
        return has_words(self.german)

    @functools.cached_property
    def _pattern(self) -> re.Pattern[str]:
        pattern = ""
        for literal, name, spec, _ in Formatter().parse(self.german):
            pattern += re.escape(literal)
            if name is not None:
                pattern += f"(?P<{name}>{_PATTERNS[spec or '']})"
        return re.compile(pattern, re.DOTALL)

    def match(self, text: str) -> dict[str, str] | None:
        """The values in ``text`` if it is this one, else ``None``."""
        if self._literal not in text:  # saves compiling patterns that are never needed
            return None
        match = self._pattern.fullmatch(text)
        return None if match is None else match.groupdict()


_SEVERAL: Final = re.compile(r"; (?=„|[a-z0-9_.]+: )")
"""Between the reasons of several devices, or of several fields that are not valid."""


# --- the languages --------------------------------------------------------------------------


class Wording:
    """How the service writes in one language: this one is English, the others below."""

    decimal = "."
    thousands = ","
    between = ", "
    """Between a weekday, a date and a time."""

    def own(self, context: str, german: str) -> str | None:
        """What the language itself has for a text that is looked up as a whole."""
        return None

    def number(self, text: str) -> str:
        return text.replace(",", self.decimal)

    def day_month(self, day: int, month: int) -> str:
        return f"{_MONTHS[(month - 1) % 12]} {day}"

    def month_year(self, month: int, year: int) -> str:
        return f"{_MONTHS[(month - 1) % 12]} {year}"

    def full_date(self, day: int, month: int, year: int) -> str:
        return f"{self.day_month(day, month)}, {year}"

    def date(self, text: str) -> str:
        """``24.12.2026 10:00`` in this language."""
        day, month, rest = text.split(".")
        year, _, time = rest.partition(" ")
        date = self.full_date(int(day), int(month), int(year))
        return f"{date}{self.between}{time}" if time else date

    def _change(self, german: str) -> str:
        return CHANGES[german]

    def values(self, text: str) -> str:
        """Changed values, or the mode and the fans of a phase."""
        return _CHANGE_WORDS.sub(
            lambda match: self.decimal if match[0] == "," else self._change(match[0]), text
        )

    def _template(self, template: _Template) -> str | None:
        return template.english

    def _filled(self, template: _Template, found: Mapping[str, str]) -> str:
        text = self._template(template)
        if text is None:
            return ENGLISH._filled(template, found)
        return text.format(
            **{name: self._value(template.kinds[name], value) for name, value in found.items()}
        )

    def _value(self, kind: str, value: str) -> str:
        match kind:
            case "n":
                return self.number(value)
            case "d":
                return self.date(value)
            case "c":
                return self.values(value)
            case "t":
                return self.inner(value)
        return value

    def _find(self, templates: Iterable[_Template], text: str) -> str | None:
        for template in templates:
            if (found := template.match(text)) is not None:
                return self._filled(template, found)
        return None

    def event(self, kind: str, message: str) -> str | None:
        """The text of an event, ``None`` if there is no template for it."""
        return self._find(_event(kind), message)

    def phrase(self, text: str) -> str | None:
        """Any other text of the service, ``None`` if there is no template for it."""
        return self._find(_phrases(), text)

    def inner(self, text: str) -> str:
        """A text inside another one, e.g. the reason of a failure."""
        parts = _SEVERAL.split(text)
        if len(parts) > 1:
            return "; ".join(map(self.inner, parts))
        return self.phrase(text) or text


ENGLISH: Final = Wording()


class _German(Wording):
    """What the service writes stays as it is."""

    decimal = ","
    thousands = "."
    between = " "

    @override
    def own(self, context: str, german: str) -> str:
        return german

    @override
    def number(self, text: str) -> str:
        return text

    @override
    def day_month(self, day: int, month: int) -> str:
        return f"{day:02}.{month:02}."

    @override
    def month_year(self, month: int, year: int) -> str:
        return f"{month:02}.{year}"

    @override
    def full_date(self, day: int, month: int, year: int) -> str:
        return f"{day:02}.{month:02}.{year}"

    @override
    def values(self, text: str) -> str:
        return text

    @override
    def event(self, kind: str, message: str) -> str:
        return message

    @override
    def phrase(self, text: str) -> str:
        return text


GERMAN: Final = _German()

NUMBER: Final = "1.234,5"
"""How a number and a date look says a language with these two samples."""
DATE: Final = "31.12.2026"
NUMBER_ID: Final = "format.number"
DATE_ID: Final = "format.date"
_NUMBER: Final = re.compile(r"1([^\w{}]?)234([^\w{}])5")
_DATE: Final = re.compile(r"[^\w{}]*(?:(?:31|12|2026)[^\w{}]*){3}")


def is_number_sample(text: str) -> bool:
    return _NUMBER.fullmatch(text) is not None


def is_date_sample(text: str) -> bool:
    return _DATE.fullmatch(text) is not None and all(p in text for p in ("31", "12", "2026"))


class Uploaded(Wording):
    """A language from a file: ``texts`` by :func:`text_id`; English for what is not there."""

    def __init__(self, texts: Mapping[str, str]) -> None:
        self._texts = texts
        if number := _NUMBER.fullmatch(texts.get(NUMBER_ID, "")):
            self.thousands, self.decimal = number.groups()
        self._date = texts.get(DATE_ID, "")
        if self._date:
            self.between = " "

    @override
    def own(self, context: str, german: str) -> str | None:
        return self._texts.get(text_id(context, german))

    @override
    def _template(self, template: _Template) -> str | None:
        return self._texts.get(template.id) if template.has_words else template.english

    @override
    def _change(self, german: str) -> str:
        return self.own("value", german) or CHANGES[german]

    def _like_sample(self, sample: str, day: int, month: int, year: int) -> str:
        values = {"31": f"{day:02}", "12": f"{month:02}", "2026": f"{year}"}
        return re.sub("2026|31|12", lambda match: values[match[0]], sample)

    @override
    def full_date(self, day: int, month: int, year: int) -> str:
        if not self._date:
            return super().full_date(day, month, year)
        return self._like_sample(self._date, day, month, year)

    @override
    def day_month(self, day: int, month: int) -> str:
        if not self._date:
            return super().day_month(day, month)
        sample = re.sub(r"^2026\W*|2026", "", self._date).strip(" /-")
        return self._like_sample(sample, day, month, 0)

    @override
    def month_year(self, month: int, year: int) -> str:
        if not self._date:
            return super().month_year(month, year)
        sample = re.sub(r"31\W*", "", self._date).strip(" /-")
        return self._like_sample(sample, 0, month, year)


_uploaded: dict[Language, Uploaded] = {}


def use_uploaded(languages: Mapping[Language, Uploaded]) -> None:
    """These languages exist beside German and English from now on."""
    global _uploaded
    _uploaded = dict(languages)


def exists(language: Language) -> bool:
    return language in BUILT_IN or language in _uploaded


def wording(language: Language) -> Wording:
    """How the service writes in ``language``; English if it was deleted meanwhile."""
    return GERMAN if language == "de" else _uploaded.get(language, ENGLISH)


# --- the templates ---------------------------------------------------------------------------

# loaded with the first text that needs it: a Pi that nobody watches does without them


@functools.cache
def _phrases() -> tuple[_Template, ...]:
    from reifeos.translate_en import PHRASES

    return tuple(_Template("service", german, english) for german, english in PHRASES.items())


@functools.cache
def _event(kind: str) -> tuple[_Template, ...]:
    from reifeos.translate_en import EVENTS

    templates = EVENTS.get(kind, {})
    return tuple(_Template("event", german, english) for german, english in templates.items())


# --- what the service asks for ---------------------------------------------------------------


def event_text(kind: str, message: str, language: Language = "en") -> str:
    """The text of an event in ``language``; the German one if there is no template for it."""
    return wording(language).event(kind, message) or message


def phrase_text(text: str, *kinds: str, language: Language = "en") -> str:
    """Any other text of the service in ``language``, e.g. why something did not work; the
    German one if there is no template for it. ``kinds``: events whose text it can be too."""
    words = wording(language)
    found = words.inner(text)
    if found == text:
        for kind in kinds:
            found = words.event(kind, text) or found
    return found


def date_text(text: str, language: Language = "en") -> str:
    """``24.12.2026 10:00`` as ``language`` writes it: ``Dec 24, 2026, 10:00``."""
    return wording(language).date(text)
