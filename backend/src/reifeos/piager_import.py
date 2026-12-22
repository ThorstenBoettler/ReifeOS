# SPDX-License-Identifier: GPL-3.0-only
"""Import from a copy of a Pi-Ager database (``/var/www/config/pi-ager.sqlite3``).

Reads the schema of Pi-Ager 4.1.3 (https://github.com/Tronje-the-Falconer/Pi-Ager,
commit 9caf293). The copy is opened read-only and never changed.

What is taken over:

* **Aging programs** ("Reifetabellen", ``agingtables`` + ``agingtable_<name>``) become
  programs with phases. A program with the same name is replaced. If Pi-Ager was
  running one (``status_agingtable``), ReifeOS continues it in the same phase and hour
  (step 2.6); a program ReifeOS was running is stopped.
* **Settings**: the ``config`` table and the parameter tables (control offsets,
  defrost, alarms, messenger events, sensor types, humidity offsets) are stored
  unchanged under ``piager.*`` keys, so nothing is lost; from ``current_values`` only
  the switches the user sets (:data:`CURRENT_VALUE_SWITCHES`). ReifeOS' own settings
  are mapped from there as each step defines them: from step 2.3 the climate control
  (key ``climate``) and the humidity offsets of the climate sensors (calibrations
  ``climate`` and ``climate_external``), from step 2.4 the timers (key ``timers``), from
  step 2.5 defrosting (``defrost``) and the compressor check (``compressor_check``), see
  :mod:`reifeos.control.settings`.
* **Calibrations** of both scales and of the configured meat probes.
* **History**: measurements (``all_sensors``), weights (``all_scales``) and relay
  changes (``*_status``), only into a database without history of its own.

* **Backup**: where Pi-Ager stored its backups (``config_nfs_backup``) becomes the
  setting ``backup`` of the data backup (step 3.5).

Credentials (mail, Pushover, Telegram, MQTT) are deliberately **not** imported; from
step 3.4 on they live in a file only the service can read.

Everything happens in one transaction: a failing import leaves the ReifeOS database
exactly as it was.
"""

import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from reifeos import backup
from reifeos.control import settings as control_settings
from reifeos.db import calibrations, program_runs, programs, settings
from reifeos.db._common import JsonValue, now
from reifeos.db.programs import Phase
from reifeos.hardware import Relay

PIAGER_RELAY_TABLES = {
    "cooling_compressor_status": Relay.COOLING,
    "heater_status": Relay.HEATING,
    "humidifier_status": Relay.HUMIDIFIER,
    "dehumidifier_status": Relay.DEHUMIDIFIER,
    "circulating_air_status": Relay.CIRCULATION_FAN,
    "exhaust_air_status": Relay.EXHAUST_FAN,
    "light_status": Relay.LIGHT,
    "uv_status": Relay.UV,
}

CREDENTIAL_TABLES = (
    "config_email_server",
    "config_email_recipient",
    "config_pushover",
    "config_telegram",
    "config_mqtt",
)

# parameter tables stored as a list of rows
LIST_TABLES = (
    "temperature_control_params",
    "humidifier_params",
    "dehumidifier_params",
    "config_alarm",
    "config_messenger_event",
    "config_messenger_exception",
    "meat_sensortypes",
)
# parameter tables with a single row, stored as one object
SINGLE_ROW_TABLES = (
    "config_defrost",
    "config_current_check",
    "humidity_offset",
    "atc_device_name",
)
CURRENT_VALUE_SWITCHES = ("status_uv_manual",)
"""Keys of ``current_values`` that are settings rather than readings: whether the UV
light is paused (0) or runs by its timer (1)."""
PIAGER_CURRENT_SENSORS = frozenset({18, 19})
"""Pi-Ager's meat probe types for the current transducer (LEM-HO6P-AC and -DC)."""
PIAGER_MITHERMOMETER = 14
"""Pi-Ager's second sensor type of the MiThermometer (``secondsensortype``)."""

MEAT_PROBE_FIELDS = {
    "a": "a",
    "b": "b",
    "c": "c",
    "Rn": "rn",
    "Mode": "mode",
    "RefVoltage": "ref_voltage",
    "Sensitivity": "sensitivity",
    "Turns": "turns",
    "nAverage": "n_average",
}

PROGRAM_DESCRIPTION = "Aus Pi-Ager übernommen"


class PiAgerImportError(Exception):
    """The file is not a usable Pi-Ager database or cannot be imported."""


@dataclass(slots=True)
class ImportReport:
    pi_ager_version: str = ""
    programs: dict[str, int] = field(default_factory=dict)
    """Program name -> number of phases."""
    settings: list[str] = field(default_factory=list)
    calibrations: list[str] = field(default_factory=list)
    measurements: int = 0
    weights: int = 0
    relay_changes: int = 0
    warnings: list[str] = field(default_factory=list)
    program_run: str = ""
    """The program Pi-Ager was running and ReifeOS continues, in words."""


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def open_copy(path: Path) -> sqlite3.Connection:
    """Open a Pi-Ager database copy strictly read-only."""
    if not path.is_file():
        raise PiAgerImportError(f"Datei nicht gefunden: {path}")
    uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    source = sqlite3.connect(uri, uri=True)
    source.row_factory = sqlite3.Row
    try:
        tables = tables_of(source)
    except sqlite3.DatabaseError as exc:
        source.close()
        raise PiAgerImportError(f"{path} ist keine SQLite-Datenbank: {exc}") from exc
    if not {"config", "agingtables"} <= tables:
        source.close()
        raise PiAgerImportError(f"{path} ist keine Pi-Ager-Datenbank (Tabellen fehlen)")
    return source


def tables_of(source: sqlite3.Connection) -> set[str]:
    return {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _rows(source: sqlite3.Connection, table: str) -> list[dict[str, JsonValue]]:
    return [dict(row) for row in source.execute(f"SELECT * FROM {_quote(table)} ORDER BY rowid")]


def key_values(source: sqlite3.Connection, table: str) -> dict[str, JsonValue]:
    """Newest value per key of a Pi-Ager key/value table (as Pi-Ager itself reads it)."""
    rows = source.execute(
        f"SELECT key, value FROM {_quote(table)} "
        f"WHERE id IN (SELECT max(id) FROM {_quote(table)} GROUP BY key) ORDER BY key"
    )
    return {row["key"]: row["value"] for row in rows}


def import_piager(
    conn: sqlite3.Connection, path: Path, *, history: bool = True, ts: int | None = None
) -> ImportReport:
    """Import ``path`` into the ReifeOS database. Run inside ``Database.write``."""
    timestamp = now() if ts is None else ts
    report = ImportReport()
    source = open_copy(path)
    try:
        tables = tables_of(source)
        if "system" in tables:
            version = key_values(source, "system").get("pi_ager_version")
            report.pi_ager_version = str(version) if version is not None else ""
        program_ids, incomplete = _import_programs(conn, source, tables, report, timestamp)
        config = key_values(source, "config")
        _import_settings(conn, source, tables, config, report, timestamp, program_ids, path)
        _import_program_run(conn, source, tables, config, program_ids, incomplete, report)
        _import_calibrations(conn, source, tables, config, report, timestamp)
        if "config_nfs_backup" in tables:
            _import_backup(conn, _rows(source, "config_nfs_backup"), report, timestamp)
        if history:
            _import_history(conn, source, tables, config, report)
        skipped = [t for t in CREDENTIAL_TABLES if t in tables]
        if skipped:
            report.warnings.append(
                "Zugangsdaten nicht übernommen (" + ", ".join(skipped) + "): bitte über "
                "die API neu eintragen (PUT /api/notifications/…), sie liegen in ReifeOS "
                "in einer eigenen Datei, nicht in der Datenbank"
            )
    finally:
        source.close()
    return report


def _import_programs(
    conn: sqlite3.Connection,
    source: sqlite3.Connection,
    tables: set[str],
    report: ImportReport,
    timestamp: int,
) -> tuple[dict[str, JsonValue], set[str]]:
    """Programs by Pi-Ager id, and the ids of those that lost phases on the way."""
    program_ids: dict[str, JsonValue] = {}
    incomplete: set[str] = set()
    for row in source.execute("SELECT id, name FROM agingtables ORDER BY id").fetchall():
        name = str(row["name"])
        table = f"agingtable_{name}"
        if table not in tables:
            report.warnings.append(f"Reifetabelle {name!r} fehlt ({table}), ausgelassen")
            continue
        phases = []
        for position, phase in enumerate(_rows(source, table), 1):
            hours = _int(phase["hours"])
            if hours is None or hours <= 0:
                report.warnings.append(
                    f"Reifetabelle {name!r}, Phase {position}: Dauer {phase['hours']!r} h, "
                    "ausgelassen"
                )
                incomplete.add(str(row["id"]))
                continue
            phases.append(
                Phase(
                    duration_hours=hours,
                    mode=_int(phase["modus"]),
                    temperature=_float(phase["setpoint_temperature"]),
                    humidity=_float(phase["setpoint_humidity"]),
                    circulation_duration_s=_int(phase["circulation_air_duration"]),
                    circulation_period_s=_int(phase["circulation_air_period"]),
                    exhaust_duration_s=_int(phase["exhaust_air_duration"]),
                    exhaust_period_s=_int(phase["exhaust_air_period"]),
                    comment=str(phase["comment"] or ""),
                )
            )
        existing = conn.execute("SELECT id FROM programs WHERE name = ?", (name,)).fetchone()
        try:
            if existing is None:
                program_id = programs.create(conn, name, phases, PROGRAM_DESCRIPTION, timestamp)
            else:
                program_id = existing["id"]
                programs.update(conn, program_id, name, phases, PROGRAM_DESCRIPTION, timestamp)
        except sqlite3.IntegrityError as exc:
            raise PiAgerImportError(f"Reifetabelle {name!r} ist ungültig: {exc}") from exc
        program_ids[str(row["id"])] = program_id
        report.programs[name] = len(phases)
    return program_ids, incomplete


def _import_program_run(
    conn: sqlite3.Connection,
    source: sqlite3.Connection,
    tables: set[str],
    config: dict[str, JsonValue],
    program_ids: dict[str, JsonValue],
    incomplete: set[str],
    report: ImportReport,
) -> None:
    """Continue the aging table Pi-Ager was running, where it was."""
    if "current_values" not in tables:
        return
    current = key_values(source, "current_values")
    if _int(current.get("status_agingtable")) != 1:
        return
    piager_id = str(_int(config.get("agingtable")))
    period = _int(current.get("agingtable_period")) or 0
    hour = max(1, _int(current.get("agingtable_period_hour")) or 1)
    program_id = program_ids.get(piager_id)
    program = programs.get(conn, program_id) if isinstance(program_id, int) else None
    if program is None or piager_id in incomplete or not 0 <= period < len(program.phases):
        report.warnings.append(
            "Pi-Ager ließ eine Reifetabelle laufen, die sich nicht fortsetzen lässt "
            f"(Nummer {piager_id}, Phase {period + 1}); bitte von Hand starten"
        )
        return
    hour = min(hour, program.phases[period].duration_hours or 1)
    stopped = program_runs.stop(conn)
    if stopped is not None:
        report.warnings.append(
            f"Das Reifeprogramm „{stopped.program_name}“, das in ReifeOS lief, ist angehalten"
        )
    program_runs.start(conn, program, period + 1, hour, elapsed_s=(hour - 1) * 3600.0)
    report.program_run = (
        f"„{program.name}“, Phase {period + 1} von {len(program.phases)}, Stunde {hour}; "
        "ReifeOS setzt es dort fort"
    )


def _float(value: JsonValue) -> float | None:
    """A number from Pi-Ager (stored as INTEGER, REAL or numeric text), or ``None``."""
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise PiAgerImportError(f"Kein Zahlenwert: {value!r}")
    try:
        return float(value)
    except ValueError as exc:
        raise PiAgerImportError(f"Kein Zahlenwert: {value!r}") from exc


def _int(value: JsonValue) -> int | None:
    number = _float(value)
    return None if number is None else round(number)


def piager_values(
    source: sqlite3.Connection, tables: set[str], config: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    """Pi-Ager's settings as the import stores them, under ``piager.*`` keys.

    The mapping functions of :mod:`reifeos.control.settings` take them as they are; the
    comparison with a recording (step 2.12) uses them without storing anything.
    """
    values: dict[str, JsonValue] = {"piager.config": config}
    for table in LIST_TABLES:
        if table in tables:
            values[f"piager.{table}"] = list(_rows(source, table))
    for table in SINGLE_ROW_TABLES:
        if table in tables:
            rows = _rows(source, table)
            if rows:
                values[f"piager.{table}"] = {k: v for k, v in rows[0].items() if k != "id"}
    if "current_values" in tables:
        current = key_values(source, "current_values")
        switches = {key: current[key] for key in CURRENT_VALUE_SWITCHES if key in current}
        values["piager.current_values"] = switches
    return values


def _import_settings(
    conn: sqlite3.Connection,
    source: sqlite3.Connection,
    tables: set[str],
    config: dict[str, JsonValue],
    report: ImportReport,
    timestamp: int,
    program_ids: dict[str, JsonValue],
    path: Path,
) -> None:
    values = piager_values(source, tables, config)
    values["piager.import"] = {
        "source": path.name,
        "imported_at": timestamp,
        "pi_ager_version": report.pi_ager_version,
        "program_ids": program_ids,
    }
    try:
        climate = control_settings.settings_from_piager(values)
    except control_settings.SettingsError as exc:
        report.warnings.append(f"Regelung nicht übernommen, sie bleibt aus: {exc}")
    else:
        values[control_settings.CLIMATE_KEY] = climate.model_dump(mode="json")
    try:
        timers = control_settings.timers_from_piager(values)
    except control_settings.SettingsError as exc:
        report.warnings.append(
            "Zeitsteuerung nicht übernommen, Licht und UV-Licht bleiben aus und die Lüfter "
            f"laufen nur für die Regelung: {exc}"
        )
    else:
        values[control_settings.TIMERS_KEY] = timers.model_dump(mode="json")
    try:
        defrost = control_settings.defrost_from_piager(values)
    except control_settings.SettingsError as exc:
        report.warnings.append(f"Abtauen nicht übernommen, der Schrank taut nicht ab: {exc}")
    else:
        if defrost is not None:
            values[control_settings.DEFROST_KEY] = defrost.model_dump(mode="json")
    try:
        check = control_settings.compressor_check_from_piager(values)
    except control_settings.SettingsError as exc:
        report.warnings.append(f"Prüfung des Kompressors nicht übernommen, sie bleibt aus: {exc}")
    else:
        if check is not None:
            values[control_settings.COMPRESSOR_CHECK_KEY] = check.model_dump(mode="json")
    try:
        monitoring = control_settings.monitoring_from_piager(values)
    except control_settings.SettingsError as exc:
        report.warnings.append(f"Überwachung nicht übernommen, es gelten die Standardwerte: {exc}")
    else:
        values[control_settings.MONITORING_KEY] = monitoring.model_dump(mode="json")
    try:
        switch = control_settings.switch_from_piager(values)
    except control_settings.SettingsError as exc:
        report.warnings.append(f"Schalter nicht übernommen, er schaltet kein Licht: {exc}")
    else:
        values[control_settings.SWITCH_KEY] = switch.model_dump(mode="json")
    try:
        buzzer = control_settings.buzzer_from_piager(values)
    except control_settings.SettingsError as exc:
        report.warnings.append(f"Summer nicht übernommen, er bleibt still: {exc}")
    else:
        if buzzer is not None:
            values[control_settings.BUZZER_KEY] = buzzer.model_dump(mode="json")
    notifications = control_settings.notifications_from_piager(values)
    if notifications is not None:
        values[control_settings.NOTIFICATIONS_KEY] = notifications.model_dump(mode="json")
    if _current_sensor_type(config):
        report.warnings.append(
            "Pi-Ager misst den Strom des Kompressors (Fleischfühler 4 als Stromsensor). In "
            "ReifeOS dafür in der Konfiguration unter [hardware] current_sensor = true setzen "
            "und meat_probes höchstens 3"
        )
    if _int(config.get("secondsensortype")) == PIAGER_MITHERMOMETER:
        report.warnings.append(_mithermometer_hint(values.get("piager.atc_device_name")))
    settings.save(conn, values, timestamp)
    report.settings = sorted(values)
    offsets = control_settings.humidity_offsets_from_piager(values)
    control_settings.save_humidity_offsets(conn, offsets, timestamp)
    report.calibrations.extend(sorted(offsets))


def _import_backup(
    conn: sqlite3.Connection, rows: list[dict[str, JsonValue]], report: ImportReport, ts: int
) -> None:
    """Where Pi-Ager stored its backups (``config_nfs_backup``), for ReifeOS' data backup."""
    value, warning = backup.from_piager(rows)
    if warning:
        report.warnings.append(warning)
    if value is not None:
        settings.save(conn, {backup.BACKUP_KEY: value.model_dump(mode="json")}, ts)
        report.settings = sorted({*report.settings, backup.BACKUP_KEY})


def _mithermometer_hint(device: JsonValue) -> str:
    name = device.get("name") if isinstance(device, dict) else None
    shown = name.strip() if isinstance(name, str) and name.strip() else "ATC_…"
    return (
        f"Pi-Ager liest als zweiten Sensor das MiThermometer {shown} über Bluetooth. In "
        "ReifeOS dafür in der Konfiguration unter [hardware] external_sensor = true, "
        f'external_sensor_type = "mithermometer" und mithermometer = "{shown}" setzen'
    )


def _import_calibrations(
    conn: sqlite3.Connection,
    source: sqlite3.Connection,
    tables: set[str],
    config: dict[str, JsonValue],
    report: ImportReport,
    timestamp: int,
) -> None:
    for number in (1, 2):
        table = f"scale{number}_settings"
        if table in tables:
            calibrations.save(conn, f"scale_{number}", key_values(source, table), timestamp)
            report.calibrations.append(f"scale_{number}")

    if "meat_sensortypes" not in tables:
        return
    types = {_int(row["id"]): row for row in _rows(source, "meat_sensortypes")}
    for number in (1, 2, 3, 4):
        type_id = _int(config.get(f"meat{number}_sensortype"))
        if not type_id:
            continue  # 0 = "------": no probe configured
        sensor_type = types.get(type_id)
        if sensor_type is None:
            report.warnings.append(f"Fühler {number}: unbekannter Sensortyp {type_id}")
            continue
        value: dict[str, JsonValue] = {"type_id": type_id, "name": sensor_type["name"]}
        for column, key in MEAT_PROBE_FIELDS.items():
            if sensor_type.get(column) is not None:
                value[key] = sensor_type[column]
        calibrations.save(conn, f"meat_probe_{number}", value, timestamp)
        report.calibrations.append(f"meat_probe_{number}")


def _current_sensor_type(config: Mapping[str, JsonValue]) -> bool:
    """Whether Pi-Ager's probe 4 is a current transducer."""
    return _int(config.get("meat4_sensortype")) in PIAGER_CURRENT_SENSORS


def _import_history(
    conn: sqlite3.Connection,
    source: sqlite3.Connection,
    tables: set[str],
    config: Mapping[str, JsonValue],
    report: ImportReport,
) -> None:
    for table in ("measurements", "relay_changes"):
        if conn.execute(f"SELECT EXISTS (SELECT 1 FROM {table})").fetchone()[0]:
            raise PiAgerImportError(
                "Die ReifeOS-Datenbank enthält schon einen Verlauf. Den Verlauf nur in eine "
                "neue Datenbank importieren oder mit --no-history nur die Einstellungen."
            )

    def counted[T](rows: Iterator[T], attribute: str) -> Iterator[T]:
        for row in rows:
            setattr(report, attribute, getattr(report, attribute) + 1)
            yield row

    # Read in rowid order: "ORDER BY last_change" would let SQLite walk Pi-Ager's
    # last_change index, and on real cabinets that index can miss rows (seen in a copy
    # from Pi-Ager 4.0.0). The table itself is complete; ReifeOS indexes ts on its own.
    if "all_sensors" in tables:
        rows = source.execute(
            "SELECT last_change, tempint, humint, tempext, humext, ntc1, ntc2, ntc3, ntc4 "
            "FROM all_sensors ORDER BY id"
        )
        # with a current sensor as probe 4, Pi-Ager's ntc4 holds amperes (as of the
        # copy: earlier rows may have been a probe, Pi-Ager does not record the change)
        fourth = "compressor_current" if _current_sensor_type(config) else "meat_4"
        conn.executemany(
            "INSERT INTO measurements (ts, temperature, humidity, temperature_ext, humidity_ext, "
            f"meat_1, meat_2, meat_3, {fourth}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            counted((tuple(row) for row in rows), "measurements"),
        )
    if "all_scales" in tables:
        rows = source.execute("SELECT last_change, scale1, scale2 FROM all_scales ORDER BY id")
        conn.executemany(
            "INSERT INTO measurements (ts, weight_1, weight_2) VALUES (?, ?, ?)",
            counted((tuple(row) for row in rows), "weights"),
        )
    for table, relay in PIAGER_RELAY_TABLES.items():
        if table not in tables:
            continue
        rows = source.execute(f"SELECT last_change, value FROM {table} ORDER BY id")
        conn.executemany(
            "INSERT INTO relay_changes (ts, relay, state, reason) VALUES (?, ?, ?, 'pi-ager')",
            counted(((row[0], relay.value, int(row[1] != 0)) for row in rows), "relay_changes"),
        )
