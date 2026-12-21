# SPDX-License-Identifier: GPL-3.0-only
import os
import shutil
import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from reifeos import config
from reifeos.db import Database


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Keep tests independent of the machine they run on.

    - no REIFEOS_* or systemd variables leak in from the developer's shell or CI,
    - an /etc/reifeos/reifeos.toml on the machine is never read.
    """
    for name in list(os.environ):
        if name.startswith("REIFEOS_") or name in {
            "NOTIFY_SOCKET",
            "WATCHDOG_USEC",
            "WATCHDOG_PID",
            "JOURNAL_STREAM",
        }:
            monkeypatch.delenv(name)
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", tmp_path / "missing" / "reifeos.toml")
    yield


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    async with Database(tmp_path / "test.sqlite3") as database:
        yield database


@pytest.fixture
def socket_dir() -> Iterator[Path]:
    """A short directory for unix sockets.

    Socket paths are limited to 104 bytes on macOS (108 on Linux), and pytest's tmp_path
    under /var/folders/... on macOS is already longer than that.
    """
    path = Path(tempfile.mkdtemp(prefix="reifeos-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)
