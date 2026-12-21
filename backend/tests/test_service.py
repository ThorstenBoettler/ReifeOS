# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import os
import signal
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from reifeos.config import Settings
from reifeos.service import run


@pytest.fixture
def notify_socket(socket_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[socket.socket]:
    path = str(socket_dir / "notify")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(path)
        sock.setblocking(False)
        monkeypatch.setenv("NOTIFY_SOCKET", path)
        yield sock


async def receive(sock: socket.socket) -> str:
    loop = asyncio.get_running_loop()
    data = await asyncio.wait_for(loop.sock_recv(sock, 256), timeout=2)
    return data.decode()


async def test_run_notifies_systemd_and_stops(
    tmp_path: Path, notify_socket: socket.socket, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WATCHDOG_USEC", "20000")  # ping every 10 ms
    settings = Settings(data_dir=tmp_path / "data")
    stop = asyncio.Event()
    service = asyncio.create_task(run(settings, stop))

    assert (await receive(notify_socket)).startswith("READY=1")
    assert await receive(notify_socket) == "WATCHDOG=1"
    assert await receive(notify_socket) == "WATCHDOG=1"
    assert (tmp_path / "data").is_dir()

    stop.set()
    await asyncio.wait_for(service, timeout=2)
    messages = []
    while True:
        message = await receive(notify_socket)
        messages.append(message)
        if message == "STOPPING=1":
            break
    assert set(messages) <= {"WATCHDOG=1", "STOPPING=1"}


async def test_sigterm_stops_service(tmp_path: Path, notify_socket: socket.socket) -> None:
    service = asyncio.create_task(run(Settings(data_dir=tmp_path)))
    assert (await receive(notify_socket)).startswith("READY=1")
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(service, timeout=2)


async def test_signal_handlers_are_removed_after_stop(tmp_path: Path) -> None:
    stop = asyncio.Event()
    stop.set()
    await run(Settings(data_dir=tmp_path), stop)
    loop = asyncio.get_running_loop()
    assert not loop.remove_signal_handler(signal.SIGTERM)


async def test_service_fails_when_core_dies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """systemd must notice (exit code) when the core ends without being asked to."""

    async def broken_run(self: object, stop: asyncio.Event) -> None:
        raise ValueError("core broke")

    monkeypatch.setattr("reifeos.service.Core.run", broken_run)
    with pytest.raises(ValueError, match="core broke"):
        await asyncio.wait_for(run(Settings(data_dir=tmp_path)), timeout=2)


async def test_service_fails_when_core_returns_early(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def quitting_run(self: object, stop: asyncio.Event) -> None:
        return None

    monkeypatch.setattr("reifeos.service.Core.run", quitting_run)
    with pytest.raises(RuntimeError, match="unexpectedly"):
        await asyncio.wait_for(run(Settings(data_dir=tmp_path)), timeout=2)
