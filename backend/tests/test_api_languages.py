# SPDX-License-Identifier: GPL-3.0-only
"""Uploaded languages over the API (0.21.0): the file there and back, and what uses them."""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

import pdfreader
from apitest import CabinetApi, open_api
from reifeos.api import languages as api_languages
from reifeos.api.live import item_message
from reifeos.api.page_language import COOKIE
from reifeos.control.settings import CLIMATE_KEY
from reifeos.core.feed import LiveEvent
from reifeos.db import Database, history, programs, settings
from reifeos.db import languages as languages_db
from reifeos.languages.catalog import INTERFACE
from reifeos.languages.service import Languages
from reifeos.logsetup import language as log_language
from reifeos.translate import event_text, text_id
from reportstory import Story

TITLE = "interface.login.title#00000001"
DAYS = "interface.days#00000002"
DEFROST = text_id("event", "Abtauen bis {until} °C")


@pytest.fixture
def web_dir(tmp_path: Path) -> Path:
    texts = {TITLE: ["Anmelden", "Log in"], DAYS: ["{n} Tag | {n} Tage", "{n} day | {n} days"]}
    (tmp_path / INTERFACE).write_text(json.dumps(texts), encoding="utf-8")
    return tmp_path


@pytest.fixture
async def api(db: Database, web_dir: Path) -> AsyncIterator[CabinetApi]:
    async with open_api(db, web_dir=web_dir) as api:
        yield api


def packed(translations: dict[str, str], code: str = "fr", name: str = "Français") -> bytes:
    texts = [{"id": key, "translation": text} for key, text in translations.items()]
    head = {"format": "reifeos-sprache", "version": 1, "language": code, "name": name}
    return json.dumps(head | {"texts": texts}).encode()


async def upload(api: CabinetApi, translations: dict[str, str], **about: str) -> dict[str, Any]:
    response = await api.client.put("/api/languages", content=packed(translations, **about))
    assert response.status_code == 200, response.text
    answer: dict[str, Any] = response.json()
    return answer


def public(api: CabinetApi, **cookies: str) -> httpx.AsyncClient:
    """A browser in which nobody is logged in."""
    transport = httpx.ASGITransport(app=api.app)
    return httpx.AsyncClient(transport=transport, base_url="http://reifeos.test", cookies=cookies)


async def test_from_the_template_to_the_language(api: CabinetApi) -> None:
    path = "/api/languages/fr/file"
    response = await api.client.get(path, params={"name": "Français"})
    assert response.headers["content-disposition"] == 'attachment; filename="reifeos-fr.json"'
    content = response.json()
    assert (content["language"], content["name"], content["reifeos"]) == ("fr", "Français", "1.2.3")
    total = len(content["texts"])
    assert {text["translation"] for text in content["texts"]} == {""}
    assert (await api.client.get("/api/languages")).json() == []

    content["texts"][0]["translation"] = "Se connecter"
    done = await api.client.put("/api/languages", json=content)
    assert done.status_code == 200, done.text
    assert done.json()["language"] | {"changed_at": 0} == {
        "code": "fr",
        "name": "Français",
        "translated": 1,
        "total": total,
        "changed_at": 0,
    }
    (event,) = await api.events("language_changed")
    assert event.message == (
        f"Sprache „Français“ hochgeladen (im Browser): 1 von {total} Texten übersetzt."
    )
    async with public(api) as browser:  # the login page is in the language too
        (language,) = (await browser.get("/api/languages")).json()
        assert language == done.json()["language"]
        texts = (await browser.get("/api/languages/fr/interface")).json()
        assert texts == {"login.title": "Se connecter"}
        assert (await browser.get(path)).status_code == 401

    rest = await api.client.get(path, params={"missing": True})
    assert rest.headers["content-disposition"] == 'attachment; filename="reifeos-fr-rest.json"'
    assert len(rest.json()["texts"]) == total - 1
    assert rest.json()["name"] == "Français"


async def test_a_file_may_be_a_part(api: CabinetApi) -> None:
    await upload(api, {TITLE: "Se connecter"})
    answer = await upload(api, {DAYS: "{n} jour | {n} jours"})
    assert (answer["added"], answer["changed"], answer["removed"]) == (1, 0, 0)
    answer = await upload(api, {TITLE: "Connexion", DAYS: "", "gone#1": "?"})
    assert (answer["added"], answer["changed"], answer["removed"]) == (0, 1, 1)
    assert answer["unknown"] == 1
    texts = (await api.client.get("/api/languages/fr/interface")).json()
    assert texts == {"login.title": "Connexion"}


async def test_what_does_not_work_is_named_and_what_was_there_stays(api: CabinetApi) -> None:
    await upload(api, {DEFROST: "Dégivrage jusqu'à {until} °C"})
    answer = await upload(api, {DEFROST: "Dégivrage", TITLE: "Se connecter"})
    assert (answer["added"], answer["changed"], answer["broken"]) == (1, 0, 1)
    assert answer["broken_texts"] == [
        {
            "id": DEFROST,
            "german": "Abtauen bis {until} °C",
            "english": "Defrosting up to {until} °C",
            "translation": "Dégivrage",
            "reason": "Der Platzhalter „until“ fehlt.",
            "reason_en": "The placeholder “until” is missing.",
        }
    ]
    german = "Abtauen bis 8,0 °C"
    assert event_text("defrost_started", german, "fr") == "Dégivrage jusqu'à 8.0 °C"


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"{", "Die Datei ist kein gültiges JSON, Zeile 1, Spalte 2"),
        (packed({}), "In der Datei ist kein brauchbarer Text übersetzt."),
        (packed({TITLE: "x"}, code="de"), "Deutsch und Englisch sind eingebaut"),
    ],
)
async def test_a_file_of_no_use_changes_nothing(
    api: CabinetApi, content: bytes, problem: str
) -> None:
    response = await api.client.put("/api/languages", content=content)
    assert response.status_code == 422
    assert response.json()["detail"].startswith(problem)
    assert (await api.client.get("/api/languages")).json() == []
    assert await api.events("language_changed") == []


async def test_a_file_that_is_too_large(api: CabinetApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_languages, "MAX_BYTES", 1024 * 1024)
    response = await api.client.put("/api/languages", content=b" " * (1024 * 1024 + 1))
    assert response.status_code == 413
    assert response.json()["detail_en"] == "The file is larger than 1 MB."


async def test_the_fields_with_en_are_in_the_language_of_the_page(api: CabinetApi) -> None:
    """The page names an uploaded language in a cookie; the others get English."""
    found = await api.client.get("/api/programs/99")
    german, english = found.json()["detail"], found.json()["detail_en"]
    template = german.replace("99", "{number}")
    assert german != english
    await upload(
        api,
        {
            text_id("service", template): "Pas de programme {number}.",
            DEFROST: "Dégivrage jusqu'à {until} °C",
            "format.number": "1 234,5",
        },
    )
    await api.context.events.emit("defrost_started", "info", "Abtauen bis 8,5 °C")
    for code, error, event in (
        ("fr", "Pas de programme 99.", "Dégivrage jusqu'à 8,5 °C"),
        ("de", english, "Defrosting up to 8.5 °C"),
        ("nl", english, "Defrosting up to 8.5 °C"),
    ):
        api.client.cookies.set(COOKIE, code)
        answer = (await api.client.get("/api/programs/99")).json()
        assert answer == {"detail": german, "detail_en": error}
        (newest, *_) = (await api.client.get("/api/events")).json()
        assert (newest["message"], newest["message_en"]) == ("Abtauen bis 8,5 °C", event)


async def test_a_text_made_while_the_database_is_read(api: CabinetApi) -> None:
    german = (
        "Es gibt noch keine Regelungseinstellungen. Pi-Ager-Datenbank importieren (reifeos "
        "import-piager) oder über die API einstellen (PATCH /api/settings)."
    )
    await upload(api, {text_id("service", german): "Il n'y a pas encore de réglages."})
    await api.db.write(lambda c: settings.delete(c, CLIMATE_KEY))
    api.client.cookies.set(COOKIE, "fr")
    answer = (await api.client.get("/api/settings")).json()
    assert answer["problems"] == [german]
    assert answer["problems_en"] == ["Il n'y a pas encore de réglages."]


async def test_a_live_event_in_english_without_a_page() -> None:
    event = LiveEvent(1, 0, "defrost_started", "info", "Abtauen bis 8,5 °C", {})
    assert json.loads(item_message(event))["data"]["message_en"] == "Defrosting up to 8.5 °C"


async def test_files_in_an_uploaded_language(api: CabinetApi) -> None:
    await upload(
        api,
        {
            text_id("report", "Reifeprotokoll"): "Protocole d'affinage",
            text_id("report", "Meldung"): "Message (fr)",
            DEFROST: "Dégivrage jusqu'à {until} °C",
        },
    )
    phases = [programs.Phase(duration_hours=2, mode=1, temperature=12, humidity=80)]
    run_id = await api.db.write(Story(phases, hours=2).tell)
    response = await api.client.get(f"/api/program-runs/{run_id}/report", params={"lang": "fr"})
    assert response.status_code == 200, response.text
    assert "Protocole%20d%27affinage%20Salami" in response.headers["content-disposition"]
    text = pdfreader.read(response.content).text()
    assert "Protocole d'affinage" in text
    assert "Finished, the program ran through to the end." in text  # not translated

    await api.db.write(
        lambda c: history.add_event(c, "defrost_started", "info", "Abtauen bis 8 °C")
    )
    events = await api.client.get("/api/events/export", params={"lang": "fr"})
    assert "Message (fr)" in events.text
    assert "Dégivrage jusqu'à 8 °C" in events.text


async def test_the_system_language(api: CabinetApi) -> None:
    await upload(api, {TITLE: "Se connecter"})
    body = {"system": {"language": "fr"}}
    response = await api.client.patch("/api/settings", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["values"]["system"] == {"language": "fr"}
    assert log_language() == "en"  # the log has no texts in uploaded languages

    refused = await api.client.delete("/api/languages/fr")
    assert refused.status_code == 409
    assert refused.json()["detail_en"] == (
        "“Français” is the system language. Please choose another one there first."
    )
    await api.client.patch("/api/settings", json={"system": {"language": "de"}})
    assert (await api.client.delete("/api/languages/fr")).status_code == 204
    assert (await api.client.get("/api/languages")).json() == []
    assert (await api.client.get("/api/languages/fr/interface")).status_code == 404
    assert (await api.client.delete("/api/languages/fr")).status_code == 404
    assert (await api.client.patch("/api/settings", json=body)).status_code == 422
    assert (await api.events("language_changed"))[-1].message == (
        "Sprache „Français“ gelöscht (im Browser)."
    )


async def test_the_languages_are_there_after_a_restart(api: CabinetApi, web_dir: Path) -> None:
    await upload(api, {TITLE: "Se connecter", DEFROST: "Dégivrage jusqu'à {until} °C"})
    # an update changed a text: its translation does not count any more
    (web_dir / INTERFACE).write_text(json.dumps({"interface.login.title#0002": ["Los", "Go"]}))
    fresh = Languages(api.db, web_dir, "1.2.4")
    await fresh.load()
    (language,) = fresh.uploaded
    assert (language.name, language.translated) == ("Français", 1)
    assert await fresh.interface("fr") == {}
    assert event_text("defrost_started", "Abtauen bis 8 °C", "fr") == "Dégivrage jusqu'à 8 °C"


async def test_a_broken_language_does_not_stop_the_service(
    db: Database, web_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    await db.write(lambda c: languages_db.save(c, "fr", "Français", {TITLE: "Se connecter"}))
    (web_dir / INTERFACE).write_text("{")
    await Languages(db, web_dir, "1.2.3").load()
    assert "Could not load the uploaded languages" in caplog.text
    await Languages(db, web_dir / "gone", "1.2.3").load()
    assert "Uploaded languages not loaded" in caplog.text


async def test_not_more_languages_than_fit(
    api: CabinetApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("reifeos.languages.service.MAX_LANGUAGES", 1)
    await upload(api, {TITLE: "Se connecter"})
    content = packed({TITLE: "Inloggen"}, code="nl", name="Nederlands")
    response = await api.client.put("/api/languages", content=content)
    assert response.json()["detail"] == "Mehr als 1 Sprachen gehen nicht."
    await upload(api, {TITLE: "Connexion"})  # the one that is there can still change
