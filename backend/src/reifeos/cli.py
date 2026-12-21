# SPDX-License-Identifier: GPL-3.0-only
"""Command line entry point (``reifeos``)."""

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from reifeos import __version__
from reifeos.config import ConfigError, Settings, load_settings
from reifeos.hardware import HardwareUnavailableError, Relay
from reifeos.hardware.gpio import GpioRelayBoard
from reifeos.logsetup import setup_logging

logger = logging.getLogger("reifeos")

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_CONFIG = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reifeos",
        description="ReifeOS: Steuerung für Reifeschränke auf dem Raspberry Pi.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        metavar="DATEI",
        help="Konfigurationsdatei (Standard: /etc/reifeos/reifeos.toml, falls vorhanden)",
    )
    commands = parser.add_subparsers(dest="command", metavar="BEFEHL")
    commands.add_parser("run", help="Dienst starten (läuft bis SIGTERM oder Ctrl+C)")
    commands.add_parser("config", help="wirksame Konfiguration anzeigen")
    importer = commands.add_parser(
        "import-piager",
        help="Daten aus einer Kopie der Pi-Ager-Datenbank übernehmen (Dienst vorher stoppen)",
    )
    importer.add_argument("source", type=Path, metavar="KOPIE", help="Kopie von pi-ager.sqlite3")
    importer.add_argument(
        "--no-history",
        action="store_true",
        help="nur Reifeprogramme, Einstellungen und Kalibrierungen, ohne Messverlauf",
    )
    commands.add_parser(
        "climate",
        help="Regelung anzeigen: Betriebsart, Sollwerte und alle Schaltpunkte",
        description="Zeigt, womit der Dienst beim nächsten Start regelt: die gespeicherten "
        "Einstellungen oder die aus dem Pi-Ager-Import.",
    )
    _add_relay_parser(commands)
    sensor = commands.add_parser(
        "sensor",
        help="Klimasensoren am I2C-Bus ablesen, zum Verdrahten und Testen",
        description="Liest die unter [hardware] eingestellten Sensoren (sensor_type, "
        "external_sensor) direkt am I2C-Bus, egal welches backend eingestellt ist.",
    )
    sensor.add_argument(
        "--watch",
        dest="interval",
        nargs="?",
        const=2.0,
        type=_seconds,
        metavar="SEKUNDEN",
        help="immer wieder ablesen, bis Ctrl+C (Standard alle 2 s)",
    )
    return parser


def _seconds(text: str) -> float:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"keine Zahl: {text!r}") from None
    if not 0 < value <= 3600:
        raise argparse.ArgumentTypeError("zwischen 0 und 3600 Sekunden")
    return value


def _add_relay_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    relay = commands.add_parser(
        "relay",
        help="Relais am Raspberry Pi von Hand schalten, zum Verdrahten und Testen",
        description="Jeder Befehl beginnt und endet mit allen Relais aus, auch bei Ctrl+C. "
        "Läuft der Dienst mit echter Hardware, vorher stoppen: sudo systemctl stop reifeos",
    )
    actions = relay.add_subparsers(dest="relay_action", metavar="AKTION", required=True)
    actions.add_parser("list", help="alle Relais mit GPIO und Pin der Stiftleiste")
    names = [relay.value for relay in Relay]
    on = actions.add_parser("on", help="Relais einschalten, bis Ctrl+C oder --for abgelaufen")
    on.add_argument("relays", nargs="+", choices=names, metavar="RELAIS", help=", ".join(names))
    on.add_argument("--for", dest="seconds", type=_seconds, metavar="SEKUNDEN")
    test = actions.add_parser("test", help="jedes Relais nacheinander kurz einschalten")
    test.add_argument(
        "--for",
        dest="seconds",
        type=_seconds,
        default=2.0,
        metavar="SEKUNDEN",
        help="wie lange jedes Relais an ist (Standard 2)",
    )


def _run(settings: Settings) -> int:
    from reifeos.service import run

    setup_logging(settings.log_level)
    try:
        asyncio.run(run(settings))
    except HardwareUnavailableError as exc:
        # e.g. the relay lines are still held by `reifeos relay`: worth a restart, unlike
        # a config error (parts without a driver are refused when the config is loaded)
        logger.critical("%s", exc)
        return EXIT_FAILURE
    except OSError as exc:
        logger.critical("Cannot start: %s", exc)
        return EXIT_FAILURE
    return EXIT_OK


def _import_piager(settings: Settings, source: Path, history: bool) -> int:
    from reifeos.db import Database, MigrationError
    from reifeos.piager_import import ImportReport, PiAgerImportError, import_piager

    setup_logging("WARNING")

    async def run_import() -> ImportReport:
        async with Database(settings.database_path) as db:
            return await db.write(lambda conn: import_piager(conn, source, history=history))

    try:
        report = asyncio.run(run_import())
    except (PiAgerImportError, MigrationError, OSError) as exc:
        print(f"reifeos: Import fehlgeschlagen, nichts wurde geändert: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    version = f" {report.pi_ager_version}" if report.pi_ager_version else ""
    print(f"Pi-Ager{version} übernommen nach {settings.database_path}")
    phases = ", ".join(f"{name} ({count} Phasen)" for name, count in report.programs.items())
    print(f"  Reifeprogramme: {len(report.programs)}: {phases or '-'}")
    print(f"  Einstellungen:  {len(report.settings)} Gruppen")
    print(f"  Kalibrierungen: {', '.join(report.calibrations) or '-'}")
    if history:
        print(
            f"  Verlauf:        {report.measurements} Messwerte, {report.weights} Gewichte, "
            f"{report.relay_changes} Relaiswechsel"
        )
    for warning in report.warnings:
        print(f"  Hinweis: {warning}")
    return EXIT_OK


def _relay(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import relaytest

    active_low = settings.hardware.relays_active_low
    if args.relay_action == "list":
        relaytest.list_relays(active_low, sys.stdout)
        return EXIT_OK
    if args.relay_action == "on":
        relays = list(dict.fromkeys(Relay(name) for name in args.relays))

        async def action(board: GpioRelayBoard, stop: asyncio.Event) -> None:
            await relaytest.switch_on(board, relays, args.seconds, stop, sys.stdout)

    else:

        async def action(board: GpioRelayBoard, stop: asyncio.Event) -> None:
            await relaytest.cycle(board, list(Relay), args.seconds, stop, sys.stdout)

    try:
        relaytest.run(action, active_low=active_low, out=sys.stdout)
    except HardwareUnavailableError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK


def _sensor(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import sensortest

    ok = sensortest.run(settings, interval=args.interval, out=sys.stdout)
    return EXIT_OK if ok else EXIT_FAILURE


def _climate(settings: Settings) -> int:
    import sqlite3

    from reifeos.control import describe
    from reifeos.control import settings as control_settings
    from reifeos.db.database import connect

    path = settings.database_path
    try:
        path.stat()
    except FileNotFoundError:
        print(f"reifeos: Keine Datenbank unter {path}, der Dienst legt sie an.", file=sys.stderr)
        return EXIT_FAILURE
    except PermissionError:
        print(
            f"reifeos: Keine Leserechte für {path}, bitte als Dienstbenutzer aufrufen: "
            "sudo -u reifeos reifeos climate",
            file=sys.stderr,
        )
        return EXIT_FAILURE
    try:
        conn = connect(path, read_only=True)
        try:
            setup = control_settings.load(conn)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        print(f"reifeos: {path} lässt sich nicht lesen: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    for line in describe.describe(setup):
        print(line)
    return EXIT_OK


def _show_config(settings: Settings) -> int:
    print(settings.model_dump_json(indent=2))
    print(f"# Datenbank: {settings.database_path}")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_OK

    try:
        settings = load_settings(args.config)
    except ConfigError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    if args.command == "run":
        return _run(settings)
    if args.command == "import-piager":
        return _import_piager(settings, args.source, history=not args.no_history)
    if args.command == "relay":
        return _relay(settings, args)
    if args.command == "sensor":
        return _sensor(settings, args)
    if args.command == "climate":
        return _climate(settings)
    return _show_config(settings)
