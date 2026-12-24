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
    (share / "ReifeOS_2026-12-20-010000.tar.gz").write_bytes(b"old")
    (share / "ReifeOS_2026-12-21-010000.tar.gz").write_bytes(b"newer")
    (share / "Anderer_2026-01-01-010000.tar.gz").write_bytes(b"not ours")
    (share / "ReifeOS-notes.txt").write_bytes(b"not a backup")
    result = store.store(ARGS, [backup]).result
    assert result == {
        "file": "ReifeOS_2026-12-22-130509.tar.gz",
        "bytes": 2_100_000,
        "removed": ["ReifeOS_2026-12-20-010000.tar.gz"],
    }
    stored = share / "ReifeOS_2026-12-22-130509.tar.gz"
    assert stored.read_bytes() == b"backup " * 300_000
    assert stat.S_IMODE(stored.stat().st_mode) == 0o640
    assert sorted(p.name for p in share.iterdir()) == [
        "Anderer_2026-01-01-010000.tar.gz",
        "ReifeOS-notes.txt",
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


@pytest.mark.parametrize(
    ("stderr", "message"),
    [
        ("mount.nfs: access denied by server while mounting x:/y", "verweigert den Zugriff"),
        ("mount.nfs: mounting x:/y failed, reason given by server: No such file or directory",
         "gibt es auf dem NAS so nicht"),
        ("mount.nfs: Connection timed out", "antwortet nicht"),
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
    (share / "ReifeOS_2026-12-20-010000.tar.gz").write_bytes(b"old")
    result = store.store(ARGS | SMB | {"keep": 1}, [backup]).result
    assert result["removed"] == ["ReifeOS_2026-12-20-010000.tar.gz"]
    assert [p.name for p in share.iterdir()] == ["ReifeOS_2026-12-22-130509.tar.gz"]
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
