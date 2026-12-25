# SPDX-License-Identifier: GPL-3.0-only
"""Unpacking what a person picked as a backup (0.16.0)."""

import gzip
import io
import shutil
import tarfile
from collections import namedtuple
from pathlib import Path

import pytest

from reifeos.restore.archive import (
    DAMAGED,
    NO_BACKUP,
    NoSpaceError,
    RestoreError,
    unpack,
)
from restoretest import CONFIG, CREDENTIALS, MADE_AT, make_backup, make_database, whose


@pytest.fixture
def backup(tmp_path: Path) -> Path:
    return make_backup(tmp_path / "backup.tar.gz", make_database(tmp_path / "pi.db", "Anna"))


@pytest.fixture
def target(tmp_path: Path) -> Path:
    path = tmp_path / "ready"
    path.mkdir()
    return path


def test_a_backup(backup: Path, target: Path) -> None:
    manifest = unpack(backup, target)
    assert (manifest.version, manifest.host) == ("0.11.0", "schrank")
    assert manifest.created_at == MADE_AT
    assert sorted(path.name for path in target.iterdir()) == [
        "credentials.json",
        "manifest.json",
        "reifeos.sqlite3",
        "reifeos.toml",
    ]
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in target.iterdir())
    assert (target / "reifeos.toml").read_text("utf-8") == CONFIG
    assert (target / "credentials.json").read_text("utf-8") == CREDENTIALS
    assert whose(target / "reifeos.sqlite3") == "Anna"


def test_one_that_the_browser_unpacked(backup: Path, target: Path, tmp_path: Path) -> None:
    """Safari on a Mac makes ``backup.tar`` of ``backup.tar.gz`` while it loads it."""
    bare = tmp_path / "backup.tar"
    bare.write_bytes(gzip.decompress(backup.read_bytes()))
    assert unpack(bare, target).created_at == MADE_AT


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\x1f\x8b",
        b"PK\x03\x04 a zip file",
        b"%PDF-1.7\n" * 500,
        gzip.compress(b"no tar" * 99),
    ],
)
def test_something_else(content: bytes, target: Path, tmp_path: Path) -> None:
    file = tmp_path / "holiday.tar.gz"
    file.write_bytes(content)
    with pytest.raises(RestoreError, match=NO_BACKUP):
        unpack(file, target)


def test_a_backup_that_was_cut_off(backup: Path, target: Path) -> None:
    data = backup.read_bytes()
    backup.write_bytes(data[: len(data) // 2])
    with pytest.raises(RestoreError, match=DAMAGED):
        unpack(backup, target)


def test_a_bit_that_changed_on_the_way(backup: Path, target: Path) -> None:
    data = bytearray(backup.read_bytes())
    data[-6] ^= 1  # in the checksum at the end, so the unpacked data look fine
    backup.write_bytes(data)
    with pytest.raises(RestoreError, match=DAMAGED):
        unpack(backup, target)


def _archive(path: Path, *members: tuple[tarfile.TarInfo, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for info, data in members:
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return path


def test_an_archive_of_something_else(target: Path, tmp_path: Path) -> None:
    file = _archive(tmp_path / "x.tar.gz", (tarfile.TarInfo("photos/1.jpg"), b"jpeg"))
    with pytest.raises(RestoreError, match=NO_BACKUP):
        unpack(file, target)
    assert list(target.iterdir()) == []


@pytest.mark.parametrize("name", ["../../evil", "/etc/evil", "ready/../../evil"])
def test_nothing_in_it_chooses_a_path(name: str, target: Path, tmp_path: Path) -> None:
    file = _archive(tmp_path / "x.tar.gz", (tarfile.TarInfo(name), b"evil"))
    with pytest.raises(RestoreError):
        unpack(file, target)
    assert not list(tmp_path.rglob("evil"))


def test_a_link_instead_of_a_file(target: Path, tmp_path: Path) -> None:
    link = tarfile.TarInfo("reifeos.toml")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/shadow"
    with pytest.raises(RestoreError, match=NO_BACKUP):
        unpack(_archive(tmp_path / "x.tar.gz", (link, b"")), target)
    assert list(target.iterdir()) == []


def test_the_same_file_twice(target: Path, tmp_path: Path) -> None:
    twice = [(tarfile.TarInfo("reifeos.toml"), b"a"), (tarfile.TarInfo("reifeos.toml"), b"b")]
    with pytest.raises(RestoreError, match=NO_BACKUP):
        unpack(_archive(tmp_path / "x.tar.gz", *twice), target)


def test_a_small_file_that_is_huge(target: Path, tmp_path: Path) -> None:
    big = (tarfile.TarInfo("credentials.json"), bytes(1024 * 1024 + 1))
    with pytest.raises(RestoreError, match=NO_BACKUP):
        unpack(_archive(tmp_path / "x.tar.gz", big), target)
    assert list(target.iterdir()) == []


def test_a_format_of_the_future(target: Path, tmp_path: Path) -> None:
    file = make_backup(tmp_path / "b.tar.gz", make_database(tmp_path / "pi.db", "Anna"), format=2)
    with pytest.raises(RestoreError, match=r"Format, das diese Version nicht kennt \(2\)"):
        unpack(file, target)


def test_a_full_card(backup: Path, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(1, 1, 64 * 1024 * 1024))
    with pytest.raises(NoSpaceError, match=r"zu wenig Platz .* \(67,1 MB frei, "):
        unpack(backup, target)
