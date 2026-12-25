# SPDX-License-Identifier: GPL-3.0-only
"""Checking an unpacked backup before anything is stopped (0.16.0)."""

import sqlite3
from pathlib import Path

import pytest

from reifeos.control import operation
from reifeos.db import program_runs, programs, settings
from reifeos.db.migrate import load_migrations, schema_version
from reifeos.db.programs import Phase
from reifeos.restore.archive import DAMAGED, RestoreError, unpack
from reifeos.restore.staged import Contents, check
from restoretest import CONFIG, MADE_AT, fill, make_backup, open_database, whose


class Pi:
    """The folder the service unpacks into, and the configuration it runs with."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.ready = tmp_path / "ready"
        self.ready.mkdir()
        self.config = tmp_path / "reifeos.toml"
        self.config.write_text(CONFIG, encoding="utf-8")
        self.database = tmp_path / "backup.sqlite3"

    def check(self, **changes: object) -> Contents:
        backup = make_backup(self.tmp / "b.tar.gz", self.database, **changes)  # type: ignore[arg-type]
        manifest = unpack(backup, self.ready)
        return check(self.ready, manifest, "0.16.0", self.config)


@pytest.fixture
def pi(tmp_path: Path) -> Pi:
    pi = Pi(tmp_path)
    conn = open_database(pi.database)
    fill(conn, "Anna")
    conn.close()
    return pi


def test_what_is_in_it(pi: Pi) -> None:
    conn = open_database(pi.database)
    fill(conn, "Berta", MADE_AT)
    program = programs.create(conn, "Salami", [Phase(24, 1, 20.0, 90.0), Phase(48)])
    found = programs.get(conn, program)
    assert found is not None
    program_runs.start(conn, found, 2)
    conn.execute("UPDATE program_runs SET phase = 2")
    conn.close()

    assert pi.check() == Contents(
        users=("Anna", "Berta"),
        measured_from=MADE_AT - 60,
        measured_to=MADE_AT,
        control=True,
        program="Salami",
        program_phase=2,
        program_phases=2,
        credentials=True,
        config="same",
        config_changes=(),
    )
    # one file, ready to take the place of the other
    assert not list(pi.ready.glob("*-wal")) and not list(pi.ready.glob("*-shm"))


def test_a_new_pi_that_was_stopped(pi: Pi) -> None:
    conn = open_database(pi.database)
    operation.stop(conn)
    conn.execute("DELETE FROM measurements")
    conn.close()
    contents = pi.check(config=None, credentials=None)
    assert not contents.control
    assert (contents.measured_from, contents.measured_to) == (None, None)
    assert contents.program is None
    assert not contents.credentials
    assert contents.config == "missing"


def test_an_older_database_is_brought_up_to_date(pi: Pi) -> None:
    """Migration 8 made the one password of before the user admin."""
    pi.database.unlink()
    conn = sqlite3.connect(pi.database, autocommit=True)
    for migration in load_migrations()[:7]:
        conn.executescript(f"BEGIN; {migration.sql}; PRAGMA user_version={migration.version}; END")
    conn.execute(
        "INSERT INTO credentials (id, password_hash, changed_at) VALUES (1, '$argon2id$x', 1)"
    )
    settings.save(conn, {"whose": "Anna"})
    conn.close()
    assert pi.check().users == ("admin",)
    staged = open_database(pi.ready / "reifeos.sqlite3")
    assert schema_version(staged) == load_migrations()[-1].version
    assert settings.get(staged, "whose") == "Anna"
    staged.close()


def test_a_backup_of_a_newer_version(pi: Pi) -> None:
    newest = load_migrations()[-1].version
    with pytest.raises(RestoreError) as caught:
        pi.check(schema=newest + 1, reifeos="0.20.0")
    assert str(caught.value) == (
        "Dieses Backup ist von ReifeOS 0.20.0, hier läuft 0.16.0. Bitte zuerst ReifeOS "
        "aktualisieren."
    )


def test_the_database_counts_not_what_the_manifest_says(pi: Pi) -> None:
    conn = sqlite3.connect(pi.database)
    conn.execute("PRAGMA user_version = 999")
    conn.close()
    with pytest.raises(RestoreError, match="Bitte zuerst ReifeOS aktualisieren"):
        pi.check(schema=1)


def test_nobody_could_log_in(pi: Pi) -> None:
    conn = open_database(pi.database)
    conn.execute("DELETE FROM users")
    conn.close()
    with pytest.raises(RestoreError, match="keinen Benutzer"):
        pi.check()


def test_a_damaged_database(pi: Pi) -> None:
    unpack(make_backup(pi.tmp / "b.tar.gz", pi.database), pi.ready)
    database = pi.ready / "reifeos.sqlite3"
    data = bytearray(database.read_bytes())
    data[4096:20000] = bytes(20000 - 4096)
    database.write_bytes(data)
    manifest = unpack(pi.tmp / "b.tar.gz", _new(pi.tmp / "other"))
    with pytest.raises(RestoreError, match=DAMAGED):
        check(pi.ready, manifest, "0.16.0", pi.config)


def test_a_database_that_is_none(pi: Pi) -> None:
    manifest = unpack(make_backup(pi.tmp / "b.tar.gz", pi.database), pi.ready)
    (pi.ready / "reifeos.sqlite3").write_bytes(b"hello" * 5000)
    with pytest.raises(RestoreError, match=DAMAGED):
        check(pi.ready, manifest, "0.16.0", pi.config)


def _new(path: Path) -> Path:
    path.mkdir()
    return path


def test_access_data_that_cannot_be_used_are_left_out(pi: Pi) -> None:
    assert not pi.check(credentials="{broken").credentials
    assert not (pi.ready / "credentials.json").exists()  # so the ones on the Pi stay
    assert whose(pi.ready / "reifeos.sqlite3") == "Anna"


def test_another_configuration(pi: Pi) -> None:
    contents = pi.check(config=CONFIG.replace("scales = 1", "scales = 2") + "[api]\nport = 81\n")
    assert contents.config == "different"
    assert set(contents.config_changes) == {"hardware.scales", "api.port"}


@pytest.mark.parametrize(
    "config",
    [
        "not toml",
        "[hardware]\nwarp_drive = true\n",
        'data_dir = "/etc"\n',
        '[update]\nrepository = "someone/else"\n',
    ],
)
def test_a_configuration_that_cannot_be_used(pi: Pi, config: str) -> None:
    """Not valid, or it would move the data or load updates, as root, from elsewhere."""
    contents = pi.check(config=config)
    assert contents.config == "unusable"
    assert contents.config_changes == ()
