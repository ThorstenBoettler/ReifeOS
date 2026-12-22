# SPDX-License-Identifier: GPL-3.0-only
import os
import socket
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from reifeos.systemd import notify, watchdog_interval


@pytest.fixture
def notify_socket(socket_dir: Path) -> Iterator[tuple[socket.socket, str]]:
    path = str(socket_dir / "notify")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(path)
        sock.settimeout(1)
        yield sock, path


def test_notify_sends_datagram(notify_socket: tuple[socket.socket, str]) -> None:
    sock, path = notify_socket
    assert notify("READY=1", {"NOTIFY_SOCKET": path})
    assert sock.recv(256) == b"READY=1"


@pytest.mark.skipif(sys.platform != "linux", reason="abstract sockets exist only on Linux")
def test_notify_abstract_socket() -> None:
    name = f"reifeos-test-{uuid.uuid4()}"
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind("\0" + name)
        sock.settimeout(1)
        assert notify("STOPPING=1", {"NOTIFY_SOCKET": "@" + name})
        assert sock.recv(256) == b"STOPPING=1"


def test_notify_without_systemd_is_noop() -> None:
    assert not notify("READY=1", {})


def test_notify_failure_is_logged_not_raised(
    socket_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert not notify("READY=1", {"NOTIFY_SOCKET": str(socket_dir / "gone")})
    assert "sd_notify(READY=1) failed" in caplog.text


def test_notify_never_blocks_when_nobody_reads(
    notify_socket: tuple[socket.socket, str], caplog: pytest.LogCaptureFixture
) -> None:
    _, path = notify_socket
    # the receiver's queue fills up (a few to some hundred datagrams), then each message
    # is dropped right away instead of waiting
    results = [notify("WATCHDOG=1", {"NOTIFY_SOCKET": path}) for _ in range(5000)]
    assert results[0]
    assert not results[-1]
    assert "sd_notify(WATCHDOG=1) failed" in caplog.text


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, None),
        ({"WATCHDOG_USEC": "30000000"}, 15.0),
        ({"WATCHDOG_USEC": "30000000", "WATCHDOG_PID": str(os.getpid())}, 15.0),
        ({"WATCHDOG_USEC": "30000000", "WATCHDOG_PID": "1"}, None),
        ({"WATCHDOG_USEC": "0"}, None),
        ({"WATCHDOG_USEC": "soon"}, None),
    ],
)
def test_watchdog_interval(env: dict[str, str], expected: float | None) -> None:
    assert watchdog_interval(env) == expected
