# SPDX-License-Identifier: GPL-3.0-only
"""The database around an update (step 5.2): ``reifeos database ...``."""

import sqlite3
from pathlib import Path

import pytest

from reifeos.cli import main
from reifeos.db.database import connect
from reifeos.db.migrate import load_migrations, migrate
from reifeos.update.database import DatabaseStepError, bring_up_to_date, put_back, save

LATEST = len(load_migrations())


def database(path: Path, *, version: int | None = None) -> Path:
    """A ReifeOS database with one setting, at ``version`` (default: the newest)."""
    conn = connect(path)
    try:
        migrate(conn, load_migrations()[:version] if version is not None else None)
        conn.execute("INSERT INTO settings (key, value, updated_at) VALUES ('a', '1', 0)")
    finally:
        conn.close()
    return path


def settings_of(path: Path) -> list[tuple[str, str]]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
    finally:
        conn.close()


def test_save_and_put_back(tmp_path: Path) -> None:
    db = database(tmp_path / "reifeos.sqlite3")
    saved = tmp_path / "update" / "before-0.8.1.sqlite3"
    assert save(db, saved) == LATEST
    assert not saved.with_name(saved.name + "-wal").exists()  # one file

    conn = connect(db)
    conn.execute("UPDATE settings SET value = '2'")
    conn.execute("INSERT INTO settings (key, value, updated_at) VALUES ('b', '3', 0)")
    # left behind like after a crash: the -wal of the new version must not survive
    wal = db.with_name(db.name + "-wal")
    assert wal.exists()
    assert put_back(db, saved) == LATEST
    conn.close()
    assert settings_of(db) == [("a", "1")]


def test_put_back_refuses_a_broken_copy(tmp_path: Path) -> None:
    db = database(tmp_path / "reifeos.sqlite3")
    broken = tmp_path / "broken.sqlite3"
    broken.write_bytes(b"not a database" * 100)
    with pytest.raises(DatabaseStepError, match="nicht zurückspielen"):
        put_back(db, broken)
    assert settings_of(db) == [("a", "1")]


def test_save_without_a_database(tmp_path: Path) -> None:
    with pytest.raises(DatabaseStepError, match="fehlt"):
        save(tmp_path / "missing.sqlite3", tmp_path / "copy.sqlite3")


def test_bring_up_to_date(tmp_path: Path) -> None:
    db = database(tmp_path / "reifeos.sqlite3", version=LATEST - 1)
    assert bring_up_to_date(db) == (LATEST - 1, LATEST)
    assert bring_up_to_date(db) == (LATEST, LATEST)


def test_a_newer_database_is_not_touched(tmp_path: Path) -> None:
    db = database(tmp_path / "reifeos.sqlite3")
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {LATEST + 1}")
    conn.close()
    with pytest.raises(DatabaseStepError, match="kennt nur"):
        bring_up_to_date(db)


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = tmp_path / "data"
    data.mkdir()
    database(data / "reifeos.sqlite3", version=LATEST - 1)
    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{data}"\n', encoding="utf-8")
    base = ["--config", str(config), "database"]
    saved = tmp_path / "saved.sqlite3"

    assert main([*base, "backup", str(saved)]) == 0
    assert f"Schema-Version {LATEST - 1}" in capsys.readouterr().out
    assert main([*base, "migrate"]) == 0
    assert f"Schema-Version {LATEST - 1} -> {LATEST}" in capsys.readouterr().out
    assert main([*base, "migrate"]) == 0
    assert "nichts zu tun" in capsys.readouterr().out
    assert main([*base, "restore", str(saved)]) == 0
    assert f"Schema-Version {LATEST - 1}" in capsys.readouterr().out
    assert main([*base, "restore", str(tmp_path / "missing.sqlite3")]) == 1
    assert "reifeos:" in capsys.readouterr().err
