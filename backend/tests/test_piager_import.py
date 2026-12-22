# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import shutil
import sqlite3
from pathlib import Path

import pytest

from reifeos import backup
from reifeos.cli import EXIT_FAILURE, main
from reifeos.db import Database, calibrations, history, program_runs, programs, settings
from reifeos.db.programs import Phase
from reifeos.hardware.mcp3204 import PROBE_TYPES, probe_setup
from reifeos.piager_import import PiAgerImportError, import_piager

SAMPLE = Path(__file__).parent / "data" / "pi-ager-9caf293.sqlite3"


@pytest.fixture
def piager(tmp_path: Path) -> Path:
    """A copy of Pi-Ager's sample database with some recorded history added."""
    path = tmp_path / "pi-ager-kopie.sqlite3"
    shutil.copy(SAMPLE, path)
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO all_sensors (tempint, humint, tempext, humext, ntc1, ntc4, last_change) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (14.1, 82.0, 21.0, 50.0, 12.5, None, 1_700_000_000),
                (14.3, 81.5, 21.1, 50.2, 12.6, 0.4, 1_700_000_060),
                (None, None, 21.2, 50.1, None, None, 1_700_000_120),
            ],
        )
        conn.executemany(
            "INSERT INTO all_scales (scale1, scale2, last_change) VALUES (?, ?, ?)",
            [(1520.5, None, 1_700_000_030), (1519.9, 2210.0, 1_700_000_180)],
        )
        conn.executemany(
            "INSERT INTO cooling_compressor_status (value, last_change, key) VALUES (?, ?, 'x')",
            [(1.0, 1_700_000_010), (0.0, 1_700_000_500)],
        )
        conn.execute(
            "INSERT INTO light_status (value, last_change, key) VALUES (1.0, 1700000020, 'x')"
        )
        # newer config rows win, as in Pi-Ager
        conn.executemany(
            "INSERT INTO config (key, value, last_change) VALUES (?, ?, 1)",
            [("meat1_sensortype", 3.0), ("meat4_sensortype", 18.0), ("setpoint_temperature", 14.0)],
        )
    conn.close()
    return path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def piager_rows(path: Path, sql: str) -> list[sqlite3.Row]:
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql).fetchall()
    conn.close()
    return rows


async def test_programs_match_pi_ager(db: Database, piager: Path) -> None:
    """Fertig-wenn of step 1.6 (sample check): every aging table arrives unchanged."""
    report = await db.write(lambda c: import_piager(c, piager))
    assert report.programs == {"dryaging1": 8, "Salami": 28, "dryaging2": 6, "SalamiM": 8}

    stored = {p.name: p for p in await db.read(programs.list_all)}
    for name in report.programs:
        expected = [
            Phase(
                duration_hours=row["hours"],
                mode=row["modus"],
                temperature=row["setpoint_temperature"],
                humidity=row["setpoint_humidity"],
                circulation_duration_s=row["circulation_air_duration"],
                circulation_period_s=row["circulation_air_period"],
                exhaust_duration_s=row["exhaust_air_duration"],
                exhaust_period_s=row["exhaust_air_period"],
                comment=row["comment"] or "",
            )
            for row in piager_rows(piager, f'SELECT * FROM "agingtable_{name}" ORDER BY id')
        ]
        assert list(stored[name].phases) == expected
    # "keep previous value" phases stay empty instead of being filled in
    assert stored["dryaging1"].phases[1] == Phase(192, None, 4.0, 30.0, 2520, 1080, None, 6480, "")


async def test_scale_calibrations_match_pi_ager(db: Database, piager: Path) -> None:
    """Fertig-wenn of step 1.6 (sample check): both scale calibrations are identical."""
    await db.write(lambda c: import_piager(c, piager))
    stored = await db.read(calibrations.get_all)
    for number in (1, 2):
        expected = {
            row["key"]: row["value"]
            for row in piager_rows(piager, f"SELECT key, value FROM scale{number}_settings")
        }
        assert stored[f"scale_{number}"] == expected
    assert (stored["scale_1"]["referenceunit"], stored["scale_1"]["offset"]) == (0.1, 535.1)


async def test_meat_probe_types_become_calibrations(db: Database, piager: Path) -> None:
    report = await db.write(lambda c: import_piager(c, piager))
    stored = await db.read(calibrations.get_all)
    assert report.calibrations == ["climate", "scale_1", "scale_2", "meat_probe_1", "meat_probe_4"]
    assert stored["meat_probe_1"] == {
        "type_id": 3,
        "name": "iGrill2",
        "a": 0.0033562424,
        "b": 0.00025319218,
        "c": 2.7988397e-06,
        "rn": 99.61,
    }
    assert stored["meat_probe_4"] == {
        "type_id": 18,
        "name": "LEM-HO6P-AC",
        "mode": "AC",
        "ref_voltage": 1.651,
        "sensitivity": 82.9,
        "turns": 3,
        "n_average": 100,
    }
    assert "meat_probe_2" not in stored
    # the service reads them as Pi-Ager's types (step 2.8)
    setup = probe_setup(3, True, stored)
    assert setup.meat == (PROBE_TYPES[3], None, None) and setup.current == PROBE_TYPES[18]


async def test_settings_are_kept_unchanged_without_credentials(db: Database, piager: Path) -> None:
    report = await db.write(lambda c: import_piager(c, piager, ts=123))
    stored = await db.read(settings.get_all)
    config = stored["piager.config"]
    assert isinstance(config, dict)
    assert config["setpoint_temperature"] == 14.0  # newest row wins
    assert config["cooling_hysteresis"] == 1.6
    assert len(config) == 67
    assert stored["piager.config_defrost"] == {
        "active": 1,
        "temperature": 4.0,
        "cycle_hours": 6,
        "temp_limit": 8.0,
        "circulate_air": 1,
    }
    params = stored["piager.humidifier_params"]
    assert isinstance(params, list) and len(params) == 6
    meta = stored["piager.import"]
    assert isinstance(meta, dict)
    assert meta["pi_ager_version"] == "4.1.3 build 231026"
    assert meta["imported_at"] == 123
    salami = next(p for p in await db.read(programs.list_all) if p.name == "Salami")
    assert meta["program_ids"] == {"2": 1, "7": salami.id, "8": 3, "10": 4}
    assert not any("email" in key or "telegram" in key or "mqtt" in key for key in stored)
    assert any("Zugangsdaten nicht übernommen" in w for w in report.warnings)


async def test_history_is_imported(db: Database, piager: Path) -> None:
    report = await db.write(lambda c: import_piager(c, piager))
    assert (report.measurements, report.weights, report.relay_changes) == (3, 2, 3)

    rows = await db.read(lambda c: history.measurements(c, 0, 2**40))
    assert [(m.ts, m.temperature, m.weight_1) for m in rows] == [
        (1_700_000_000, 14.1, None),
        (1_700_000_030, None, 1520.5),
        (1_700_000_060, 14.3, None),
        (1_700_000_120, None, None),
        (1_700_000_180, None, 1519.9),
    ]
    # probe 4 is a current sensor in this copy (meat4_sensortype 18): ntc4 are amperes
    assert (rows[2].meat_4, rows[2].compressor_current) == (None, 0.4)
    assert rows[2].temperature_ext == 21.1

    changes = await db.read(lambda c: history.relay_changes(c, 0, 2**40))
    assert [(c.relay, c.state, c.reason) for c in changes] == [
        ("cooling", True, "pi-ager"),
        ("light", True, "pi-ager"),
        ("cooling", False, "pi-ager"),
    ]


def break_index(path: Path, table: str, index: str) -> None:
    """Make Pi-Ager's last_change index on ``table`` miss the row with the smallest id.

    Seen in a real copy (Pi-Ager 4.0.0): integrity_check reports "wrong # of entries in
    index all_sensors_index". Reproduced by building the index as a partial index and then
    declaring it a full one.
    """
    with sqlite3.connect(path) as conn:
        first = conn.execute(f"SELECT min(id) FROM {table}").fetchone()[0]
        conn.execute(f"DROP INDEX {index}")
        conn.execute(f"CREATE INDEX {index} ON {table} (last_change) WHERE id > {first}")
        conn.execute("PRAGMA writable_schema = ON")
        conn.execute(
            "UPDATE sqlite_schema SET sql = ? WHERE name = ?",
            (f"CREATE INDEX {index} ON {table} (last_change)", index),
        )
    conn.close()
    with sqlite3.connect(path) as conn:
        problems = conn.execute("PRAGMA integrity_check").fetchall()
    conn.close()
    assert (f"wrong # of entries in index {index}",) in problems


@pytest.mark.parametrize(
    ("table", "index"),
    [("all_sensors", "all_sensors_index"), ("all_scales", "all_scales_index")],
)
async def test_history_does_not_depend_on_pi_agers_indexes(
    db: Database, piager: Path, table: str, index: str
) -> None:
    break_index(piager, table, index)
    report = await db.write(lambda c: import_piager(c, piager))
    assert (report.measurements, report.weights) == (3, 2)
    rows = await db.read(lambda c: history.measurements(c, 0, 2**40))
    assert [m.ts for m in rows] == [
        1_700_000_000,
        1_700_000_030,
        1_700_000_060,
        1_700_000_120,
        1_700_000_180,
    ]


async def test_failed_import_changes_nothing(db: Database, piager: Path) -> None:
    await db.write(lambda c: import_piager(c, piager))
    salami = next(p for p in await db.read(programs.list_all) if p.name == "Salami")
    await db.write(lambda c: programs.update(c, salami.id, "Salami", [Phase(1)], "mein"))

    # second import with history must fail (history exists) and roll everything back
    with pytest.raises(PiAgerImportError, match="schon einen Verlauf"):
        await db.write(lambda c: import_piager(c, piager))
    unchanged = await db.read(lambda c: programs.get(c, salami.id))
    assert unchanged is not None and unchanged.phases == (Phase(1),)

    # without history it works and replaces programs by name instead of duplicating
    await db.write(lambda c: import_piager(c, piager, history=False))
    names = [p.name for p in await db.read(programs.list_all)]
    assert sorted(names) == ["Salami", "SalamiM", "dryaging1", "dryaging2"]
    replaced = await db.read(lambda c: programs.get(c, salami.id))
    assert replaced is not None and len(replaced.phases) == 28


async def test_phase_without_duration_is_skipped_with_warning(db: Database, piager: Path) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute('UPDATE "agingtable_Salami" SET hours = 0 WHERE id = 1')
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager))
    assert report.programs["Salami"] == 27
    assert any("'Salami', Phase 1" in w for w in report.warnings)


async def test_source_is_not_modified(db: Database, piager: Path) -> None:
    before = digest(piager)
    await db.write(lambda c: import_piager(c, piager))
    assert digest(piager) == before
    assert sorted(p.name for p in piager.parent.iterdir()) == [
        "pi-ager-kopie.sqlite3",
        "test.sqlite3",
        "test.sqlite3-shm",
        "test.sqlite3-wal",
    ]


@pytest.mark.parametrize("kind", ["missing", "not_sqlite", "other_db"])
async def test_unusable_sources_are_rejected(db: Database, tmp_path: Path, kind: str) -> None:
    path = tmp_path / "source.sqlite3"
    if kind == "not_sqlite":
        path.write_text("hello")
    elif kind == "other_db":
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TABLE something (x)")
        conn.close()
    with pytest.raises(PiAgerImportError):
        await db.write(lambda c: import_piager(c, path))


def test_cli_import(tmp_path: Path, piager: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path / "data"}"\n', encoding="utf-8")
    assert main(["--config", str(config), "import-piager", str(piager)]) == 0
    out = capsys.readouterr().out
    assert "Pi-Ager 4.1.3 build 231026 übernommen" in out
    assert "Salami (28 Phasen)" in out
    assert "3 Messwerte, 2 Gewichte, 3 Relaiswechsel" in out

    assert main(["--config", str(config), "import-piager", str(piager)]) == EXIT_FAILURE
    assert "nichts wurde geändert" in capsys.readouterr().err
    assert main(["--config", str(config), "import-piager", "--no-history", str(piager)]) == 0


def set_running_table(path: Path, table_id: int, period: int, hour: int) -> None:
    """Pi-Ager was running aging table ``table_id`` (0-based ``period``, 1-based ``hour``)."""
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO current_values (key, value, last_change) VALUES (?, ?, 1)",
            [
                ("status_agingtable", 1),
                ("agingtable_period", period),
                ("agingtable_period_hour", hour),
            ],
        )
        conn.execute(
            "INSERT INTO config (key, value, last_change) VALUES ('agingtable', ?, 1)", (table_id,)
        )
    conn.close()


async def test_a_running_aging_table_continues_where_it_was(db: Database, piager: Path) -> None:
    set_running_table(piager, 10, period=2, hour=30)  # SalamiM, phase 3 has 24 hours
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert report.program_run == "„SalamiM“, Phase 3 von 8, Stunde 24; ReifeOS setzt es dort fort"
    run = await db.read(program_runs.running)
    assert run is not None
    assert (run.program_name, run.phase, run.phase_elapsed_s) == ("SalamiM", 3, 23 * 3600.0)
    # a second import replaces it
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert any("„SalamiM“, das in ReifeOS lief, ist angehalten" in w for w in report.warnings)
    latest = await db.read(program_runs.latest)
    assert latest is not None and latest.id != run.id and latest.running


@pytest.mark.parametrize(("table_id", "period"), [(99, 0), (10, 8)])
async def test_an_aging_table_that_cannot_continue_is_reported(
    db: Database, piager: Path, table_id: int, period: int
) -> None:
    set_running_table(piager, table_id, period=period, hour=1)
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert report.program_run == ""
    assert any("bitte von Hand starten" in w for w in report.warnings)
    assert await db.read(program_runs.running) is None


async def test_no_running_aging_table_without_status(db: Database, piager: Path) -> None:
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert report.program_run == ""
    assert await db.read(program_runs.latest) is None


async def test_probe_4_stays_a_probe_without_a_current_sensor(db: Database, piager: Path) -> None:
    with sqlite3.connect(piager) as conn:
        conn.execute("UPDATE config SET value = 3 WHERE key = 'meat4_sensortype'")
    conn.close()
    await db.write(lambda c: import_piager(c, piager))
    rows = await db.read(lambda c: history.measurements(c, 0, 2**40))
    assert (rows[2].meat_4, rows[2].compressor_current) == (0.4, None)


@pytest.mark.parametrize(("name", "shown"), [("ATC_800BF3", "ATC_800BF3"), ("", "ATC_…")])
async def test_the_mithermometer_is_pointed_out(
    db: Database, piager: Path, name: str, shown: str
) -> None:
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert not any("MiThermometer" in w for w in report.warnings)
    with sqlite3.connect(piager) as conn:
        conn.execute("UPDATE config SET value = 14 WHERE key = 'secondsensortype'")
        conn.execute("UPDATE atc_device_name SET name = ? WHERE id = 1", (name,))
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert (
        f"Pi-Ager liest als zweiten Sensor das MiThermometer {shown} über Bluetooth. In ReifeOS "
        "dafür in der Konfiguration unter [hardware] external_sensor = true, external_sensor_type "
        f'= "mithermometer" und mithermometer = "{shown}" setzen'
    ) in report.warnings
    stored = await db.read(lambda c: settings.get(c, "piager.atc_device_name"))
    assert stored == {"name": name}


async def test_where_pi_ager_stored_its_backups(db: Database, piager: Path) -> None:
    """Step 3.5: the NFS share becomes the setting of the data backup."""
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert backup.BACKUP_KEY not in await db.read(settings.get_all)  # Pi-Ager's default: none
    with sqlite3.connect(piager) as conn:
        conn.execute("UPDATE config_nfs_backup SET nfsvol = '192.168.0.111:/srv/backup'")
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert backup.BACKUP_KEY in report.settings
    stored = await db.read(backup.load_settings)
    assert stored == backup.BackupSettings(
        share="192.168.0.111:/srv/backup",
        options="soft,nosuid,nodev",
        name="PiAgerBackup",
        keep=3,
    )
