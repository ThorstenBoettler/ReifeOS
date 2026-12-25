# SPDX-License-Identifier: GPL-3.0-only
"""Putting a checked backup in place of the data, and going back (0.17.0).

Runs as the user of the service (``reifeos restore swap`` and ``undo``) while the service is
stopped: SQLite creates files beside the database, and if root owned them, the service could
no longer open it.

The new database takes the name of the old one in one step (a rename), the old one keeps a
second name in ``restore/before/``. So after a power cut at any moment there is a complete
database, the old or the new one.

Three things come from the database that goes:

* The timelapses. Their pictures are files on this SD card and not part of a backup, so the
  list that fits them is the one of the Pi, not the one of the backup.
* What has been announced and reported about updates, so that it is not told again.
* Nobody stays logged in: the sessions in the backup are old ones, some long ended.
"""

import contextlib
import logging
import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Final

from reifeos.backup_plan import PLAN_KEY
from reifeos.config import CREDENTIALS_FILENAME, DATABASE_FILENAME
from reifeos.db import settings
from reifeos.db.database import connect
from reifeos.restore.archive import RestoreError
from reifeos.restore.folder import DATABASE_FILES, RestoreFolder
from reifeos.restore.status import RESTORE_REPORTED_KEY
from reifeos.update.watch import ANNOUNCED_KEY, REPORTED_KEY

logger = logging.getLogger(__name__)

KEPT_SETTINGS: Final = (ANNOUNCED_KEY, REPORTED_KEY)
JOB_NAME: Final = "job"
"""A file in ``before/`` with the number of the job that filled it, written last: with it,
everything is there."""


def swap(folder: RestoreFolder, job: int) -> None:
    """Put the backup in ``folder.ready`` in place; :class:`RestoreError` if that fails, then
    :func:`undo` brings everything back. ``job`` is the number of the job that does it."""
    new = folder.ready / DATABASE_FILENAME
    if not new.is_file():
        raise RestoreError("Es liegt kein geprüftes Backup bereit.")
    try:
        _finish_writing(folder.database)
        _prepare(new, folder.database)
        _keep_before(folder, job)
        for suffix in DATABASE_FILES[1:]:
            _beside(folder.database, suffix).unlink(missing_ok=True)
        new.replace(folder.database)
        credentials = folder.ready / CREDENTIALS_FILENAME
        if credentials.is_file():
            credentials.replace(folder.credentials)
        _sync(folder.data_dir)
        shutil.rmtree(folder.ready, ignore_errors=True)
    except (OSError, sqlite3.Error) as exc:
        raise RestoreError(f"Die Dateien ließen sich nicht ersetzen: {exc}") from None


def undo(folder: RestoreFolder, job: int | None = None) -> bool:
    """Bring back what :func:`swap` replaced; returns whether there was anything.

    With ``job``, only what the swap of this job replaced: what an earlier one left is not
    the state from before. Without it, a person goes back to before the last backup.
    """
    before = folder.before / DATABASE_FILENAME
    replaced_by = _job(folder)
    if replaced_by is None or not before.is_file() or job not in (None, replaced_by):
        return False
    try:
        for suffix in DATABASE_FILES[1:]:
            _beside(folder.database, suffix).unlink(missing_ok=True)
        # does nothing if both are still the same file: then the swap got no further
        before.replace(folder.database)
        for suffix in DATABASE_FILES[1:]:
            kept = _beside(before, suffix)
            if kept.is_file():
                kept.replace(_beside(folder.database, suffix))
        credentials = folder.before / CREDENTIALS_FILENAME
        if credentials.is_file():
            credentials.replace(folder.credentials)
        else:  # there were none
            folder.credentials.unlink(missing_ok=True)
        _sync(folder.data_dir)
        shutil.rmtree(folder.before, ignore_errors=True)
        shutil.rmtree(folder.ready, ignore_errors=True)
    except OSError as exc:
        raise RestoreError(f"Der Stand von vorher ließ sich nicht zurückholen: {exc}") from None
    if job is None:
        _note_reported(folder.database, replaced_by)
    return True


def _note_reported(database: Path, job: int) -> None:
    """The restore a person takes back is over: the service does not report it any more."""
    try:
        conn = connect(database)
        try:
            settings.save(conn, {RESTORE_REPORTED_KEY: job})
        finally:
            conn.close()
    except (sqlite3.Error, RuntimeError) as exc:
        logger.warning("Could not note that the restore was taken back: %s", exc)


def _job(folder: RestoreFolder) -> int | None:
    """The job whose swap filled ``before/``; ``None`` if that is empty or not complete."""
    try:
        return int((folder.before / JOB_NAME).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def _beside(database: Path, suffix: str) -> Path:
    return database.with_name(database.name + suffix)


def _finish_writing(database: Path) -> None:
    """Get what is left in the ``-wal`` file into the database itself. A damaged database may
    refuse; it is kept as it is then, with that file."""
    try:
        conn = connect(database)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
    except (sqlite3.Error, RuntimeError) as exc:
        logger.warning("The database that goes is not in order: %s", exc)


def _keep_before(folder: RestoreFolder, job: int) -> None:
    """Give the database a second name in ``before/`` and copy the access data there."""
    shutil.rmtree(folder.before, ignore_errors=True)
    folder.before.mkdir(mode=0o700)
    for suffix in DATABASE_FILES:
        source = _beside(folder.database, suffix)
        if source.is_file():
            os.link(source, _beside(folder.before / DATABASE_FILENAME, suffix))
    if folder.credentials.is_file():
        shutil.copy2(folder.credentials, folder.before / CREDENTIALS_FILENAME)
    (folder.before / JOB_NAME).write_text(f"{job}\n", encoding="ascii")
    _sync(folder.before)


def _sync(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# --- inside the new database ------------------------------------------------------------------


def _prepare(new: Path, old: Path) -> None:
    """Take over from ``old`` what belongs to this Pi, and end every session."""
    conn = connect(new)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM sessions")
        # made for the time of the backup: planned anew from now on, otherwise a missed one
        # would be made up for at once and push out the oldest
        settings.delete(conn, PLAN_KEY)
        conn.execute("COMMIT")
        _take_over(conn, old)
    finally:
        conn.close()


def _take_over(conn: sqlite3.Connection, old: Path) -> None:
    if not old.is_file():
        return
    try:
        conn.execute("ATTACH DATABASE ? AS old", (str(old),))
        conn.execute("BEGIN IMMEDIATE")
        _settings(conn)
        _timelapses(conn)
        conn.execute("COMMIT")
    except sqlite3.Error as exc:
        # e.g. the reason for the backup: the database on the Pi is broken
        logger.warning("Nothing taken over from the database that goes: %s", exc)
        if conn.in_transaction:
            conn.execute("ROLLBACK")
    finally:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("DETACH DATABASE old")


def _settings(conn: sqlite3.Connection) -> None:
    for key in KEPT_SETTINGS:
        settings.delete(conn, key)
        conn.execute("INSERT INTO settings SELECT * FROM old.settings WHERE key = ?", (key,))


def _timelapses(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM timelapses")  # their pictures go with them
    conn.execute(
        "INSERT INTO timelapses (id, name, run_id, started_at, ended_at) "
        "SELECT t.id, t.name, same.id, t.started_at, "
        # it was to end with its program, which the backup does not know
        "CASE WHEN t.run_id IS NOT NULL AND same.id IS NULL "
        "THEN coalesce(t.ended_at, ?) ELSE t.ended_at END "
        "FROM old.timelapses t LEFT JOIN old.program_runs gone ON gone.id = t.run_id "
        "LEFT JOIN main.program_runs same ON same.id = gone.id "
        "AND same.started_at = gone.started_at AND same.program_name = gone.program_name",
        (int(time.time()),),
    )
    conn.execute("INSERT INTO timelapse_pictures SELECT * FROM old.timelapse_pictures")
    conn.execute(
        "DELETE FROM timelapses WHERE ended_at IS NOT NULL "
        "AND id NOT IN (SELECT timelapse_id FROM timelapse_pictures)"
    )
    # a new one never gets the number, and so the folder, of one that was there before
    highest = conn.execute(
        "SELECT max(seq) FROM (SELECT seq FROM main.sqlite_sequence WHERE name = 'timelapses' "
        "UNION ALL SELECT seq FROM old.sqlite_sequence WHERE name = 'timelapses')"
    ).fetchone()[0]
    if highest is not None:
        conn.execute("DELETE FROM main.sqlite_sequence WHERE name = 'timelapses'")
        conn.execute(
            "INSERT INTO main.sqlite_sequence (name, seq) VALUES ('timelapses', ?)", (highest,)
        )
