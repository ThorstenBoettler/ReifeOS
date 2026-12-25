# SPDX-License-Identifier: GPL-3.0-only
"""The data backup over the API (step 3.5, SMB since 0.10.0)."""

import json
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from apitest import CabinetApi, open_api
from helpertest import RunningHelper, running_helper
from reifeos.backup import Backup
from reifeos.db import Database
from reifeos.notify.credentials import CredentialStore

SHARE = "192.168.1.10:/volume1/backup"
SMB = {"protocol": "smb", "share": "//nas.local/backup", "user": "reifeos", "password": "geh,eim"}


@pytest.fixture
def system(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    with running_helper(socket_dir, tmp_path) as running:
        yield running


@pytest.fixture
async def api(db: Database, system: RunningHelper, tmp_path: Path) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        api.context.helper = system.client
        api.context.backup = Backup(
            db,
            db.path,
            {},
            system.client,
            api.context.events,
            CredentialStore(tmp_path / "credentials.json"),
            version="1.2.3",
            host="schrank",
        )
        yield api


async def test_set_up_and_run_a_backup(api: CabinetApi, system: RunningHelper) -> None:
    response = await api.client.get("/api/system/backup")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "settings": {
            "protocol": "nfs",
            "share": None,
            "options": "soft",
            "name": None,
            "keep": 3,
            "auto_days": None,
            "auto_at": "03:00",
            "user": None,
            "password": "",
        },
        "file_name": "ReifeOS-schrank",
        "running": False,
        "last": None,
        "next_auto_at": None,
    }
    response = await api.client.post("/api/system/backup")
    assert response.status_code == 409
    assert response.json()["detail"] == "Das Backup ist noch nicht eingerichtet (Freigabe fehlt)."

    body = {
        "share": SHARE,
        "options": "soft,timeo=100",
        "name": "Keller",
        "keep": 5,
        "auto_days": 7,
        "auto_at": "22:15",
    }
    response = await api.client.put("/api/system/backup", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["settings"] == body | {"protocol": "nfs", "user": None, "password": ""}
    assert response.json()["file_name"] == "Keller"
    next_at = response.json()["next_auto_at"]
    assert time.strftime("%H:%M", time.localtime(next_at)) == "22:15"
    assert 0 < next_at - time.time() <= 86_400

    response = await api.client.post("/api/system/backup")
    assert response.status_code == 202, response.text
    assert response.json()["running"] is True
    assert api.context.backup is not None
    result = await api.context.backup.wait()
    assert result is not None and result.ok, result
    last = (await api.client.get("/api/system/backup")).json()["last"]
    assert last["ok"] is True
    assert last["auto"] is False
    assert last["file"].startswith("Keller_")
    assert (system.share / last["file"]).is_file()
    assert [e.message for e in await api.events("backup_started")] == [
        "Backup gestartet (im Browser)."
    ]
    assert len(await api.events("backup_finished")) == 1


async def test_an_smb_share_never_shows_its_password(
    api: CabinetApi, system: RunningHelper, tmp_path: Path
) -> None:
    response = await api.client.put(
        "/api/system/backup", json=SMB | {"share": r"\\nas.local\backup"}
    )
    assert response.status_code == 200, response.text
    shown = response.json()["settings"]
    assert shown["share"] == "//nas.local/backup"
    assert (shown["user"], shown["password"]) == ("reifeos", "***")
    assert "geh,eim" not in response.text
    assert "geh,eim" not in (await api.client.get("/api/system/backup")).text
    stored = json.loads((tmp_path / "credentials.json").read_text())
    assert stored["backup"] == {"user": "reifeos", "password": "geh,eim"}

    # sent back as shown, the password stays
    response = await api.client.put("/api/system/backup", json=shown | {"keep": 7})
    assert response.status_code == 200, response.text
    assert response.json()["settings"]["keep"] == 7
    response = await api.client.post("/api/system/backup")
    assert response.status_code == 202, response.text
    assert api.context.backup is not None
    result = await api.context.backup.wait()
    assert result is not None and result.ok, result
    source, data = system.smb_mounts[-1]
    assert source == "//nas.local/backup"
    assert data.endswith(b",pass=geh,,eim")

    # back to NFS: the login is gone
    response = await api.client.put("/api/system/backup", json={"share": SHARE})
    assert response.status_code == 200, response.text
    assert response.json()["settings"]["password"] == ""
    assert "backup" not in json.loads((tmp_path / "credentials.json").read_text())


async def test_check_the_share(api: CabinetApi, system: RunningHelper) -> None:
    url = "/api/system/backup/check"
    response = await api.client.post(url)
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is False
    assert "nicht eingerichtet" in response.json()["message"]

    await api.client.put("/api/system/backup", json={"share": SHARE})
    assert (await api.client.post(url)).json() == {
        "ok": True,
        "message": "",
        "message_en": "",
    }
    assert list(system.share.iterdir()) == []

    system.fake.on("mount", returncode=32, stderr="mount.nfs: Connection timed out")
    response = await api.client.post(url)
    assert response.json() == {
        "ok": False,
        "message": "Das NAS antwortet nicht.",
        "message_en": "The NAS does not answer.",
    }
    # a check is no backup: nothing to report
    assert (await api.client.get("/api/system/backup")).json()["last"] is None
    assert await api.events("backup_failed") == []


async def test_a_password_to_keep_must_be_there(api: CabinetApi) -> None:
    response = await api.client.put("/api/system/backup", json=SMB | {"password": "***"})
    assert response.status_code == 422
    assert response.json()["detail"] == "Es ist noch kein Passwort gespeichert."
    assert (await api.client.get("/api/system/backup")).json()["settings"]["share"] is None


async def test_a_lost_login_is_shown_and_named(api: CabinetApi, tmp_path: Path) -> None:
    await api.client.put("/api/system/backup", json=SMB)
    (tmp_path / "credentials.json").unlink()
    response = await api.client.get("/api/system/backup")
    assert response.status_code == 200, response.text
    assert response.json()["settings"]["user"] is None
    response = await api.client.post("/api/system/backup")
    assert response.status_code == 409
    assert response.json()["detail"] == "Für die SMB-Freigabe fehlen Benutzer und Passwort."


async def test_an_unreadable_file_is_not_overwritten(api: CabinetApi, tmp_path: Path) -> None:
    file = tmp_path / "credentials.json"
    file.write_text("{kaputt", encoding="utf-8")
    response = await api.client.put("/api/system/backup", json=SMB)
    assert response.status_code == 500
    assert "kein gültiges JSON" in response.json()["detail"]
    assert file.read_text(encoding="utf-8") == "{kaputt"
    # an NFS share needs nothing from the file
    response = await api.client.put("/api/system/backup", json={"share": SHARE})
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "body",
    [
        {"share": "nas"},
        {"share": SHARE, "options": "exec"},
        {"share": SHARE, "name": "../x"},
        {"share": SHARE, "keep": 0},
        {"share": SHARE, "auto_days": 0},
        {"share": SHARE, "auto_days": 7, "auto_at": "25:00"},
        {"share": None, "auto_days": 7},
        {"share": SHARE, "unknown": 1},
        {"share": SHARE, "user": "reifeos"},
        SMB | {"share": SHARE},
        SMB | {"user": None},
        SMB | {"user": "a,b"},
        SMB | {"password": "a\nb"},
        SMB | {"options": "timeo=50"},
        SMB | {"protocol": "ftp"},
    ],
)
async def test_wrong_settings(api: CabinetApi, body: dict[str, object]) -> None:
    response = await api.client.put("/api/system/backup", json=body)
    assert response.status_code == 422


async def test_without_backup(api: CabinetApi) -> None:
    api.context.backup = None
    response = await api.client.get("/api/system/backup")
    assert response.status_code == 503
