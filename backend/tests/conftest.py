# SPDX-License-Identifier: GPL-3.0-only
import os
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
