# SPDX-License-Identifier: GPL-3.0-only
"""The data backup onto an NFS or SMB share (step 3.5, SMB since 0.10.0)."""

import json
import sqlite3
import tarfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from helpertest import RunningHelper, running_helper
from reifeos.backup import (
    BACKUP_KEY,
    Backup,
    BackupError,
    BackupSettings,
    BackupSetup,
    from_piager,
    load_settings,
    make_snapshot,
    megabytes,
)
from reifeos.core.events import EventLog
from reifeos.db import Database, history, settings
from reifeos.helper.client import HelperClient
from reifeos.helper.protocol import HelperError
from reifeos.notify.credentials import CredentialStore

SHARE = "192.168.1.10:/volume1/backup"


@pytest.fixture
def system(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    with running_helper(socket_dir, tmp_path) as running:
        yield running


@pytest.fixture
async def backup(db: Database, system: RunningHelper, tmp_path: Path) -> AsyncIterator[Backup]:
    config = tmp_path / "reifeos.toml"
    config.write_text('log_level = "INFO"\n', encoding="utf-8")
    credentials = tmp_path / "credentials.json"
    credentials.write_text('{"format": 1, "channels": {}}', encoding="utf-8")
    yield Backup(
        db,
        db.path,
        {"reifeos.toml": config, "credentials.json": credentials, "missing.json": None},
        system.client,
        EventLog(db),
        CredentialStore(credentials),
        version="1.2.3",
        host="schrank",
        clock=lambda: 1766408709.0,
    )


def _names(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir())


async def _events(db: Database, kind: str) -> list[history.Event]:
    events = await db.read(lambda c: history.events(c, limit=100))
    return [event for event in events if event.kind == kind]


def test_settings() -> None:
    value = BackupSettings(share=SHARE, options="soft, timeo=50", keep=5)
    assert value.options == "soft,timeo=50"
    assert value.file_name("reifeos-test") == "ReifeOS-reifeos-test"
    assert BackupSettings(share=SHARE, name="Keller").file_name("x") == "Keller"
    for wrong in ({"share": "nas"}, {"options": "exec"}, {"name": "a/b"}, {"keep": 0}):
        with pytest.raises(ValidationError):
            BackupSettings.model_validate(wrong)


def test_smb_settings() -> None:
    value = BackupSettings(protocol="smb", share="smb://nas/Reife Schrank/", options="soft,seal")
    assert value.share == "//nas/Reife Schrank"
    assert value.options == "soft,seal"
    for wrong in ({"share": SHARE}, {"options": "nolock"}):
        with pytest.raises(ValidationError):
            BackupSettings.model_validate({"protocol": "smb"} | wrong)


def test_the_password_does_not_show_in_a_log() -> None:
    setup = BackupSetup(protocol="smb", share="//nas/b", user="reifeos", password="geheim")
    assert "geheim" not in repr(setup)
    assert "geheim" not in repr(setup.login(None))


def test_settings_from_piager() -> None:
    rows = [
        {"id": 1, "nfsvol": " 192.168.0.111:/srv/backup ", "number_of_backups": 3,
         "backup_name": "PiAgerBackup", "nfsopt": "soft,nosuid,nodev", "active": 1},
    ]  # fmt: skip
    value, warning = from_piager(rows)
    assert value == BackupSettings(
        share="192.168.0.111:/srv/backup", options="soft,nosuid,nodev", name="PiAgerBackup"
    )
    assert warning == ""
    assert from_piager([rows[0] | {"nfsvol": ""}]) == (None, "")
    assert from_piager([rows[0] | {"active": 0}]) == (None, "")
    value, warning = from_piager([rows[0] | {"nfsopt": "rw,exec"}])
    assert value is not None
    assert value.options == "soft"
    assert "nicht übernommen" in warning
    value, warning = from_piager([rows[0] | {"nfsvol": "irgendwo"}])
    assert value is None
    assert warning.startswith("Backup-Einstellungen nicht übernommen")


async def test_invalid_stored_settings_count_as_none(db: Database) -> None:
    await db.write(lambda conn: settings.save(conn, {BACKUP_KEY: {"share": "kaputt"}}))
    assert await db.read(load_settings) == BackupSettings()


async def test_snapshot_is_a_checked_single_file(db: Database, tmp_path: Path) -> None:
    await db.write(lambda conn: history.add_event(conn, "x", "info", "vor dem Backup"))
    target = tmp_path / "copy.sqlite3"
    version = make_snapshot(db.path, target)
    assert version > 0
    assert "copy.sqlite3-wal" not in _names(tmp_path)
    copy = sqlite3.connect(target)
    assert copy.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert copy.execute("SELECT message FROM events WHERE kind = 'x'").fetchone()[0] == (
        "vor dem Backup"
    )
    copy.close()


async def test_backup(backup: Backup, system: RunningHelper, db: Database) -> None:
    await backup.configure(BackupSetup(share=SHARE, keep=2))
    await backup.start()
    started = backup.running
    assert started
    with pytest.raises(BackupError, match="läuft schon"):
        await backup.start()
    result = await backup.wait()
    assert result is not None
    assert result.ok, result.message
    assert result.file is not None
    assert result.file.startswith("ReifeOS-schrank_") and result.file.endswith(".tar.gz")
    assert not backup.running
    stored = system.share / result.file
    assert result.bytes == stored.stat().st_size
    assert result.message == f"Backup {result.file} gespeichert ({megabytes(result.bytes)})."
    with tarfile.open(stored) as archive:
        assert archive.getnames() == [
            "manifest.json",
            "reifeos.sqlite3",
            "reifeos.toml",
            "credentials.json",
        ]
        packed = archive.extractfile("manifest.json")
        assert packed is not None
        manifest = json.load(packed)
        assert manifest["reifeos"] == "1.2.3"
        assert manifest["host"] == "schrank"
        assert manifest["created_at"] == 1766408709
        assert manifest["files"] == ["reifeos.sqlite3", "reifeos.toml", "credentials.json"]
        assert all(member.mode == 0o600 and member.uid == 0 for member in archive.getmembers())
        archive.extract("reifeos.sqlite3", system.share / "restored", filter="data")
    restored = sqlite3.connect(system.share / "restored" / "reifeos.sqlite3")
    assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    restored.close()
    # nothing stays behind on the SD card
    assert sorted(p.name for p in db.path.parent.iterdir() if p.name.startswith(".backup")) == []
    options = "nosuid,nodev,noexec,nfsvers=3,nolock,soft"
    assert system.fake.ran("mount") == [
        ["mount", "-n", "-t", "nfs", "-o", used, SHARE, str(system.share)]
        for used in (options + ",retry=0", options)  # first the check, then the backup
    ]
    finished = await _events(db, "backup_finished")
    assert [e.message for e in finished] == [result.message]


async def test_a_failed_backup_is_an_event(
    backup: Backup, system: RunningHelper, db: Database
) -> None:
    await backup.configure(BackupSetup(share=SHARE))
    system.fake.on("mount", returncode=32, stderr="mount.nfs: Connection timed out")
    await backup.start()
    result = await backup.wait()
    assert result is not None
    assert not result.ok
    assert result.message == "Das NAS antwortet nicht."
    failed = await _events(db, "backup_failed")
    assert [e.message for e in failed] == ["Backup gescheitert: Das NAS antwortet nicht."]
    assert backup.last == result


async def test_backup_onto_an_smb_share(backup: Backup, system: RunningHelper) -> None:
    """The login reaches the helper and is in the archive with the other access data."""
    await backup.configure(
        BackupSetup(protocol="smb", share="//nas/backup", user="FIRMA\\reifeos", password="geheim")
    )
    await backup.start()
    result = await backup.wait()
    assert result is not None
    assert result.ok, result.message
    data = b"ip=192.168.1.10,user=reifeos,domain=FIRMA,iocharset=utf8,soft,pass=geheim"
    assert system.smb_mounts == [("//nas/backup", data)] * 2  # the check and the backup
    assert not system.fake.ran("mount")
    assert system.fake.ran("umount")
    assert result.file is not None
    with tarfile.open(system.share / result.file) as archive:
        packed = archive.extractfile("credentials.json")
        assert packed is not None
        assert json.load(packed)["backup"] == {"user": "FIRMA\\reifeos", "password": "geheim"}


async def test_a_share_that_does_not_work_stops_the_backup_before_it_packs(
    backup: Backup, system: RunningHelper, monkeypatch: pytest.MonkeyPatch
) -> None:
    def pack(snapshot: Path, packed: Path) -> int:
        raise AssertionError("packed for a share that does not work")

    monkeypatch.setattr(backup, "_pack", pack)
    await backup.configure(BackupSetup(share=SHARE))
    system.fake.on("mount", returncode=32, stderr="mount.nfs: access denied by server")
    await backup.start()
    result = await backup.wait()
    assert result is not None
    assert result.message.startswith("Das NAS verweigert den Zugriff.")


async def test_check(backup: Backup, system: RunningHelper) -> None:
    with pytest.raises(BackupError, match="nicht eingerichtet"):
        await backup.check()
    await backup.configure(BackupSetup(share=SHARE))
    await backup.check()
    assert _names(system.share) == []
    assert len(system.fake.ran("umount")) == 1
    system.fake.on("mount", returncode=32, stderr="mount.nfs: Connection timed out")
    with pytest.raises(HelperError, match="Das NAS antwortet nicht"):
        await backup.check()
    system.fake.on("mount")
    await backup.start()
    with pytest.raises(BackupError, match="läuft gerade ein Backup"):
        await backup.check()
    await backup.wait()


async def test_no_backup_without_a_share(backup: Backup) -> None:
    with pytest.raises(BackupError, match="nicht eingerichtet"):
        await backup.start()


async def test_without_the_helper(backup: Backup, socket_dir: Path) -> None:
    backup.helper = HelperClient(str(socket_dir / "missing.sock"))
    await backup.configure(BackupSetup(share=SHARE))
    await backup.start()
    result = await backup.wait()
    assert result is not None
    assert "Systemhelfer läuft nicht" in result.message


async def test_too_little_space(backup: Backup, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("reifeos.backup.shutil.disk_usage", lambda path: SimpleNamespace(free=1000))
    await backup.configure(BackupSetup(share=SHARE))
    await backup.start()
    result = await backup.wait()
    assert result is not None
    assert result.message.startswith("Auf der SD-Karte ist zu wenig Platz für das Backup")
