# SPDX-License-Identifier: GPL-3.0-only
"""The runs of aging programs and their reports through the API."""

import asyncio
from collections.abc import AsyncIterator

import pytest

import pdfreader
from apitest import CabinetApi, open_api
from reifeos.api import reports
from reifeos.api.reports import attachment, file_name
from reifeos.db import Database
from reifeos.db.programs import Phase
from reifeos.report import collect
from reportstory import DAY, HOUR, START, Story

pytestmark = pytest.mark.usefixtures("berlin")

PHASES = (Phase(24, temperature=15.0), Phase(24, temperature=12.0))


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


async def test_the_list_of_runs(api: CabinetApi) -> None:
    assert (await api.client.get("/api/program-runs")).json() == []
    first = await api.db.write(Story(PHASES, hours=48).tell)
    second = await api.db.write(
        Story(PHASES, hours=12, name="Coppa", start=START + 5 * DAY, end_reason=None).tell
    )
    response = await api.client.get("/api/program-runs")
    assert response.status_code == 200, response.text
    runs = response.json()
    assert [run["id"] for run in runs] == [second, first]
    assert runs[0] | {"program_id": 0} == {
        "id": second,
        "program_id": 0,
        "program_name": "Coppa",
        "started_at": START + 5 * DAY,
        "running": True,
        "ended_at": None,
        "end_reason": "",
        "phase": 1,
        "phases": 2,
    }
    assert (runs[1]["ended_at"], runs[1]["end_reason"]) == (START + 48 * HOUR, "finished")
    assert (runs[1]["phase"], runs[1]["phases"]) == (2, 2)


async def test_the_list_page_by_page(api: CabinetApi) -> None:
    ids = [
        await api.db.write(Story(PHASES, hours=1, name=f"Lauf {n}", start=START + n * DAY).tell)
        for n in range(5)
    ]
    first = (await api.client.get("/api/program-runs", params={"limit": 3})).json()
    assert [run["id"] for run in first] == ids[:1:-1]
    rest = await api.client.get("/api/program-runs", params={"limit": 3, "before": ids[2]})
    assert [run["id"] for run in rest.json()] == ids[1::-1]


async def test_the_report(api: CabinetApi) -> None:
    relays = [(HOUR, "cooling", True), (2 * HOUR, "cooling", False)]
    story = Story(PHASES, hours=48, name="Fenchel / Salami für Oma", relays=relays)
    run_id = await api.db.write(story.tell)
    response = await api.client.get(f"/api/program-runs/{run_id}/report")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"] == (
        'attachment; filename="Reifeprotokoll Fenchel Salami fuer Oma 2026-12-01.pdf"; '
        "filename*=UTF-8''Reifeprotokoll%20Fenchel%20Salami%20f%C3%BCr%20Oma%202026-12-01.pdf"
    )
    text = pdfreader.read(response.content).text()
    assert "Fenchel / Salami für Oma" in text
    assert "ReifeOS 1.2.3" in text
    assert "Alle Schaltungen" not in text

    response = await api.client.get(
        f"/api/program-runs/{run_id}/report", params={"switchings": True}
    )
    assert "Alle Schaltungen" in pdfreader.read(response.content).text()


async def test_the_report_in_english(api: CabinetApi) -> None:
    run_id = await api.db.write(Story(PHASES, hours=48, name="Salami für Oma").tell)
    path = f"/api/program-runs/{run_id}/report"
    response = await api.client.get(path, params={"lang": "en"})
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == (
        'attachment; filename="Curing report Salami fuer Oma 2026-12-01.pdf"; '
        "filename*=UTF-8''Curing%20report%20Salami%20f%C3%BCr%20Oma%202026-12-01.pdf"
    )
    text = pdfreader.read(response.content).text()
    assert "Finished, the program ran through to the end." in text
    assert "Salami für Oma" in text
    assert (await api.client.get(path, params={"lang": "French"})).status_code == 422


async def test_the_report_of_a_run_that_is_going(api: CabinetApi) -> None:
    api.wall.now = START + 30 * HOUR
    run_id = await api.db.write(Story(PHASES, hours=30, end_reason=None).tell)
    response = await api.client.get(f"/api/program-runs/{run_id}/report")
    text = pdfreader.read(response.content).text()
    assert "Zwischenstand vom 02.12.2026 16:00 Uhr." in text


async def test_one_report_at_a_time(api: CabinetApi, monkeypatch: pytest.MonkeyPatch) -> None:
    run_id = await api.db.write(Story(PHASES, hours=48).tell)
    active, most = 0, 0

    async def watched(*args: object, **options: object) -> object:
        nonlocal active, most
        active += 1
        most = max(most, active)
        try:
            return await collect(*args, **options)  # type: ignore[arg-type]
        finally:
            active -= 1

    monkeypatch.setattr(reports, "collect", watched)
    path = f"/api/program-runs/{run_id}/report"
    answers = await asyncio.gather(*(api.client.get(path) for _ in range(3)))
    assert [answer.status_code for answer in answers] == [200] * 3
    assert most == 1


async def test_no_such_run(api: CabinetApi) -> None:
    response = await api.client.get("/api/program-runs/7/report")
    assert response.status_code == 404
    assert response.json()["detail"] == "Einen Reifeprozess mit der Nummer 7 gibt es nicht."


async def test_only_after_the_login(api: CabinetApi) -> None:
    api.client.cookies.clear()
    for path in ("/api/program-runs", "/api/program-runs/1/report"):
        assert (await api.client.get(path)).status_code == 401


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Salami", "Reifeprotokoll Salami 2026-12-01.pdf"),
        ("../../etc\r\nX: y", "Reifeprotokoll etc X y 2026-12-01.pdf"),
        ('"/\\', "Reifeprotokoll 2026-12-01.pdf"),
        ("W" * 100, f"Reifeprotokoll {'W' * 60} 2026-12-01.pdf"),
    ],
)
def test_the_name_of_the_file(name: str, expected: str) -> None:
    assert file_name(name, START) == expected


def test_a_name_the_header_cannot_hold() -> None:
    header = attachment("Käse 🧀.pdf")
    assert (
        header
        == "attachment; filename=\"Kaese .pdf\"; filename*=UTF-8''K%C3%A4se%20%F0%9F%A7%80.pdf"
    )
    header.encode("ascii")
