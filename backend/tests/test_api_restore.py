# SPDX-License-Identifier: GPL-3.0-only
"""Putting back a backup over the API (0.16.0): from the NAS or as a file, look, start."""

import asyncio
import contextlib
import os
import shutil
from collections import namedtuple
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from apitest import CabinetApi, open_api
from helpertest import RunningHelper, running_helper
from reifeos.backup import Backup
from reifeos.db import Database, settings
from reifeos.notify.credentials import CredentialStore
from reifeos.restore.service import Restore
from reifeos.restore.status import RestoreStage, RestoreStatus, write_status
from restoretest import CONFIG, MADE_AT, make_backup, make_database

URL = "/api/system/restore"
SHARE = {"share": "192.168.1.10:/volume1/backup"}
NAME = "ReifeOS-schrank_2026-12-25-130000_auto.tar.gz"
NOW = 1_798_300_000


@pytest.fixture
def system(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    with running_helper(socket_dir, tmp_path) as running:
        yield running


@dataclass
class Pi:
    api: CabinetApi
    restore: Restore
    system: RunningHelper
    file: Path
    """A backup of Anna's data."""
    now: float = NOW
    update_running: bool = False

    async def state(self) -> dict[str, Any]:
        response = await self.api.client.get(URL)
        assert response.status_code == 200, response.text
        answer: dict[str, Any] = response.json()
        return answer

    async def upload(self, content: bytes | None = None, name: str = "b.tar.gz") -> dict[str, Any]:
        data = self.file.read_bytes() if content is None else content
        response = await self.api.client.put(f"{URL}/upload", params={"name": name}, content=data)
        assert response.status_code == 202, response.text
        await self.restore.wait()
        return await self.state()

    def status(self, stage: RestoreStage, message: str = "…", at: int = NOW) -> None:
        write_status(self.restore.status_file, RestoreStatus(MADE_AT, stage, message, NOW, at))


@pytest.fixture
async def pi(db: Database, system: RunningHelper, tmp_path: Path) -> AsyncIterator[Pi]:
    system.config.write_text(CONFIG, encoding="utf-8")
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

        found: list[Pi] = []

        async def update_running() -> bool:
            return found[0].update_running

        api.context.restore = Restore(
            db,
            tmp_path / "data",
            api.context.backup,
            system.client,
            api.context.events,
            config_file=system.config,
            update_running=update_running,
            version="0.16.0",
            status_file=tmp_path / "restore.json",
            installed_config=system.config,
            clock=lambda: found[0].now,
            poll_s=0.01,
        )
        (tmp_path / "data").mkdir()
        file = make_backup(tmp_path / "anna.tar.gz", make_database(tmp_path / "anna.db", "Anna"))
        found.append(Pi(api, api.context.restore, system, file))
        yield found[0]


async def test_before_anything(pi: Pi) -> None:
    assert await pi.state() == {
        "impossible": "",
        "impossible_en": "",
        "phase": "idle",
        "source": None,
        "file": None,
        "received": 0,
        "total": None,
        "problem": "",
        "problem_en": "",
        "contents": None,
        "running": False,
        "last": None,
    }


async def test_from_the_nas(pi: Pi) -> None:
    response = await pi.api.client.get(f"{URL}/files")
    assert response.status_code == 409  # no share yet
    await pi.api.client.put("/api/system/backup", json=SHARE)
    shutil.copy(pi.file, pi.system.share / NAME)
    os.utime(pi.system.share / NAME, (MADE_AT, MADE_AT))

    response = await pi.api.client.get(f"{URL}/files")
    assert response.status_code == 200, response.text
    [file] = response.json()["files"]
    assert (file["name"], file["auto"]) == (NAME, True)
    assert file["bytes"] == pi.file.stat().st_size

    response = await pi.api.client.post(
        f"{URL}/fetch", json={"name": file["name"], "bytes": file["bytes"]}
    )
    assert response.status_code == 202, response.text
    assert response.json()["source"] == "nas"
    await pi.restore.wait()
    state = await pi.state()
    assert (state["phase"], state["file"], state["total"]) == ("ready", NAME, file["bytes"])
    assert state["contents"] == {
        "created_at": MADE_AT,
        "host": "schrank",
        "version": "0.11.0",
        "users": ["Anna"],
        "measured_from": MADE_AT - 60,
        "measured_to": MADE_AT - 60,
        "control": True,
        "program": None,
        "program_phase": None,
        "program_phases": 0,
        "credentials": True,
        "config": "same",
        "config_changes": [],
    }
    assert not pi.restore.folder.incoming.exists()


async def test_a_file_that_is_gone_from_the_nas(pi: Pi) -> None:
    await pi.api.client.put("/api/system/backup", json=SHARE)
    response = await pi.api.client.post(f"{URL}/fetch", json={"name": NAME})
    assert response.status_code == 202, response.text
    await pi.restore.wait()
    state = await pi.state()
    assert (state["phase"], state["file"]) == ("idle", None)
    assert state["problem"] == f"{NAME} gibt es auf der Freigabe nicht mehr."
    assert state["problem_en"] == f"{NAME} is no longer on the share."
    assert list(pi.restore.folder.root.iterdir()) == []


async def test_only_names_of_backups(pi: Pi) -> None:
    response = await pi.api.client.post(f"{URL}/fetch", json={"name": "../../etc/shadow"})
    assert response.status_code == 422
    assert "endet auf .tar.gz" in response.json()["detail"]


async def test_as_a_file(pi: Pi) -> None:
    state = await pi.upload(name="my backup.tar.gz")
    assert (state["phase"], state["source"]) == ("ready", "upload")
    assert state["file"] == "my backup.tar.gz"
    assert state["received"] == state["total"] == pi.file.stat().st_size
    assert state["contents"]["users"] == ["Anna"]


async def test_a_file_that_is_no_backup(pi: Pi) -> None:
    await pi.upload()
    state = await pi.upload(b"GIF89a, a nice picture")
    assert state["problem"] == "Das ist kein Backup von ReifeOS."
    assert state["problem_en"] == "This is not a backup from ReifeOS."
    assert (state["phase"], state["contents"]) == ("idle", None)  # the first one is gone too
    # the next good one works, and the problem goes away
    state = await pi.upload()
    assert (state["phase"], state["problem"]) == ("ready", "")


async def test_an_empty_file(pi: Pi) -> None:
    response = await pi.api.client.put(f"{URL}/upload", content=b"")
    assert response.status_code == 422
    assert response.json()["detail"] == "Es kam keine Datei an."


async def test_too_big_for_the_card(pi: Pi, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(1, 1, 64 * 1024 * 1024))
    response = await pi.api.client.put(f"{URL}/upload", content=pi.file.read_bytes())
    assert response.status_code == 507
    assert "zu wenig Platz" in response.json()["detail"]
    assert (await pi.state())["phase"] == "idle"


async def test_a_card_that_fails(pi: Pi, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> int:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(pi.restore, "_open_incoming", broken)
    response = await pi.api.client.put(f"{URL}/upload", content=b"x")
    assert response.status_code == 422
    assert response.json()["detail"] == "Schreiben auf die SD-Karte ging nicht: Input/output error"


async def test_one_at_a_time_and_a_browser_that_goes_away(pi: Pi) -> None:
    arrived, more = asyncio.Event(), asyncio.Event()

    async def slow() -> AsyncIterator[bytes]:
        yield b"first"
        arrived.set()
        await more.wait()

    task = asyncio.create_task(pi.restore.receive(slow(), "slow.tar.gz", 1000))
    await asyncio.wait_for(arrived.wait(), 5)
    state = await pi.state()
    assert (state["phase"], state["received"], state["total"]) == ("loading", 5, 1000)
    for response in (
        await pi.api.client.put(f"{URL}/upload", content=b"second"),
        await pi.api.client.delete(URL),
    ):
        assert response.status_code == 409
        assert "ein Backup geladen" in response.json()["detail"]

    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    state = await pi.state()
    assert (state["phase"], state["problem"]) == ("idle", "Die Übertragung brach ab.")
    assert list(pi.restore.folder.root.iterdir()) == []


async def test_discard(pi: Pi) -> None:
    await pi.upload()
    response = await pi.api.client.delete(URL)
    assert response.status_code == 200
    assert (response.json()["phase"], response.json()["contents"]) == ("idle", None)
    assert not pi.restore.folder.ready.exists()
    response = await pi.api.client.post(URL, json={})
    assert response.status_code == 422
    assert response.json()["detail"] == "Es liegt kein geprüftes Backup bereit."


async def test_start(pi: Pi) -> None:
    await pi.upload()
    response = await pi.api.client.post(URL, json={"config": True})
    assert response.status_code == 202, response.text
    # nothing written yet, but it runs
    assert (response.json()["running"], response.json()["last"]) == (True, None)
    [command] = pi.system.fake.ran("systemd-run")
    assert command[-3:] == ["restore", "run", "--with-config"]
    [event] = await pi.api.events("restore_started")
    assert event.message.endswith(" wird eingespielt (im Browser gestartet).")

    pi.status(RestoreStage.SWITCH, "Halte ReifeOS an")
    state = await pi.state()
    assert state["running"]
    assert (state["last"]["message"], state["last"]["message_en"]) == (
        "Halte ReifeOS an",
        "Stopping ReifeOS",
    )
    for response in (
        await pi.api.client.post(URL, json={}),
        await pi.api.client.put(f"{URL}/upload", content=b"x"),
        await pi.api.client.delete(URL),
    ):
        assert response.status_code == 409

    pi.status(RestoreStage.FAILED, "Backup nicht eingespielt: x. ReifeOS läuft weiter wie bisher.")
    state = await pi.state()
    assert not state["running"]
    assert state["phase"] == "ready"  # to try again
    assert state["last"]["message_en"] == (
        "Backup not restored: x. ReifeOS keeps running as before."
    )


async def test_a_job_that_the_power_cut_ended(pi: Pi) -> None:
    pi.status(RestoreStage.SWITCH, "Spiele das Backup ein")
    assert (await pi.state())["running"]
    pi.now += 3600
    state = await pi.state()
    assert (state["running"], state["last"]) == (False, None)


async def test_not_beside_a_backup_or_an_update(pi: Pi, monkeypatch: pytest.MonkeyPatch) -> None:
    await pi.api.client.put("/api/system/backup", json=SHARE)
    await pi.upload()
    pi.update_running = True
    response = await pi.api.client.post(URL, json={})
    assert (response.status_code, response.json()["detail"]) == (409, "Es läuft gerade ein Update.")
    pi.update_running = False
    monkeypatch.setattr(Backup, "running", property(lambda self: True))
    for response in (
        await pi.api.client.post(URL, json={}),
        await pi.api.client.get(f"{URL}/files"),
        await pi.api.client.post(f"{URL}/fetch", json={"name": NAME}),
    ):
        assert response.status_code == 409
        assert response.json()["detail"].startswith("Es läuft gerade ein Backup")
    assert not pi.system.fake.ran("systemd-run")


async def test_the_helper_refuses(pi: Pi) -> None:
    await pi.upload()
    pi.system.fake.on("systemctl", "is-active", returncode=0)
    response = await pi.api.client.post(URL, json={})
    assert response.status_code == 409
    assert not (await pi.state())["running"]
    assert await pi.api.events("restore_started") == []


async def test_a_configuration_that_cannot_be_taken_over(pi: Pi, tmp_path: Path) -> None:
    file = make_backup(tmp_path / "b.tar.gz", tmp_path / "anna.db", config=None)
    state = await pi.upload(file.read_bytes())
    assert state["contents"]["config"] == "missing"
    response = await pi.api.client.post(URL, json={"config": True})
    assert response.status_code == 422
    assert "lässt sich nicht übernehmen" in response.json()["detail"]


async def test_on_a_pc(pi: Pi, tmp_path: Path) -> None:
    pi.restore.config_file = None
    state = await pi.upload()
    assert state["impossible"].startswith("Einspielen geht nur auf einem Pi")
    assert state["impossible_en"].startswith("Restoring only works on a Pi")
    assert state["contents"]["config"] == "unusable"
    response = await pi.api.client.post(URL, json={})
    assert response.status_code == 422


async def test_without_a_helper(pi: Pi, tmp_path: Path) -> None:
    await pi.api.client.put("/api/system/backup", json=SHARE)
    pi.system.client.path = str(tmp_path / "nobody")
    response = await pi.api.client.get(f"{URL}/files")
    assert response.status_code == 503


async def test_what_a_stop_left_behind_is_cleaned_up(pi: Pi) -> None:
    folder = pi.restore.folder
    folder.ready.mkdir(parents=True)
    (folder.ready / "reifeos.sqlite3").touch()
    folder.incoming.touch()
    folder.before.mkdir()
    await pi.restore.prepare()
    assert [path.name for path in folder.root.iterdir()] == ["before"]


@pytest.mark.parametrize(
    ("stage", "kind", "severity"),
    [
        (RestoreStage.DONE, "restore_finished", "info"),
        (RestoreStage.FAILED, "restore_failed", "warning"),
        (RestoreStage.ROLLED_BACK, "restore_rolled_back", "warning"),
    ],
)
async def test_how_it_ended_is_an_event_once(
    pi: Pi, stage: RestoreStage, kind: str, severity: str
) -> None:
    pi.status(RestoreStage.CHECK)
    for _ in range(2):  # the service starts again some time later
        task = asyncio.create_task(pi.restore.run())
        await asyncio.sleep(0.05)
        pi.status(stage, "So ging es aus.")
        await asyncio.sleep(0.1)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    [event] = await pi.api.events(kind)
    assert (event.severity, event.message) == (severity, "So ging es aus.")
    assert await pi.api.db.read(lambda conn: settings.get(conn, "restore_reported")) == NOW


async def test_an_error_nobody_thought_of(pi: Pi, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> None:
        raise RuntimeError("oops")

    monkeypatch.setattr("reifeos.restore.service.check", broken)
    state = await pi.upload()
    assert (state["phase"], state["problem"]) == ("idle", "Interner Fehler: oops")
