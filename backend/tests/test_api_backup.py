# SPDX-License-Identifier: GPL-3.0-only
"""The data backup over the API (step 3.5)."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from apitest import CabinetApi, open_api
from helpertest import RunningHelper, running_helper
from reifeos.backup import Backup
from reifeos.db import Database

SHARE = "192.168.1.10:/volume1/backup"


@pytest.fixture
def system(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    with running_helper(socket_dir, tmp_path) as running:
        yield running


@pytest.fixture
async def api(db: Database, system: RunningHelper) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        api.context.helper = system.client
        api.context.backup = Backup(
            db, db.path, {}, system.client, api.context.events, version="1.2.3", host="schrank"
        )
        yield api


async def test_set_up_and_run_a_backup(api: CabinetApi, system: RunningHelper) -> None:
    response = await api.client.get("/api/system/backup")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "settings": {"share": None, "options": "soft", "name": None, "keep": 3},
        "file_name": "ReifeOS-schrank",
        "running": False,
        "last": None,
    }
    response = await api.client.post("/api/system/backup")
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Das Backup ist noch nicht eingerichtet (NFS-Freigabe fehlt)."
    }

    body = {"share": SHARE, "options": "soft,timeo=100", "name": "Keller", "keep": 5}
    response = await api.client.put("/api/system/backup", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["settings"] == body
    assert response.json()["file_name"] == "Keller"

    response = await api.client.post("/api/system/backup")
    assert response.status_code == 202, response.text
    assert response.json()["running"] is True
    assert api.context.backup is not None
    result = await api.context.backup.wait()
    assert result is not None and result.ok, result
    last = (await api.client.get("/api/system/backup")).json()["last"]
    assert last["ok"] is True
    assert last["file"].startswith("Keller_")
    assert (system.share / last["file"]).is_file()
    assert [e.message for e in await api.events("backup_started")] == [
        "Backup gestartet (im Browser)."
    ]
    assert len(await api.events("backup_finished")) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"share": "nas"},
        {"share": SHARE, "options": "exec"},
        {"share": SHARE, "name": "../x"},
        {"share": SHARE, "keep": 0},
        {"share": SHARE, "unknown": 1},
    ],
)
async def test_wrong_settings(api: CabinetApi, body: dict[str, object]) -> None:
    response = await api.client.put("/api/system/backup", json=body)
    assert response.status_code == 422


async def test_without_backup(api: CabinetApi) -> None:
    api.context.backup = None
    response = await api.client.get("/api/system/backup")
    assert response.status_code == 503
