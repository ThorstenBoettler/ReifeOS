# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import os
import signal
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from reifeos.config import Settings
from reifeos.control import ClimateSettings, CompressorCheckSettings, Mode, TimerSettings
from reifeos.control import settings as control_settings
from reifeos.db import Database, history, settings
from reifeos.db._common import JsonValue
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


async def test_without_climate_settings_the_control_stays_off(tmp_path: Path) -> None:
    stop = asyncio.Event()
    stop.set()
    await run(Settings(data_dir=tmp_path), stop)
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        events = await db.read(history.events)
    inactive = [e for e in events if e.kind == "control_inactive"]
    assert len(inactive) == 1
    assert inactive[0].severity == "warning"
    assert "import-piager" in inactive[0].message


async def test_stored_climate_settings_are_used(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        climate = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=12.5)
        await db.write(lambda conn: control_settings.save_climate(conn, climate))
    stop = asyncio.Event()
    stop.set()
    caplog.set_level("INFO", logger="reifeos.service")
    await run(Settings(data_dir=tmp_path), stop)
    assert "Climate control: mode 0, 12.5 °C, 80 % (settings from ReifeOS)" in caplog.text
    assert "No timers" in caplog.text and "no timer settings" in caplog.text

    caplog.clear()
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        await db.write(lambda conn: control_settings.save_timers(conn, TimerSettings()))
    await run(Settings(data_dir=tmp_path), stop)
    assert "Climate control" in caplog.text and "No timers" not in caplog.text


async def test_defrost_and_compressor_check_problems_are_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        climate = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=4.0)
        await db.write(lambda conn: control_settings.save_climate(conn, climate))
        broken: dict[str, JsonValue] = {
            "defrost": {"cycle_hours": 0},
            "compressor_check": {"repeat_min": 0},
        }
        await db.write(lambda conn: settings.save(conn, broken))
    stop = asyncio.Event()
    stop.set()
    caplog.set_level("INFO", logger="reifeos.service")
    await run(Settings(data_dir=tmp_path), stop)
    assert "No defrosting" in caplog.text and "cycle_hours" in caplog.text
    assert "The compressor is not checked" in caplog.text and "repeat_min" in caplog.text

    caplog.clear()
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        check = CompressorCheckSettings()
        await db.write(lambda conn: control_settings.save_compressor_check(conn, check))
    await run(Settings(data_dir=tmp_path), stop)
    assert "No current sensor configured" in caplog.text
