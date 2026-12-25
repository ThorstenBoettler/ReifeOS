# SPDX-License-Identifier: GPL-3.0-only
"""Storing a backup on an NFS or SMB share in the system helper (step 3.5)."""

import contextlib
import errno
import logging
import os
import stat
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from fakesystem import FakeSystem
from reifeos.helper.backup import BackupStore, mount_options
from reifeos.helper.base import SlowProgramError
from reifeos.helper.protocol import HelperError, InvalidRequestError

WHEN = time.struct_time((2026, 12, 22, 13, 5, 9, 1, 356, 0))
ARGS = {
    "share": "192.168.1.10:/volume1/backup",
    "options": "soft",
    "name": "ReifeOS",
    "keep": 2,
    "size": 2_100_000,
}

SMB = {"protocol": "smb", "share": "//nas/backup", "user": "reifeos", "password": "geheim"}


@pytest.fixture
def share(tmp_path: Path) -> Path:
    """Stands in for the mounted share."""
    path = tmp_path / "nfs"
    path.mkdir()
    return path


@pytest.fixture
def fake() -> FakeSystem:
    return FakeSystem().on("mount").on("umount")


@pytest.fixture
def store(fake: FakeSystem, share: Path) -> BackupStore:
    return BackupStore(
        fake,
        mount_dir=share,
        now=lambda: WHEN,
        smb_mount=lambda source, target, flags, data: None,
        smb_resolve=lambda host: ["192.168.1.10"],
    )


def _pipe(data: bytes) -> Iterator[int]:
    """The read end of a pipe a thread writes ``data`` into, as the service does."""
    read, write = os.pipe()

    def writer() -> None:
        with contextlib.suppress(BrokenPipeError), os.fdopen(write, "wb") as file:
            file.write(data)  # the helper may give up before reading it all

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        yield read
    finally:
        os.close(read)
        thread.join()


@pytest.fixture
def backup() -> Iterator[int]:
    yield from _pipe(b"backup " * 300_000)  # more than a chunk and a pipe buffer


def test_mount_options() -> None:
    assert mount_options(["soft"]) == "nosuid,nodev,noexec,nfsvers=3,nolock,soft"
    assert mount_options(["nosuid", "vers=4.1"]) == "nosuid,nodev,noexec,vers=4.1"
    assert mount_options(["nfsvers=3", "lock"]) == "nosuid,nodev,noexec,nfsvers=3,lock"


def test_store(store: BackupStore, fake: FakeSystem, share: Path, backup: int) -> None:
    """One made by hand deletes nothing, however many there are."""
    (share / "ReifeOS_2026-12-19-010000_auto.tar.gz").write_bytes(b"automatic")
    (share / "ReifeOS_2026-12-20-010000.tar.gz").write_bytes(b"old")
    (share / "ReifeOS_2026-12-21-010000.tar.gz").write_bytes(b"newer")
    (share / "Anderer_2026-01-01-010000.tar.gz").write_bytes(b"not ours")
    (share / "ReifeOS-notes.txt").write_bytes(b"not a backup")
    result = store.store(ARGS, [backup]).result
    assert result == {
        "file": "ReifeOS_2026-12-22-130509.tar.gz",
        "bytes": 2_100_000,
        "removed": [],
    }
    stored = share / "ReifeOS_2026-12-22-130509.tar.gz"
    assert stored.read_bytes() == b"backup " * 300_000
    assert stat.S_IMODE(stored.stat().st_mode) == 0o640
    assert sorted(p.name for p in share.iterdir()) == [
        "Anderer_2026-01-01-010000.tar.gz",
        "ReifeOS-notes.txt",
        "ReifeOS_2026-12-19-010000_auto.tar.gz",
        "ReifeOS_2026-12-20-010000.tar.gz",
        "ReifeOS_2026-12-21-010000.tar.gz",
        "ReifeOS_2026-12-22-130509.tar.gz",
    ]
    assert fake.calls == [
        [
            "mount", "-n", "-t", "nfs", "-o", "nosuid,nodev,noexec,nfsvers=3,nolock,soft",
            "192.168.1.10:/volume1/backup", str(share),
        ],
        ["umount", "-n", str(share)],
    ]  # fmt: skip


def test_an_automatic_backup_deletes_only_old_automatic_ones(
    store: BackupStore, share: Path, backup: int
) -> None:
    stay = [
        "Anderer_2026-01-01-010000_auto.tar.gz",  # another cabinet's
        "ReifeOS_2026-12-18-010000.tar.gz",
        "ReifeOS_2026-12-19-010000.tar.gz",
        "ReifeOS_2026-12-21-010000.tar.gz",
        # by hand, with a name that a person picked
        "ReifeOS_auto_2026-12-18-010000.tar.gz",
    ]
    automatic = ["ReifeOS_2026-12-20-010000_auto.tar.gz", "ReifeOS_2026-12-21-030000_auto.tar.gz"]
    for name in stay + automatic:
        (share / name).write_bytes(b"old")
    result = store.store(ARGS | {"auto": True}, [backup]).result
    assert result["file"] == "ReifeOS_2026-12-22-130509_auto.tar.gz"
    assert result["removed"] == ["ReifeOS_2026-12-20-010000_auto.tar.gz"]
    assert sorted(p.name for p in share.iterdir()) == sorted(
        [*stay, "ReifeOS_2026-12-21-030000_auto.tar.gz", "ReifeOS_2026-12-22-130509_auto.tar.gz"]
    )


def test_check(store: BackupStore, fake: FakeSystem, share: Path) -> None:
    (share / ".ReifeOS.test").write_bytes(b"left over from a check that was cut off")
    (share / "ReifeOS_2026-12-20-010000.tar.gz").write_bytes(b"old")
    assert store.check(ARGS, []).result == {"share": ARGS["share"]}
    assert [p.name for p in share.iterdir()] == ["ReifeOS_2026-12-20-010000.tar.gz"]
    [mount, umount] = fake.calls
    assert mount[5] == "nosuid,nodev,noexec,nfsvers=3,nolock,soft,retry=0"
    assert umount == ["umount", "-n", str(share)]


def test_check_needs_the_right_to_delete(
    store: BackupStore, fake: FakeSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(path: Path) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(Path, "unlink", refuse)
    with pytest.raises(HelperError, match="nichts umbenennen oder löschen"):
        store.check(ARGS | SMB, [])
    assert fake.ran("umount")


def test_check_on_a_full_share_leaves_nothing_behind(
    store: BackupStore, share: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(fd: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(HelperError, match="kein Platz mehr"):
        store.check(ARGS | SMB, [])
    assert list(share.iterdir()) == []


def test_check_on_a_read_only_share(store: BackupStore, monkeypatch: pytest.MonkeyPatch) -> None:
    def read_only(path: Path, flags: int, mode: int) -> int:
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(os, "open", read_only)
    with pytest.raises(HelperError, match="nur zum Lesen"):
        store.check(ARGS, [])


def test_a_mount_that_hangs(store: BackupStore, fake: FakeSystem) -> None:
    def hang(command: list[str]) -> None:
        raise SlowProgramError("mount ist nach 60 s nicht fertig geworden.")

    fake.on("mount", effect=hang)
    with pytest.raises(HelperError, match="Das NAS antwortet nicht"):
        store.check(ARGS | {"options": "soft,vers=4.2"}, [])
    assert not fake.ran("umount")


def test_check_says_why_not(store: BackupStore, fake: FakeSystem) -> None:
    fake.on("mount", returncode=32, stderr="mount.nfs: Connection timed out")
    with pytest.raises(HelperError, match="antwortet nicht"):
        store.check(ARGS, [])
    with pytest.raises(InvalidRequestError):
        store.check(ARGS | {"name": "../x"}, [])


@pytest.mark.parametrize(
    ("stderr", "message"),
    [
        ("mount.nfs: access denied by server while mounting x:/y", "verweigert den Zugriff"),
        ("mount.nfs: mounting x:/y failed, reason given by server: No such file or directory",
         "gibt es auf dem NAS so nicht"),
        ("mount.nfs: Connection timed out", "antwortet nicht"),
        ("mount.nfs: Resource temporarily unavailable for x:/y on /run/x", "nicht zu finden"),
        ("mount.nfs: Failed to resolve server x: Name or service not known", "nicht zu finden"),
        ("mount: /run/x: bad option; for several filesystems (e.g. nfs, cifs) you might need a "
         "/sbin/mount.<type> helper program.", "nfs-common"),
        ("mount.nfs: something odd", "ließ sich nicht einhängen: mount.nfs: something odd"),
    ],
)  # fmt: skip
def test_mount_problems(
    store: BackupStore, fake: FakeSystem, backup: int, stderr: str, message: str
) -> None:
    fake.on("mount", returncode=32, stderr=stderr)
    with pytest.raises(HelperError, match=message):
        store.store(ARGS, [backup])
    assert not fake.ran("umount")


def test_store_on_an_smb_share(
    store: BackupStore, fake: FakeSystem, share: Path, backup: int
) -> None:
    mounts: list[tuple[str, Path, bytes]] = []
    store.smb_mount = lambda source, target, flags, data: mounts.append((source, target, data))
    (share / "ReifeOS_2026-12-20-010000_auto.tar.gz").write_bytes(b"old")
    result = store.store(ARGS | SMB | {"keep": 1, "auto": True}, [backup]).result
    assert result["removed"] == ["ReifeOS_2026-12-20-010000_auto.tar.gz"]
    assert [p.name for p in share.iterdir()] == ["ReifeOS_2026-12-22-130509_auto.tar.gz"]
    data = b"ip=192.168.1.10,user=reifeos,iocharset=utf8,soft,pass=geheim"
    assert mounts == [("//nas/backup", share, data)]
    assert fake.calls == [["umount", "-n", str(share)]]


def test_the_password_stays_out_of_the_log(
    store: BackupStore, backup: int, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(source: str, target: Path, flags: int, data: bytes) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    store.smb_mount = refuse
    with caplog.at_level(logging.DEBUG), pytest.raises(HelperError, match="lehnt die Anmeldung"):
        store.store(ARGS | SMB, [backup])
    assert "//nas/backup" in caplog.text
    assert "geheim" not in caplog.text


def test_an_incomplete_backup_leaves_nothing_behind(
    store: BackupStore, fake: FakeSystem, share: Path
) -> None:
    for read in _pipe(b"backup " * 1000):
        with pytest.raises(HelperError, match=r"nicht vollständig an \(7000 von 2100000 Bytes\)"):
            store.store(ARGS, [read])
    assert list(share.iterdir()) == []
    assert fake.ran("umount")


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write anywhere")
@pytest.mark.parametrize(("change", "message"), [({}, "nobody"), (SMB, "Schreibrechte")])
def test_a_share_without_write_access(
    store: BackupStore, share: Path, backup: int, change: dict[str, str], message: str
) -> None:
    share.chmod(0o500)
    try:
        with pytest.raises(HelperError, match=message):
            store.store(ARGS | change, [backup])
        with pytest.raises(HelperError, match=message):
            store.check(ARGS | change, [])
    finally:
        share.chmod(0o700)


def test_the_arguments_are_checked_before_mounting(
    store: BackupStore, fake: FakeSystem, backup: int
) -> None:
    for change in (
        {"share": "nas"},
        {"options": "exec"},
        {"name": "../x"},
        {"keep": 0},
        {"size": 0},
        {"auto": 1},
        {"protocol": "ftp"},
        SMB | {"share": "192.168.1.10:/volume1/backup"},
        SMB | {"user": "x,vers=1.0"},
        SMB | {"password": None},
        SMB | {"options": "nolock"},
    ):
        with pytest.raises(InvalidRequestError):
            store.store(ARGS | change, [backup])
    with pytest.raises(InvalidRequestError, match="Backup fehlt"):
        store.store(ARGS, [])
    assert fake.calls == []
