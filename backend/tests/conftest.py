# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import os
import selectors
import shutil
import tempfile
import time
from collections.abc import AsyncIterator, Coroutine, Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from _typeshed import FileDescriptorLike

from reifeos import config
from reifeos.db import Database
from reifeos.logsetup import use_language
from reifeos.translate import use_uploaded


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Keep tests independent of the machine they run on.

    - no REIFEOS_* or systemd variables leak in from the developer's shell or CI,
    - an /etc/reifeos/reifeos.toml on the machine is never read,
    - a system language that a test before has set does not stay, nor do uploaded ones.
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
    use_language("de")
    use_uploaded({})
    yield


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    async with Database(tmp_path / "test.sqlite3") as database:
        yield database


@pytest.fixture
def berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The time zone of the Pi, for what counts in days."""
    with monkeypatch.context() as patch:
        patch.setenv("TZ", "Europe/Berlin")
        time.tzset()
        yield
    time.tzset()


@pytest.fixture
def socket_dir() -> Iterator[Path]:
    """A short directory for unix sockets.

    Socket paths are limited to 104 bytes on macOS (108 on Linux), and pytest's tmp_path
    under /var/folders/... on macOS is already longer than that.
    """
    path = Path(tempfile.mkdtemp(prefix="reifeos-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


class _VirtualSelector(selectors.BaseSelector):
    """Never waits: instead of sleeping until the next timer, it moves the clock there."""

    def __init__(self) -> None:
        self._real = selectors.DefaultSelector()
        self.loop: VirtualTimeLoop | None = None

    def register(
        self, fileobj: "FileDescriptorLike", events: int, data: Any = None
    ) -> selectors.SelectorKey:
        return self._real.register(fileobj, events, data)

    def unregister(self, fileobj: "FileDescriptorLike") -> selectors.SelectorKey:
        return self._real.unregister(fileobj)

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        ready = self._real.select(0)
        if ready:
            return ready
        if timeout is None:
            raise RuntimeError("nothing is scheduled and nothing can arrive: the test hangs")
        assert self.loop is not None
        self.loop.now += timeout
        return []

    def get_map(self) -> Mapping["FileDescriptorLike", selectors.SelectorKey]:
        return self._real.get_map()

    def close(self) -> None:
        self._real.close()


class VirtualTimeLoop(asyncio.SelectorEventLoop):
    """An event loop whose clock jumps to the next timer: timeouts take no real time."""

    def __init__(self) -> None:
        self.now = 0.0
        selector = _VirtualSelector()
        super().__init__(selector)
        selector.loop = self

    def time(self) -> float:
        return self.now


class VirtualTime:
    def run[T](self, coroutine: Coroutine[Any, Any, T]) -> T:
        """Run ``coroutine`` to its end in a loop with virtual time."""
        loop = VirtualTimeLoop()
        try:
            return loop.run_until_complete(coroutine)
        finally:
            left = asyncio.all_tasks(loop)  # e.g. a light timer: cancel as asyncio.run does
            for task in left:
                task.cancel()
            if left:
                loop.run_until_complete(asyncio.gather(*left, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.close()


@pytest.fixture
def virtual_time() -> VirtualTime:
    return VirtualTime()
