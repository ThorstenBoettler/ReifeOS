# SPDX-License-Identifier: GPL-3.0-only
"""Mounting an SMB share without mount.cifs (0.10.0).

The kernel itself and a real server are not here: ``docs/test-am-pi.md`` has them.
"""

import errno
import os
import socket
from pathlib import Path

import pytest

from reifeos.helper import smb
from reifeos.helper.protocol import HelperError

TARGET = Path("/run/x")


def _refuse(code: int) -> smb.Mount:
    def mount(source: str, target: Path, flags: int, data: bytes) -> None:
        raise OSError(code, os.strerror(code))

    return mount


def test_mount_data() -> None:
    flags, data = smb.mount_data("10.0.0.5", "reifeos", "geheim", ["soft", "vers=3.0"])
    assert flags == smb.MS_NOSUID | smb.MS_NODEV | smb.MS_NOEXEC
    assert data == b"ip=10.0.0.5,user=reifeos,iocharset=utf8,soft,vers=3.0,pass=geheim"
    flags, data = smb.mount_data("fd00::1", "FIRMA\\eva", "", ["rw", "noatime", "nosuid"])
    assert flags == smb.ALWAYS | smb.MS_NOATIME
    assert data == b"ip=fd00::1,user=eva,domain=FIRMA,iocharset=utf8,pass="


def test_a_comma_in_the_password_does_not_start_an_option() -> None:
    _, data = smb.mount_data("10.0.0.5", "reifeos", "a,uid=0,", [])
    assert data.endswith(b",pass=a,,uid=0,,")


def test_too_many_options_are_refused_not_cut_off() -> None:
    with pytest.raises(HelperError, match="zu lang"):
        smb.mount_data("10.0.0.5", "reifeos", "geheim", ["soft"] * 1000)


def test_the_next_address_is_tried_only_if_one_does_not_answer() -> None:
    tried: list[bytes] = []

    def mount(source: str, target: Path, flags: int, data: bytes) -> None:
        tried.append(data.split(b",")[0])
        if b"fd00" in data:
            raise OSError(errno.EHOSTUNREACH, "No route to host")

    def find(host: str) -> list[str]:
        assert host == "nas.local"
        return ["fd00::1", "10.0.0.5"]

    smb.mount_share("//nas.local/b/c", TARGET, "eva", "x", [], mount=mount, find=find)
    assert tried == [b"ip=fd00::1", b"ip=10.0.0.5"]

    calls: list[str] = []

    def refuse(source: str, target: Path, flags: int, data: bytes) -> None:
        calls.append(source)
        raise OSError(errno.EACCES, "Permission denied")

    with pytest.raises(HelperError, match="lehnt die Anmeldung ab"):
        smb.mount_share("//nas.local/b", TARGET, "eva", "x", [], mount=refuse, find=find)
    assert calls == ["//nas.local/b"]  # a wrong password twice may lock the user out


@pytest.mark.parametrize(
    ("code", "message"),
    [
        (errno.EACCES, "Benutzer und Passwort"),
        (errno.EKEYEXPIRED, "abgelaufen"),
        (errno.ENOENT, "gibt es auf dem NAS so nicht"),
        (errno.EHOSTDOWN, "nicht auf SMB"),
        (errno.ETIMEDOUT, "antwortet nicht"),
        (errno.EOPNOTSUPP, "Anmeldeart"),
        (errno.EINVAL, "Mount-Optionen"),
        (errno.ENODEV, "Kernelmodul cifs"),
        (errno.EIO, "ließ sich nicht einhängen: Input/output error"),
    ],
)
def test_reasons(code: int, message: str) -> None:
    with pytest.raises(HelperError, match=message):
        smb.mount_share(
            "//nas/b", TARGET, "eva", "x", [], mount=_refuse(code), find=lambda host: ["10.0.0.5"]
        )


def test_resolve(monkeypatch: pytest.MonkeyPatch) -> None:
    found = ["fe80::1%wlan0", "10.0.0.5", "10.0.0.5"]
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *args, **kwargs: [(0, 0, 0, "", (a, 445)) for a in found]
    )
    assert smb.resolve("nas") == ["10.0.0.5"]

    def unknown(*args: object, **kwargs: object) -> None:
        raise socket.gaierror(-2, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)
    with pytest.raises(HelperError, match="„nas“ ist im Netz nicht zu finden"):
        smb.resolve("nas")
