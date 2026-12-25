# SPDX-License-Identifier: GPL-3.0-only
"""Step 3.2: history for charts and the events through the API."""

import csv
import io
import sqlite3
from collections.abc import AsyncIterator
from datetime import datetime

import pytest

from apitest import START, CabinetApi, open_api
from reifeos.db import Database, history
from reifeos.db.history import Measurement, Severity
from reifeos.hardware import Relay

T0 = int(START) - 6000


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


async def add_measurements(api: CabinetApi, count: int = 100) -> None:
    def write(conn: sqlite3.Connection) -> None:
        for i in range(count):
            history.add_measurement(
                conn, Measurement(T0 + 60 * i, temperature=10 + i / 10, humidity=80.0)
            )

    await api.db.write(write)


async def test_measurements_thinned_out(api: CabinetApi) -> None:
    await add_measurements(api)
    response = await api.client.get(
        "/api/history/measurements", params={"start": T0, "end": T0 + 6000, "points": 10}
    )
    assert response.status_code == 200, response.text
    series = response.json()
    assert (series["start"], series["end"], series["bucket_s"]) == (T0, T0 + 6000, 600)
    assert len(series["ts"]) == 10
    assert series["ts"][0] == T0 + 270  # mean time of the first ten
    assert series["temperature"][0] == pytest.approx(10.45)
    assert series["humidity"] == [80.0] * 10
    assert series["meat_1"] == [None] * 10
    assert set(series) >= {"compressor_current", "weight_2", "temperature_ext"}


async def test_setpoints_and_defrosting_for_the_charts(api: CabinetApi) -> None:
    def write(conn: sqlite3.Connection) -> None:
        for i in range(10):
            values = {"setpoint_temperature": 14.0 if i < 5 else 15.0, "setpoint_humidity": 80.0}
            history.add_measurement(
                conn, Measurement(T0 + 60 * i, defrosting=float(i in (2, 3)), **values)
            )

    await api.db.write(write)
    series = (
        await api.client.get(
            "/api/history/measurements", params={"start": T0, "end": T0 + 600, "points": 10}
        )
    ).json()
    assert series["setpoint_temperature"][::5] == [14.0, 15.0]
    assert series["setpoint_humidity"] == [80.0] * 10
    assert series["defrosting"] == [0, 0, 1, 1, 0, 0, 0, 0, 0, 0]

    series = (
        await api.client.get(
            "/api/history/measurements", params={"start": T0, "end": T0 + 3000, "points": 10}
        )
    ).json()
    assert series["bucket_s"] == 300
    assert series["setpoint_temperature"] == [14.0, 15.0]
    assert series["defrosting"] == [0.4, 0.0]  # two of the first five minutes


async def test_measurements_of_the_last_day_by_default(api: CabinetApi) -> None:
    await add_measurements(api)
    series = (await api.client.get("/api/history/measurements")).json()
    assert (series["start"], series["end"]) == (START - 86400, START)
    assert series["bucket_s"] == 173  # 86,400 s in 500 values
    stretches = {(T0 + 60 * i - series["start"]) // 173 for i in range(100)}
    assert len(series["ts"]) == len(stretches) == 36  # 100 minutes in stretches of 173 s


@pytest.mark.parametrize(
    "params",
    [{"start": T0, "end": T0}, {"points": 5}, {"points": 2001}, {"start": -1}],
)
async def test_invalid_spans(api: CabinetApi, params: dict[str, int]) -> None:
    for path in ("/api/history/measurements", "/api/history/relays"):
        response = await api.client.get(path, params=params)
        assert response.status_code == 422, (path, params)


async def test_relays_as_share_switched_on(api: CabinetApi) -> None:
    def write(conn: sqlite3.Connection) -> None:
        history.add_relay_change(conn, "cooling", True, ts=T0 - 50)
        history.add_relay_change(conn, "cooling", False, ts=T0 + 150)
        history.add_relay_change(conn, "cooling", True, ts=T0 + 420)

    await api.db.write(write)
    api.wall.now = T0 + 1000
    response = await api.client.get(
        "/api/history/relays", params={"start": T0, "end": T0 + 5000, "points": 10}
    )
    assert response.status_code == 200, response.text
    series = response.json()
    assert series["end"] == T0 + 1000  # not into the future
    assert series["bucket_s"] == 100
    assert series["ts"] == [T0 + 100 * i for i in range(10)]
    assert set(series["relays"]) == {str(relay) for relay in Relay}
    assert series["relays"]["cooling"] == [1.0, 0.5, 0.0, 0.0, 0.8, 1.0, 1.0, 1.0, 1.0, 1.0]
    assert series["relays"]["heating"] == [0.0] * 10


async def test_events_newest_first_in_pages(api: CabinetApi) -> None:
    def write(conn: sqlite3.Connection) -> None:
        for i in range(5):
            severity: Severity = "alarm" if i == 2 else "info"
            history.add_event(conn, "test", severity, f"Nummer {i}", {"i": i}, ts=T0 + i)

    await api.db.write(write)
    first = (await api.client.get("/api/events", params={"limit": 2})).json()
    assert [e["message"] for e in first] == ["Nummer 4", "Nummer 3"]
    assert first[0] == {
        "id": first[0]["id"],
        "ts": T0 + 4,
        "kind": "test",
        "severity": "info",
        "message": "Nummer 4",
        "message_en": "Nummer 4",
        "data": {"i": 4},
        "acknowledged_at": None,
    }
    rest = await api.client.get("/api/events", params={"before": first[-1]["id"]})
    assert [e["message"] for e in rest.json()][:3] == ["Nummer 2", "Nummer 1", "Nummer 0"]
    assert (await api.client.get("/api/events", params={"limit": 0})).status_code == 422


async def test_events_in_english_too(api: CabinetApi) -> None:
    def write(conn: sqlite3.Connection) -> None:
        history.add_event(conn, "defrost_started", "info", "Abtauen bis 8,5 °C", ts=T0)

    await api.db.write(write)
    event = (await api.client.get("/api/events", params={"limit": 1})).json()[0]
    assert event["message"] == "Abtauen bis 8,5 °C"
    assert event["message_en"] == "Defrosting up to 8.5 °C"


async def test_acknowledge_events(api: CabinetApi) -> None:
    def write(conn: sqlite3.Connection) -> list[int]:
        return [history.add_event(conn, "test", "warning", str(i)) for i in range(3)]

    ids = await api.db.write(write)
    response = await api.client.post(f"/api/events/{ids[0]}/acknowledge")
    assert response.status_code == 204
    assert (await api.client.post(f"/api/events/{ids[0]}/acknowledge")).status_code == 204
    missing = await api.client.post("/api/events/999/acknowledge")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Ein Ereignis 999 gibt es nicht."
    unseen = (await api.client.get("/api/events", params={"open": True})).json()
    assert ids[0] not in [e["id"] for e in unseen]
    assert {ids[1], ids[2]} <= {e["id"] for e in unseen}

    count = len(unseen)
    assert (await api.client.post("/api/events/acknowledge")).json() == {"acknowledged": count}
    assert (await api.client.get("/api/events", params={"open": True})).json() == []


async def test_events_as_csv_file(api: CabinetApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("reifeos.api.history.EXPORT_PAGE", 2)  # three reads from the database

    def write(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM events")
        history.add_event(conn, "program_started", "info", "Programm „Salami“ gestartet", ts=T0)
        history.add_event(conn, "limit", "alarm", "Temperatur zu hoch, 30,0 °C", ts=T0 + 60)
        seen = history.add_event(conn, "test", "warning", "=HYPERLINK(1)", ts=T0 + 120)
        history.acknowledge_event(conn, seen, ts=T0 + 180)

    await api.db.write(write)
    response = await api.client.get("/api/events/export")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="reifeos-ereignisse-'
    )
    local = [
        datetime.fromtimestamp(T0 + s).strftime("%Y-%m-%d %H:%M:%S") for s in (0, 60, 120, 180)
    ]
    text = response.content.decode("utf-8-sig")  # with the byte order mark for spreadsheets
    assert response.content.startswith(b"\xef\xbb\xbf")
    assert list(csv.reader(io.StringIO(text))) == [
        ["Zeit", "Schwere", "Art", "Meldung", "Gesehen"],
        [local[2], "Warnung", "test", "'=HYPERLINK(1)", local[3]],
        [local[1], "Alarm", "limit", "Temperatur zu hoch, 30,0 °C", ""],
        [local[0], "Info", "program_started", "Programm „Salami“ gestartet", ""],
    ]


async def test_events_as_csv_file_in_english(api: CabinetApi) -> None:
    def write(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM events")
        history.add_event(conn, "defrost_started", "info", "Abtauen bis 8,5 °C", ts=T0)
        history.add_event(conn, "power_failed", "alarm", "Die Stromversorgung ist ausgefallen.")

    await api.db.write(write)
    response = await api.client.get("/api/events/export", params={"lang": "en"})
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="reifeos-events-'
    )
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0] == ["Time", "Severity", "Kind", "Message", "Seen"]
    assert [row[1:] for row in rows[1:]] == [
        ["Alarm", "power_failed", "The power supply has failed.", ""],
        ["Info", "defrost_started", "Defrosting up to 8.5 °C", ""],
    ]
    # a page in a language that was deleted meanwhile
    gone = await api.client.get("/api/events/export", params={"lang": "fr"})
    assert gone.content == response.content
    wrong = await api.client.get("/api/events/export", params={"lang": "French"})
    assert wrong.status_code == 422
