# SPDX-License-Identifier: GPL-3.0-only
"""Updates over the API (step 5.2): what there is, look now, install."""

import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest

from apitest import CabinetApi, open_api
from helpertest import RunningHelper, installed, running_helper
from reifeos.config import UpdateSettings
from reifeos.db import Database, history
from reifeos.update.releases import Releases
from reifeos.update.status import Stage, UpdateStatus, write_status
from reifeos.update.watch import UpdateWatch
from test_update_releases import LATEST, REPO, changelog_url, github, release

CHANGELOG = """# Was ist neu

## 1.3.0 (26.12.2026)

- Drei

## 1.2.4 (25.12.2026)

- Ohne Release

## 1.2.3 (24.12.2026)

- Läuft schon
"""
CHANGELOG_EN = CHANGELOG.replace("Drei", "Three").replace("Ohne Release", "Without a release")


@pytest.fixture
def system(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    with running_helper(socket_dir, tmp_path) as running:
        yield running


@pytest.fixture
async def api(db: Database, system: RunningHelper, tmp_path: Path) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        layout = installed(tmp_path / "watch-opt", "1.2.3")
        answers: dict[str, bytes | int | dict[str, Any]] = {
            LATEST: release("1.3.0"),
            changelog_url("1.3.0"): CHANGELOG.encode(),
            changelog_url("1.3.0", "CHANGELOG.en.md"): CHANGELOG_EN.encode(),
        }
        api.context.helper = system.client
        api.context.update = UpdateWatch(
            db,
            api.context.events,
            UpdateSettings(),
            version=api.context.version,
            status_file=tmp_path / "update-status.json",
            releases=Releases(REPO, opener=github(**answers)),
            layout=layout,
            prefix=layout.version_dir("1.2.3"),
        )
        yield api


def watch_of(api: CabinetApi) -> UpdateWatch:
    assert api.context.update is not None
    return api.context.update


async def test_before_the_first_look(api: CabinetApi) -> None:
    response = await api.client.get("/api/system/update")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "current": "1.2.3",
        "problem": "",
        "problem_en": "",
        "auto_check": True,
        "latest": None,
        "newer": False,
        "checked_at": None,
        "check_error": "",
        "check_error_en": "",
        "running": False,
        "last": None,
    }


async def test_look_now(api: CabinetApi) -> None:
    response = await api.client.post("/api/system/update/check")
    assert response.status_code == 200, response.text
    info = response.json()
    assert info["newer"] is True
    assert info["latest"]["version"] == "1.3.0"
    assert info["latest"]["url"].endswith("/releases/tag/v1.3.0")
    assert info["latest"]["size"] > 0
    assert info["latest"]["notes_since"] == "1.2.3"
    assert info["latest"]["notes"] == (
        "## 1.3.0 (26.12.2026)\n\n- Drei\n\n## 1.2.4 (25.12.2026)\n\n- Ohne Release"
    )
    assert info["latest"]["notes_en"] == (
        "## 1.3.0 (26.12.2026)\n\n- Three\n\n## 1.2.4 (25.12.2026)\n\n- Without a release"
    )
    assert info["checked_at"] is not None
    events = await api.db.read(lambda conn: history.events(conn, limit=5))
    assert "update_available" in [event.kind for event in events]


async def test_a_failed_look_says_why(api: CabinetApi) -> None:
    watch_of(api).releases = Releases(REPO, opener=github(**{LATEST: 404}))
    info = (await api.client.post("/api/system/update/check")).json()
    assert info["check_error"] == "Auf GitHub ist noch keine Version veröffentlicht"
    assert info["check_error_en"] == "No version is published on GitHub yet"
    assert info["latest"] is None


async def test_install_starts_the_update_in_the_helper(
    api: CabinetApi, system: RunningHelper
) -> None:
    response = await api.client.post("/api/system/update", json={"version": "1.3.0"})
    assert response.status_code == 202, response.text
    assert response.json() == {"version": "1.3.0"}
    [command] = system.fake.ran("systemd-run")
    assert command[-3:] == ["update", "run", "1.3.0"]
    events = await api.db.read(lambda conn: history.events(conn, limit=5))
    started = [event for event in events if event.kind == "update_started"]
    assert started[0].message == "Update von 1.2.3 auf 1.3.0 gestartet (im Browser)."


async def test_install_only_newer_versions(api: CabinetApi, system: RunningHelper) -> None:
    for version, code in (("1.2.3", 422), ("1.0.0", 422), ("latest", 422), ("1.3", 422)):
        response = await api.client.post("/api/system/update", json={"version": version})
        assert response.status_code == code, (version, response.text)
    assert not system.fake.ran("systemd-run")


async def test_one_update_at_a_time(api: CabinetApi, tmp_path: Path) -> None:
    now = int(time.time())
    write_status(
        tmp_path / "update-status.json",
        UpdateStatus("1.2.3", "1.3.0", Stage.INSTALL, "Installiere", now - 60, now - 5),
    )
    info = (await api.client.get("/api/system/update")).json()
    assert info["running"] is True
    assert info["last"]["stage"] == "install"
    response = await api.client.post("/api/system/update", json={"version": "1.3.0"})
    assert response.status_code == 409
    assert response.json()["detail"] == "Es läuft schon ein Update."


async def test_a_started_update_runs_before_it_writes(
    api: CabinetApi, system: RunningHelper, tmp_path: Path
) -> None:
    # Thorsten at the Test-Pi: after a test with a failure, the browser showed no steps
    path = tmp_path / "update-status.json"
    now = int(time.time())
    write_status(
        path,
        UpdateStatus("1.2.3", "1.3.0", Stage.ROLLED_BACK, "Zurück auf 1.2.3", now - 600, now - 500),
    )
    response = await api.client.post("/api/system/update", json={"version": "1.3.0"})
    assert response.status_code == 202, response.text
    info = (await api.client.get("/api/system/update")).json()
    assert info["running"] is True
    assert info["last"] is None  # not the failure from before
    response = await api.client.post("/api/system/update", json={"version": "1.3.0"})
    assert response.status_code == 409
    write_status(path, UpdateStatus("1.2.3", None, Stage.DOWNLOAD, "Lade", now, now))
    info = (await api.client.get("/api/system/update")).json()
    assert info["running"] is True
    assert info["last"]["stage"] == "download"
    write_status(path, UpdateStatus("1.2.3", None, Stage.FAILED, "Kein Netz", now, now + 1))
    info = (await api.client.get("/api/system/update")).json()
    assert info["running"] is False
    assert info["last"]["stage"] == "failed"


async def test_where_no_update_is_possible(api: CabinetApi, system: RunningHelper) -> None:
    watch_of(api).prefix = Path("/usr")
    info = (await api.client.get("/api/system/update")).json()
    assert "nicht aus einer installierten Version" in info["problem"]
    response = await api.client.post("/api/system/update", json={"version": "1.3.0"})
    assert response.status_code == 409
    assert not system.fake.ran("systemd-run")


async def test_without_helper(api: CabinetApi) -> None:
    api.context.helper = None
    info = (await api.client.get("/api/system/update")).json()
    assert info["problem"] == "Kein Systemhelfer"
    response = await api.client.post("/api/system/update", json={"version": "1.3.0"})
    assert response.status_code == 503


async def test_without_updates(api: CabinetApi) -> None:
    api.context.update = None
    assert (await api.client.get("/api/system/update")).status_code == 503


async def test_no_update_in_the_demo_mode(api: CabinetApi, system: RunningHelper) -> None:
    watch_of(api).demo = True
    info = (await api.client.get("/api/system/update")).json()
    assert info["problem_en"] == "the demo mode is on, please switch it off first"
    response = await api.client.post("/api/system/update", json={"version": "1.3.0"})
    assert response.status_code == 409
    assert "Demo-Modus" in response.json()["detail"]
