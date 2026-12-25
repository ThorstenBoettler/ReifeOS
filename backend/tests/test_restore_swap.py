# SPDX-License-Identifier: GPL-3.0-only
"""Putting a checked backup in place of the data, and going back (0.17.0)."""

import json
import os
import sqlite3
from pathlib import Path

import pytest

from reifeos import backup_plan
from reifeos.backup_plan import Plan
from reifeos.cli import main
from reifeos.db import auth, program_runs, programs, settings, timelapses
from reifeos.db.programs import Phase
from reifeos.logsetup import language
from reifeos.restore import swap as swap_module
from reifeos.restore.archive import RestoreError
from reifeos.restore.folder import RestoreFolder
from reifeos.restore.status import RESTORE_REPORTED_KEY
from reifeos.restore.swap import swap, undo
from restoretest import (
    CREDENTIALS,
    MADE_AT,
    add_timelapse,
    fill,
    make_database,
    open_database,
    whose,
)

JOB = 1_798_300_000
OWN_CREDENTIALS = json.dumps({"format": 1, "channels": {}})


@pytest.fixture
def folder(tmp_path: Path) -> RestoreFolder:
    """A Pi with the data of Berta and a backup of Anna's that is ready."""
    folder = RestoreFolder(tmp_path / "data")
    make_database(folder.database, "Berta")
    folder.credentials.write_text(OWN_CREDENTIALS, encoding="utf-8")
    make_database(folder.ready / "reifeos.sqlite3", "Anna")
    (folder.ready / "credentials.json").write_text(CREDENTIALS, encoding="utf-8")
    return folder


def rows(database: Path, sql: str) -> list[tuple[object, ...]]:
    conn = open_database(database)
    try:
        return [tuple(row) for row in conn.execute(sql)]
    finally:
        conn.close()


def test_the_backup_takes_the_place_and_goes_again(folder: RestoreFolder) -> None:
    swap(folder, JOB)
    assert whose(folder.database) == "Anna"
    assert folder.credentials.read_text("utf-8") == CREDENTIALS
    assert not folder.ready.exists()

    assert undo(folder, JOB)
    assert whose(folder.database) == "Berta"
    assert folder.credentials.read_text("utf-8") == OWN_CREDENTIALS
    assert not folder.before.exists()
    assert not undo(folder, JOB)  # nothing left to bring back


@pytest.mark.parametrize("action", ["swap", "undo"])
def test_the_command_writes_its_log_in_the_system_language(
    folder: RestoreFolder, action: str
) -> None:
    if action == "undo":
        swap(folder, JOB)
    conn = open_database(folder.database)
    settings.save(conn, {"system": {"language": "en"}})
    conn.close()
    config = folder.data_dir / "reifeos.toml"
    config.write_text(f'data_dir = "{folder.data_dir}"\n', encoding="utf-8")

    command = ["--config", str(config), "restore", action, "--job", str(JOB)]
    assert main(command) == 0
    assert language() == "en"
    assert whose(folder.database) == ("Anna" if action == "swap" else "Berta")
    # looking up the language leaves nothing beside the database that takes the place
    assert not list(folder.data_dir.glob("*-wal"))


def test_a_backup_without_access_data_leaves_those_on_the_pi(folder: RestoreFolder) -> None:
    (folder.ready / "credentials.json").unlink()
    swap(folder, JOB)
    assert folder.credentials.read_text("utf-8") == OWN_CREDENTIALS


def test_going_back_to_no_access_data(folder: RestoreFolder) -> None:
    folder.credentials.unlink()
    swap(folder, JOB)
    assert folder.credentials.is_file()
    undo(folder, JOB)
    assert not folder.credentials.exists()


def test_nobody_stays_logged_in(folder: RestoreFolder) -> None:
    swap(folder, JOB)
    assert rows(folder.database, "SELECT * FROM sessions") == []
    undo(folder, JOB)  # there, everyone still is
    assert len(rows(folder.database, "SELECT * FROM sessions")) == 1


def test_what_was_not_yet_in_the_database_file_itself(folder: RestoreFolder) -> None:
    """After a power cut the last changes are in the ``-wal`` file beside it."""
    writer = open_database(folder.database)
    writer.execute("PRAGMA wal_autocheckpoint = 0")
    settings.save(writer, {"last": "change"})
    copy = folder.data_dir / "copy"
    copy.mkdir()
    for suffix in ("", "-wal"):
        name = f"reifeos.sqlite3{suffix}"
        (copy / name).write_bytes((folder.data_dir / name).read_bytes())
    writer.close()
    for suffix in ("", "-wal"):
        (copy / f"reifeos.sqlite3{suffix}").replace(folder.data_dir / f"reifeos.sqlite3{suffix}")

    swap(folder, JOB)
    assert rows(folder.database, "SELECT * FROM settings WHERE key = 'last'") == []
    undo(folder, JOB)
    assert len(rows(folder.database, "SELECT * FROM settings WHERE key = 'last'")) == 1


# --- what stays from the Pi --------------------------------------------------------------


def test_the_timelapses_are_those_whose_pictures_are_there(folder: RestoreFolder) -> None:
    then = open_database(folder.ready / "reifeos.sqlite3")
    add_timelapse(then, "Deleted since", 3)
    timelapses.end(then, 1)
    then.close()
    now = open_database(folder.database)
    for name, pictures in (("Deleted", 1), ("Salami", 2), ("Ham", 5), ("Deleted too", 1)):
        timelapses.end(now, add_timelapse(now, name, pictures))
    timelapses.delete(now, 1)
    timelapses.delete(now, 4)
    now.close()

    swap(folder, JOB)
    conn = open_database(folder.database)
    assert [(t.id, t.name) for t in timelapses.all_timelapses(conn)] == [(3, "Ham"), (2, "Salami")]
    assert len(timelapses.pictures(conn, 3)) == 5
    assert timelapses.start(conn, "New") == 5  # browsers keep the pictures of number 4
    conn.close()
    assert whose(folder.database) == "Anna"


def _run(conn: sqlite3.Connection, name: str) -> int:
    program = programs.get(conn, programs.create(conn, name, [Phase(24, 1, 20.0, 90.0)]))
    assert program is not None
    return program_runs.start(conn, program, ts=MADE_AT)


@pytest.mark.parametrize("pictures", [0, 4])
def test_a_timelapse_of_a_program_the_backup_does_not_know(
    folder: RestoreFolder, pictures: int
) -> None:
    then = open_database(folder.ready / "reifeos.sqlite3")
    _run(then, "Ham")  # has the same number
    then.close()
    now = open_database(folder.database)
    add_timelapse(now, "Salami", pictures, _run(now, "Salami"))
    now.close()

    swap(folder, JOB)
    conn = open_database(folder.database)
    found = timelapses.all_timelapses(conn)
    conn.close()
    if pictures:  # it can be watched, but it does not go on with a program of others
        assert found[0].run_id is None and found[0].ended_at is not None
    else:
        assert found == []


def test_a_timelapse_goes_on_with_its_program(folder: RestoreFolder) -> None:
    for database in (folder.ready / "reifeos.sqlite3", folder.database):
        conn = open_database(database)
        run = _run(conn, "Salami")
        if database == folder.database:
            add_timelapse(conn, "Salami", 4, run)
        conn.close()
    swap(folder, JOB)
    conn = open_database(folder.database)
    recording = timelapses.recording(conn)
    conn.close()
    assert recording is not None and recording.run_id == 1


def test_updates_are_not_announced_again_and_the_plan_starts_anew(folder: RestoreFolder) -> None:
    then = open_database(folder.ready / "reifeos.sqlite3")
    settings.save(then, {"update_announced": "0.11.0", "update_reported": 1})
    backup_plan.save(then, Plan(days=7, at="03:00", next_at=MADE_AT))
    then.close()
    now = open_database(folder.database)
    settings.save(now, {"update_announced": "0.17.0"})
    now.close()

    swap(folder, JOB)
    conn = open_database(folder.database)
    assert settings.get(conn, "update_announced") == "0.17.0"
    assert settings.get(conn, "update_reported") is None
    assert backup_plan.load(conn) == Plan()
    conn.close()


def test_a_broken_database_can_be_replaced(folder: RestoreFolder) -> None:
    """The reason to put back a backup may be that the one on the Pi is broken."""
    broken = b"broken" * 5000
    folder.database.write_bytes(broken)
    swap(folder, JOB)
    assert whose(folder.database) == "Anna"
    undo(folder, JOB)
    assert folder.database.read_bytes() == broken


# --- when it goes wrong ------------------------------------------------------------------


def test_without_a_backup_that_is_ready(folder: RestoreFolder) -> None:
    (folder.ready / "reifeos.sqlite3").unlink()
    with pytest.raises(RestoreError, match="kein geprüftes Backup"):
        swap(folder, JOB)
    assert not undo(folder, JOB)
    assert whose(folder.database) == "Berta"


def test_an_error_before_the_change(folder: RestoreFolder, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(source: object, target: object) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", full)
        with pytest.raises(RestoreError, match="No space left"):
            swap(folder, JOB)
    assert not undo(folder, JOB)
    assert whose(folder.database) == "Berta"


def test_an_error_after_the_change(folder: RestoreFolder, monkeypatch: pytest.MonkeyPatch) -> None:
    real = swap_module._sync
    calls = []

    def fails_second(directory: Path) -> None:
        calls.append(directory)
        if len(calls) == 2:
            raise OSError(5, "Input/output error")
        real(directory)

    with monkeypatch.context() as patch:
        patch.setattr(swap_module, "_sync", fails_second)
        with pytest.raises(RestoreError, match="Input/output error"):
            swap(folder, JOB)
    assert undo(folder, JOB)
    assert whose(folder.database) == "Berta"
    assert folder.credentials.read_text("utf-8") == OWN_CREDENTIALS


def test_going_back_when_the_change_got_no_further_than_the_copies(folder: RestoreFolder) -> None:
    swap_module._keep_before(folder, JOB)
    assert undo(folder, JOB)
    assert whose(folder.database) == "Berta"


def test_a_job_never_brings_back_what_an_earlier_one_replaced(folder: RestoreFolder) -> None:
    """It fails before its swap: what lies there is from weeks ago."""
    swap(folder, JOB)
    conn = open_database(folder.database)
    settings.save(conn, {"since": "weeks"})
    conn.close()
    assert not undo(folder, JOB + 1)
    assert whose(folder.database) == "Anna"
    assert folder.before.exists()


def test_a_person_goes_back(folder: RestoreFolder) -> None:
    swap(folder, JOB)
    assert undo(folder)
    assert whose(folder.database) == "Berta"
    conn = open_database(folder.database)
    # so the service does not report the restore once more, in the wrong database
    assert settings.get(conn, RESTORE_REPORTED_KEY) == JOB
    assert auth.count_sessions(conn) == 1
    conn.close()


def test_the_second_backup_keeps_only_what_was_before_it(folder: RestoreFolder) -> None:
    swap(folder, JOB)
    conn = open_database(folder.ready / "reifeos.sqlite3")
    fill(conn, "Clara")
    conn.close()
    swap(folder, JOB + 1)
    assert whose(folder.database) == "Clara"
    undo(folder)
    assert whose(folder.database) == "Anna"
