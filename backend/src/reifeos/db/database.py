# SPDX-License-Identifier: GPL-3.0-only
"""Access to the SQLite database.

Rules (they fix the "settings are sometimes not saved" problem of Pi-Ager):

* WAL mode with ``synchronous = NORMAL``: readers never block the writer, and a power
  cut can lose the last few commits but never corrupts the database.
* Exactly **one** writing connection, owned by one thread. All writes are queued
  there, so they never compete for the lock and never time out.
* Every write is a function that runs completely inside one transaction
  (``BEGIN IMMEDIATE`` ... ``COMMIT``). If it raises, everything it did is rolled back
  and the exception reaches the caller. Nothing is retried or swallowed silently.
* Reads use a second, read-only connection in its own thread and see a consistent
  snapshot for the duration of one read function.

The database functions themselves are plain synchronous functions that take a
``sqlite3.Connection`` (see the other modules of this package); this class runs them in
the right thread and awaits the result.
"""

import asyncio
import logging
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from pathlib import Path
from types import TracebackType
from typing import Self

from reifeos.db.migrate import migrate, schema_version

logger = logging.getLogger(__name__)

MIN_SQLITE_VERSION = (3, 37, 0)  # STRICT tables
BUSY_TIMEOUT_MS = 5000


class DatabaseClosedError(RuntimeError):
    """The database is not open."""


def connect(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open a connection with ReifeOS' settings (must be called in its owning thread)."""
    if sqlite3.sqlite_version_info < MIN_SQLITE_VERSION:
        raise RuntimeError(
            f"SQLite {sqlite3.sqlite_version} is too old, "
            f"at least {'.'.join(map(str, MIN_SQLITE_VERSION))} is required"
        )
    conn = sqlite3.connect(path, autocommit=True)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA foreign_keys = ON")
        if read_only:
            conn.execute("PRAGMA query_only = ON")
        else:
            mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if mode != "wal":
                raise RuntimeError(f"Could not switch {path} to WAL mode (got {mode!r})")
            conn.execute("PRAGMA synchronous = NORMAL")
    except BaseException:
        conn.close()
        raise
    return conn


async def _run[T](thread: ThreadPoolExecutor, func: Callable[[], T]) -> T:
    """``func()`` in ``thread``, with the caller's context variables (the language of the page
    that asks), as ``asyncio.to_thread`` has them."""
    return await asyncio.get_running_loop().run_in_executor(thread, copy_context().run, func)


class Database:
    """The ReifeOS database. Use as ``async with Database(path) as db: ...``."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._writer: ThreadPoolExecutor | None = None
        self._reader: ThreadPoolExecutor | None = None
        self._write_conn: sqlite3.Connection | None = None
        self._read_conn: sqlite3.Connection | None = None

    async def __aenter__(self) -> Self:
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    @property
    def is_open(self) -> bool:
        return self._write_conn is not None

    async def open(self) -> None:
        """Create the database if needed and bring the schema up to date."""
        if self.is_open:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="db-writer")
        self._reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="db-reader")
        loop = asyncio.get_running_loop()
        try:
            self._write_conn = await loop.run_in_executor(self._writer, self._open_writer)
            self._read_conn = await loop.run_in_executor(
                self._reader, lambda: connect(self.path, read_only=True)
            )
        except BaseException:
            await self.close()
            raise

    def _open_writer(self) -> sqlite3.Connection:
        conn = connect(self.path)
        try:
            applied = migrate(conn)
        except BaseException:
            conn.close()
            raise
        version = schema_version(conn)
        if applied:
            logger.info("Database %s migrated to schema version %d", self.path, version)
        else:
            logger.info("Database %s at schema version %d", self.path, version)
        return conn

    async def close(self) -> None:
        loop = asyncio.get_running_loop()
        for executor, conn in ((self._reader, self._read_conn), (self._writer, self._write_conn)):
            if executor is None:
                continue
            if conn is not None:
                await loop.run_in_executor(executor, conn.close)
            executor.shutdown(wait=True)
        self._writer = self._reader = None
        self._write_conn = self._read_conn = None

    async def write[T](self, func: Callable[[sqlite3.Connection], T]) -> T:
        """Run ``func(conn)`` in one write transaction and return its result.

        The transaction is committed when ``func`` returns and rolled back when it
        raises; the exception is passed on unchanged. If the awaiting task is
        cancelled, the transaction still finishes (completely or not at all).
        """
        if self._writer is None or self._write_conn is None:
            raise DatabaseClosedError("database is not open")
        conn = self._write_conn

        def transaction() -> T:
            conn.execute("BEGIN IMMEDIATE")
            try:
                result = func(conn)
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            return result

        return await _run(self._writer, transaction)

    async def read[T](self, func: Callable[[sqlite3.Connection], T]) -> T:
        """Run ``func(conn)`` on the read-only connection with a consistent snapshot."""
        if self._reader is None or self._read_conn is None:
            raise DatabaseClosedError("database is not open")
        conn = self._read_conn

        def snapshot() -> T:
            conn.execute("BEGIN")
            try:
                return func(conn)
            finally:
                conn.execute("ROLLBACK")

        return await _run(self._reader, snapshot)
