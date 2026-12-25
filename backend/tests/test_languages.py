# SPDX-License-Identifier: GPL-3.0-only
"""Uploaded languages (0.21.0): the file, its check, and how the service writes in one."""

import json
import re
from pathlib import Path
from string import Formatter
from typing import Any

import pytest

from reifeos.languages import catalog, file
from reifeos.languages.catalog import Text
from reifeos.languages.file import LanguageFileError
from reifeos.report.words import Words, printable
from reifeos.translate import (
    Uploaded,
    date_text,
    event_text,
    phrase_text,
    text_id,
    use_uploaded,
)
from reifeos.translate_en import EVENTS, PHRASES

INTERFACE = {
    "interface.login.title#00000001": ["Anmelden", "Log in"],
    "interface.days#00000002": ["{n} Tag | {n} Tage", "{n} day | {n} days"],
}


@pytest.fixture
def texts(tmp_path: Path) -> dict[str, Text]:
    (tmp_path / catalog.INTERFACE).write_text(json.dumps(INTERFACE), encoding="utf-8")
    return catalog.load(tmp_path)


# --- the texts there are --------------------------------------------------------------------


def test_the_catalog_has_every_text_of_the_service(texts: dict[str, Text]) -> None:
    assert list(texts)[:2] == list(INTERFACE)
    germans = {text.german for text in texts.values()}
    assert "Abtauen bis {until} °C" in germans  # without the kind of the value
    assert {"Phasen", "Mo.", "Umluft", "1.234,5", "Klimasensor"} <= germans
    assert "{reason}" not in germans  # nothing to translate
    assert len(texts) > 780
    for text in texts.values():
        assert file.problem(text, text.english) is None or text.id == "format.date", text


def test_no_two_texts_share_an_id() -> None:
    groups = [("event", {g for kind in EVENTS.values() for g in kind}), ("service", set(PHRASES))]
    for context, germans in groups:
        assert len({text_id(context, german) for german in germans}) == len(germans)


def test_without_an_interface_there_are_no_files(tmp_path: Path) -> None:
    with pytest.raises(catalog.NoInterfaceError):
        catalog.load(tmp_path)


# --- the file -------------------------------------------------------------------------------


def packed(entries: Any, **changes: Any) -> bytes:
    content = {
        "format": file.FORMAT,
        "version": 1,
        "language": "fr",
        "name": "Français",
        "texts": entries,
    }
    return json.dumps(content | changes).encode()


def test_the_file_comes_back_as_it_was_written(texts: dict[str, Text]) -> None:
    translations = {"interface.login.title#00000001": "Se connecter"}
    data = file.write("fr", "Français", "0.21.0", texts.values(), translations)
    assert "Français" in data.decode()  # readable, no \u00e7
    content = json.loads(data)
    assert content["texts"][0] == {
        "id": "interface.login.title#00000001",
        "de": "Anmelden",
        "en": "Log in",
        "translation": "Se connecter",
    }
    again = file.read(b"\xef\xbb\xbf" + data, texts)  # Windows puts a mark in front
    assert (again.code, again.name, again.texts) == ("fr", "Français", translations)
    assert len(again.empty) == len(texts) - 1
    assert (again.broken, again.unknown) == ([], 0)


LIMIT = text_id("event", "Abtauen bis {until} °C")


@pytest.mark.parametrize(
    ("key", "translation", "reason"),
    [
        (LIMIT, "Dégivrage", "Der Platzhalter „until“ fehlt."),
        (LIMIT, "Dégivrage {until} {x}", "Den Platzhalter „x“ gibt es in diesem Text nicht."),
        (LIMIT, "{until} {until.__class__}", "Geschweifte Klammern stehen nur um Platzhalter."),
        (LIMIT, "{until} {until:>9999}", "Geschweifte Klammern stehen nur um Platzhalter."),
        (LIMIT, "{until} }", "Geschweifte Klammern stehen nur um Platzhalter."),
        (LIMIT, 5, "Die Übersetzung ist kein Text."),
        ("interface.days#00000002", "{n} jours", "Hier stehen 2 Formen, getrennt durch „ | “."),
        ("format.number", "1234.5.6", "Hier steht die Zahl 1.234,5"),
        ("format.date", "31 déc. 2026", "Hier steht das Datum 31.12.2026"),
        ("format.date", "31/12/2026 {x}", "Hier steht das Datum 31.12.2026"),
    ],
)
def test_a_translation_that_would_not_work_is_left_out(
    texts: dict[str, Text], key: str, translation: Any, reason: str
) -> None:
    good = {"id": "interface.login.title#00000001", "translation": "Se connecter"}
    found = file.read(packed([{"id": key, "translation": translation}, good]), texts)
    assert found.texts == {good["id"]: "Se connecter"}
    (broken,) = found.broken
    assert broken.text.id == key
    assert broken.reason.startswith(reason)
    assert phrase_text(broken.reason) != broken.reason  # has English


def test_blanks_around_a_text_are_kept(texts: dict[str, Text]) -> None:
    page = text_id("report", "Seite {page} von ")
    loss = text_id("report", "Verlust\n")
    entries = [
        {"id": page, "translation": "Page {page} sur"},
        {"id": loss, "translation": " Perte "},
        {"id": "gone#12345678", "translation": "?"},
        "what is this",
    ]
    found = file.read(packed(entries), texts)
    assert found.texts == {page: "Page {page} sur ", loss: "Perte\n"}
    assert found.unknown == 2


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        (b"\xff\xfe{", "Die Datei ist kein Text in UTF-8."),
        (b'{"format": 1,\n  oops}', "Die Datei ist kein gültiges JSON, Zeile 2, Spalte 3: "),
        (b"[]", "Das ist keine Sprachdatei von ReifeOS."),
        (b"[" * 200_000, "Das ist keine Sprachdatei von ReifeOS."),
        (packed([], format="reifeos-reifeprogramm"), "Das ist keine Sprachdatei von ReifeOS."),
        (packed([], version=2), "Die Sprachdatei ist für eine neuere Version von ReifeOS."),
        (packed([], language="French"), "Das Kürzel der Sprache („language“) fehlt"),
        (packed([], language="../x"), "Das Kürzel der Sprache („language“) fehlt"),
        (packed([], language="en"), "Deutsch und Englisch sind eingebaut"),
        (packed([], name=" "), "Der Name der Sprache („name“) fehlt"),
        (packed([], name="x" * 41), "Der Name der Sprache („name“) fehlt"),
        (packed({}), "In der Sprachdatei fehlt die Liste „texts“."),
    ],
)
def test_a_file_that_is_no_language_file(texts: dict[str, Text], data: bytes, problem: str) -> None:
    with pytest.raises(LanguageFileError) as failed:
        file.read(data, texts)
    assert str(failed.value).startswith(problem)
    assert phrase_text(str(failed.value)) != str(failed.value)


# --- how the service writes -----------------------------------------------------------------


def french(**formats: str) -> None:
    """Some texts are translated, the others are not."""
    use_uploaded(
        {
            "fr": Uploaded(
                {
                    text_id("event", "{what} gescheitert: {reason}"): "Échec : {what}, {reason}",
                    text_id("event", "Abtauen beendet bei {temperature} °C"): (
                        "Dégivrage terminé à {temperature} °C"
                    ),
                    text_id("event", "Am Display geändert"): "",
                    text_id("service", "Automatisches Backup"): "Sauvegarde automatique",
                    text_id("service", "Klimasensor"): "capteur climatique",
                    text_id("service", "Temperatur zu hoch"): "Température trop élevée",
                    text_id("value", "Kühlen"): "Refroidir",
                    text_id("report", "Phasen"): "Étapes",
                    text_id("report", "Di."): "mar.",
                    "format.number": "1\u202f234,5",
                    "format.date": "31/12/2026",
                }
                | formats
            )
        }
    )


def test_events_in_an_uploaded_language() -> None:
    french()
    assert event_text("defrost_stopped", "Abtauen beendet bei 8,5 °C", "fr") == (
        "Dégivrage terminé à 8,5 °C"
    )
    # a part without a translation is in English, never in German
    german = "Automatisches Backup gescheitert: Das NAS antwortet nicht."
    assert event_text("backup_failed", german, "fr") == (
        "Échec : Sauvegarde automatique, The NAS does not answer."
    )
    # a text without one is English as a whole, its number too
    assert event_text("defrost_started", "Abtauen bis 8,5 °C", "fr") == "Defrosting up to 8.5 °C"
    # what is only a value takes the translation of the value
    assert event_text("sensor_failed", "Klimasensor", "fr") == "capteur climatique"
    assert event_text("defrost_started", "Abtauen bis 8,5 °C", "de") == "Abtauen bis 8,5 °C"
    assert event_text("defrost_started", "Abtauen bis 8,5 °C", "nl") == "Defrosting up to 8.5 °C"


@pytest.mark.parametrize(
    ("sample", "date", "day", "month"),
    [
        ("31/12/2026", "05/01/2027", "05/01", "01/2027"),
        ("2026-12-31", "2027-01-05", "01-05", "2027-01"),
        ("31. 12. 2026", "05. 01. 2027", "05. 01.", "01. 2027"),
        ("2026. 12. 31.", "2027. 01. 05.", "01. 05.", "2027. 01."),
        ("", "Jan 5, 2027", "Jan 5", "Jan 2027"),
    ],
)
def test_dates_look_like_the_sample(sample: str, date: str, day: str, month: str) -> None:
    french(**{"format.date": sample})
    assert date_text("05.01.2027", "fr") == date
    between = " " if sample else ", "
    assert date_text("05.01.2027 09:30", "fr") == f"{date}{between}09:30"
    words = Words("fr")
    ts = 1_799_150_400  # Jan 5, 2027, 12:00 UTC
    assert (words.date(ts), words.day_month(ts), words.month_year(ts)) == (date, day, month)
    assert words.day(ts) == f"mar.{between}{date}"


@pytest.mark.parametrize(
    ("sample", "number"),
    [
        ("1\u202f234,5", "12\u202f345,6"),
        ("1'234.5", "12'345.6"),
        ("1234,5", "12345,6"),
        ("", "12,345.6"),
    ],
)
def test_numbers_look_like_the_sample(sample: str, number: str) -> None:
    french(**{"format.number": sample})
    assert Words("fr").number(12345.6) == number


def test_the_report_in_an_uploaded_language() -> None:
    french()
    words = Words("fr")
    assert words("Phasen") == "Étapes"
    assert words("Seite {page} von ", page=2) == "Page 2 of "
    assert words.values("Kühlen, 12,5 °C") == "Refroidir, 12,5 °C"


def test_a_report_needs_letters_the_pdf_has() -> None:
    """Archivo has no Greek: better English than question marks."""
    assert printable("de")
    assert printable("en")
    # Turkish for "phases, weight": only the accents get lost
    turkish = {text_id("report", "Phasen"): "A\u015famalar, a\u011f\u0131rl\u0131k"}
    greek = {
        text_id("report", german): "Πρόγραμμα ωρίμανσης" for german in ("Phasen", "Dauer", "Ende")
    }
    use_uploaded({"tr": Uploaded(turkish), "el": Uploaded(greek)})
    assert printable("tr")
    assert not printable("el")


def test_every_text_can_be_translated(texts: dict[str, Text]) -> None:
    """With each text in capitals no English is left in what the service writes."""
    loud = {
        key: "".join(
            literal.upper() + (f"{{{name}}}" if name is not None else "")
            for literal, name, _, _ in Formatter().parse(text.english)
        )
        for key, text in texts.items()
        if key.startswith(("event#", "service#", "value#", "report#"))
    }
    for key, translation in loud.items():
        assert file.problem(texts[key], translation) is None, key
    use_uploaded({"xx": Uploaded(loud | {"format.date": "31.12.2026"})})
    for kind, templates in EVENTS.items():
        for german in templates:
            sample = re.sub(r"\{\w+(?::(\w))?\}", lambda m: _sample(m[1]), german)
            written = event_text(kind, sample, "xx")
            assert written == written.upper(), (sample, written)
    title = phrase_text("Temperatur zu hoch", language="xx")
    assert title == "TEMPERATURE TOO HIGH"


def _sample(kind: str | None) -> str:
    return {"n": "1,5", "d": "24.12.2026 10:00", "t": "Klimasensor", "c": "Kühlen"}.get(
        kind or "", "1"
    )
