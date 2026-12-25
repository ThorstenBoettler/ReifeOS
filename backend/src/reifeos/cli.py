# SPDX-License-Identifier: GPL-3.0-only
"""Command line entry point (``reifeos``)."""

import argparse
import asyncio
import logging
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

from reifeos import __version__
from reifeos.config import DEFAULT_CONFIG_PATH, ConfigError, Settings, load_settings
from reifeos.hardware import HardwareUnavailableError, Relay
from reifeos.hardware.gpio import GpioRelayBoard
from reifeos.logsetup import setup_logging, stored_language, use_language
from reifeos.restore import cli as restore_cli
from reifeos.update import cli as update_cli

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
    _add_compare_parser(commands)
    update_cli.add_parsers(commands)
    restore_cli.add_parsers(commands)
    password = commands.add_parser(
        "password",
        help="Passwort eines Benutzers der Oberfläche setzen oder zurücksetzen",
        description="Fragt das neue Passwort zweimal ab und meldet den Benutzer in allen "
        "Browsern ab. Geht auch, wenn das alte vergessen ist. Beim ersten Mal entsteht so der "
        "Admin „admin“. Auf dem Pi als Dienstbenutzer: sudo -u reifeos reifeos password",
    )
    password.add_argument(
        "name",
        nargs="?",
        metavar="BENUTZER",
        help="wessen Passwort; nur nötig, wenn es mehrere Benutzer gibt",
    )
    commands.add_parser(
        "climate",
        help="Regelung anzeigen: Betriebsart, Sollwerte und alle Schaltpunkte",
        description="Zeigt, womit der Dienst beim nächsten Start regelt: die gespeicherten "
        "Einstellungen oder die aus dem Pi-Ager-Import.",
    )
    _add_settings_parser(commands)
    _add_program_parser(commands)
    _add_relay_parser(commands)
    _add_io_parsers(commands)
    _add_probes_parser(commands)
    _add_scale_parser(commands)
    _add_display_parsers(commands)
    camera = commands.add_parser(
        "camera",
        help="USB-Webcam suchen und ein Bild aufnehmen, zum Anstecken und Testen",
        description="Zeigt alle Videogeräte mit ihren Bildformaten und nimmt dann ein Bild "
        "mit den Werten aus [hardware] (camera_device, camera_width, camera_height) auf, "
        "egal welches backend eingestellt ist. Geht auch, während der Dienst läuft.",
    )
    camera.add_argument(
        "output", nargs="?", type=Path, metavar="DATEI", help="das Bild hier speichern (JPEG)"
    )
    camera.add_argument("--list", action="store_true", help="nur die Geräte zeigen, kein Bild")
    sensor = commands.add_parser(
        "sensor",
        help="Klimasensoren ablesen (I2C-Bus, MiThermometer), zum Verdrahten und Testen",
        description="Liest die unter [hardware] eingestellten Sensoren (sensor_type, "
        "external_sensor) direkt am I2C-Bus, egal welches backend eingestellt ist. Ein "
        "MiThermometer wird über Bluetooth empfangen, auch während der Dienst läuft.",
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


def _add_display_parsers(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    control = commands.add_parser(
        "control",
        help="Regelung anhalten oder starten, wie die Start/Stopp-Taste am Display",
        description="Angehalten bleiben die Relais aus, nur Licht-Taste und Schalter wirken "
        "weiter; ein laufendes Reifeprogramm hält mit an. Der Dienst übernimmt es innerhalb "
        "von 10 s und behält es auch nach einem Neustart. Als Dienstbenutzer aufrufen: "
        "sudo -u reifeos reifeos control stop",
    )
    control.add_argument(
        "action",
        nargs="?",
        choices=("start", "stop"),
        metavar="AKTION",
        help="start oder stop; ohne: anzeigen, ob die Regelung läuft",
    )
    display = commands.add_parser(
        "display",
        help="Nextion-Display direkt ansprechen, zum Verdrahten und Testen",
        description="Sucht das Display am Anschluss aus [hardware] display_port, auf allen "
        "Geschwindigkeiten, und zeigt Modell, Firmware und Seite. Läuft der Dienst mit "
        "Display, gehört ihm der Anschluss, dann vorher sudo systemctl stop reifeos.",
    )
    display.add_argument(
        "--watch",
        action="store_true",
        help="danach jede Berührung anzeigen und was die Taste tut, bis Ctrl+C",
    )


def _add_probes_parser(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    probes = commands.add_parser(
        "probes",
        help="Fleischfühler und Stromsensor ablesen, Fühlertypen einstellen",
        description="Liest alle vier Kanäle des MCP3204 direkt am SPI-Bus (spi_bus), egal "
        "welches backend eingestellt ist. Die Fühlertypen stehen in der Datenbank, deshalb "
        "als Dienstbenutzer aufrufen: sudo -u reifeos reifeos probes",
    )
    probes.add_argument(
        "--watch",
        dest="interval",
        nargs="?",
        const=2.0,
        type=_seconds,
        metavar="SEKUNDEN",
        help="immer wieder ablesen, bis Ctrl+C (Standard alle 2 s)",
    )
    actions = probes.add_subparsers(dest="probes_action", metavar="AKTION")
    actions.add_parser("types", help="die Fühlertypen (wie Pi-Ager) mit ihren Nummern")
    change = actions.add_parser(
        "set",
        help="den Fühlertyp eines Kanals speichern",
        description="Speichert den Fühlertyp für Kanal 1 bis 4. Ein Stromsensor (LEM) geht "
        "nur an Kanal 4. Der Dienst übernimmt es beim Neustart.",
    )
    change.add_argument("channel", type=int, metavar="KANAL", help="1 bis 4")
    change.add_argument(
        "type", metavar="TYP", help="Nummer oder Name aus  reifeos probes types,  0 für keinen"
    )


def _add_scale_parser(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    scale = commands.add_parser(
        "scale",
        help="Waagen ablesen, tarieren und kalibrieren",
        description="Liest die Waagen (HX711) direkt an den GPIOs, egal welches backend "
        "eingestellt ist: die unter [hardware] scales eingestellten, sonst beide. Läuft der "
        "Dienst mit echter Hardware, gehören ihm die GPIOs, dann vorher "
        "sudo systemctl stop reifeos. Die Kalibrierung steht in der Datenbank, deshalb als "
        "Dienstbenutzer aufrufen: sudo -u reifeos reifeos scale",
    )
    scale.add_argument(
        "--watch",
        dest="interval",
        nargs="?",
        const=2.0,
        type=_seconds,
        metavar="SEKUNDEN",
        help="immer wieder ablesen, bis Ctrl+C (Standard alle 2 s, wie Pi-Ager)",
    )
    actions = scale.add_subparsers(dest="scale_action", metavar="AKTION")
    tare = actions.add_parser("tare", help="das, was gerade dranhängt, als Null nehmen")
    tare.add_argument("number", type=int, choices=(1, 2), metavar="WAAGE", help="1 oder 2")
    calibrate = actions.add_parser(
        "calibrate",
        help="mit einem bekannten Gewicht kalibrieren (wie Pi-Agers Assistent)",
        description="Misst ohne und mit einem bekannten Gewicht und tariert danach die "
        "leere Waage. Der Befehl sagt, wann das Gewicht auf- und wieder abzunehmen ist.",
    )
    calibrate.add_argument("number", type=int, choices=(1, 2), metavar="WAAGE", help="1 oder 2")
    calibrate.add_argument("weight", type=_grams, metavar="GRAMM", help="das bekannte Gewicht")


def _grams(text: str) -> float:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"keine Zahl: {text!r}") from None
    if not 0 < value <= 1_000_000:
        raise argparse.ArgumentTypeError("mehr als 0 Gramm")
    return value


def _seconds(text: str) -> float:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"keine Zahl: {text!r}") from None
    if not 0 < value <= 3600:
        raise argparse.ArgumentTypeError("zwischen 0 und 3600 Sekunden")
    return value


def _add_settings_parser(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    keys = (
        "climate",
        "timers",
        "defrost",
        "compressor_check",
        "monitoring",
        "switch",
        "buzzer",
    )
    parser = commands.add_parser(
        "settings",
        help="Einstellungen von Regelung, Zeitsteuerung, Abtauen, Stromprüfung, Überwachung, "
        "Schalter und Summer als JSON anzeigen oder ändern",
        description="Bis es die Oberfläche gibt, lassen sich hiermit einzelne Werte ändern. "
        "Der Dienst übernimmt sie beim nächsten Start (sudo systemctl restart reifeos).",
    )
    actions = parser.add_subparsers(dest="settings_action", metavar="AKTION", required=True)
    show = actions.add_parser("show", help="wirksame Einstellungen anzeigen")
    show.add_argument("key", nargs="?", choices=keys, metavar="BEREICH", help=", ".join(keys))
    change = actions.add_parser(
        "set",
        help="Werte ändern, nur die genannten, z. B. "
        """reifeos settings set timers '{"exhaust": {"on_s": 60, "off_s": 120}}'""",
    )
    change.add_argument("key", choices=keys, metavar="BEREICH", help=", ".join(keys))
    change.add_argument("change", metavar="JSON", help="die geänderten Werte als JSON-Objekt")


def _count(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"keine ganze Zahl: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError("gezählt wird ab 1")
    return value


def _add_program_parser(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    parser = commands.add_parser(
        "program",
        help="Reifeprogramme anzeigen, starten, anhalten und verfolgen",
        description="Der Dienst übernimmt Start und Stopp innerhalb von 10 s, ohne Neustart. "
        "Jeder Phasenwechsel stellt Betriebsart, Sollwerte und die Zeiten von Umluft und "
        "Abluft nach dem Programm ein und steht im Ereignisprotokoll.",
    )
    actions = parser.add_subparsers(dest="program_action", metavar="AKTION", required=True)
    actions.add_parser("list", help="alle Reifeprogramme mit Phasen und Dauer")
    show = actions.add_parser("show", help="die Phasen eines Programms")
    show.add_argument("name", metavar="NAME")
    start = actions.add_parser("start", help="ein Programm starten")
    start.add_argument("name", metavar="NAME")
    start.add_argument("--phase", type=_count, default=1, help="ab dieser Phase (Standard 1)")
    start.add_argument(
        "--hour", type=_count, default=1, help="ab dieser Stunde der Phase (Standard 1)"
    )
    actions.add_parser("stop", help="das laufende Programm anhalten, seine Werte bleiben")
    actions.add_parser("status", help="was gerade läuft, nächster Phasenwechsel, Ende")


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


def _add_io_parsers(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    from reifeos.iotest import SIMULATE_CHOICES

    simulate = commands.add_parser(
        "simulate",
        help="im Simulator Schalter, USV, Stromausfall und Defekte umschalten, ohne Neustart",
        description="Gilt nur mit backend = simulator. Der laufende Dienst übernimmt es in "
        "unter einer Sekunde. Ohne Angabe zeigt der Befehl den Stand.",
    )
    actions = simulate.add_subparsers(dest="simulate_what", metavar="WAS")
    for what, states in SIMULATE_CHOICES.items():
        labels = {
            "switch": "Schalter (Türkontakt)",
            "battery": "Akku der USV",
            "power": "Stromversorgung (Netzwächter)",
            "humidifier": "Befeuchter",
            "compressor": "Kompressor (config: wie in der Konfiguration)",
        }
        action = actions.add_parser(what, help=labels[what])
        action.add_argument(
            "state", choices=list(states), metavar="ZUSTAND", help=", ".join(states)
        )
    actions.add_parser("reset", help="alles wieder normal")

    inputs = commands.add_parser(
        "inputs",
        help="Schalter, USV und Netzwächter am Raspberry Pi ablesen, zum Verdrahten",
        description="Liest GPIO 22, 11 und 26 direkt. Läuft der Dienst mit echter Hardware, "
        "vorher stoppen: sudo systemctl stop reifeos",
    )
    inputs.add_argument(
        "--watch",
        dest="interval",
        nargs="?",
        const=0.5,
        type=_seconds,
        metavar="SEKUNDEN",
        help="immer wieder ablesen und jede Änderung zeigen, bis Ctrl+C (Standard alle 0,5 s)",
    )
    buzzer = commands.add_parser(
        "buzzer",
        help="eine Tonfolge auf dem Summer am Raspberry Pi spielen",
        description="Spielt die Tonfolge aus den Einstellungen (Standard: short) an GPIO 13. "
        "Läuft der Dienst mit echter Hardware, vorher stoppen: sudo systemctl stop reifeos",
    )
    buzzer.add_argument("pattern", nargs="?", default="short", metavar="TONFOLGE")
    events = commands.add_parser(
        "events",
        help="die letzten Ereignisse aus der Datenbank: Alarme, Warnungen, Meldungen",
    )
    events.add_argument(
        "--limit", type=_count, default=20, metavar="N", help="wie viele (Standard 20)"
    )


def _run(settings: Settings, config: Path | None) -> int:
    from reifeos.service import run

    use_language(stored_language(settings.database_path))
    setup_logging(settings.log_level)
    if config is None and DEFAULT_CONFIG_PATH.is_file():
        config = DEFAULT_CONFIG_PATH
    try:
        asyncio.run(run(settings, config_file=config))
    except HardwareUnavailableError as exc:
        # e.g. the relay lines are still held by `reifeos relay`: worth a restart, unlike
        # a config error (parts that do not fit together are refused when it is loaded)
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
    phases = ", ".join(
        f"{name} ({count} {'Phase' if count == 1 else 'Phasen'})"
        for name, count in report.programs.items()
    )
    print(f"  Reifeprogramme: {len(report.programs)}: {phases or '-'}")
    print(f"  Einstellungen:  {len(report.settings)} Gruppen")
    print(f"  Kalibrierungen: {', '.join(report.calibrations) or '-'}")
    if history:
        print(
            f"  Verlauf:        {report.measurements} Messwerte, {report.weights} Gewichte, "
            f"{report.relay_changes} Relaiswechsel"
        )
    if report.program_run:
        print(f"  Laufendes Reifeprogramm: {report.program_run}")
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


def _display(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import displaytest

    hw = settings.hardware
    ok = displaytest.run(hw.display_port, hw.display_baudrate, watch=args.watch, out=sys.stdout)
    return EXIT_OK if ok else EXIT_FAILURE


def _camera(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import cameratest

    ok = cameratest.run(settings, output=args.output, list_only=args.list, out=sys.stdout)
    return EXIT_OK if ok else EXIT_FAILURE


def _sensor(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import sensortest

    ok = sensortest.run(settings, interval=args.interval, out=sys.stdout)
    return EXIT_OK if ok else EXIT_FAILURE


class CommandError(Exception):
    """A command cannot do its work; the message is printed for the user."""


def _probes(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import probetest
    from reifeos.db import calibrations
    from reifeos.hardware.mcp3204 import open_mcp3204

    if args.probes_action == "types":
        for line in probetest.type_lines():
            print(line)
        return EXIT_OK
    if args.probes_action == "set":
        return _probes_set(settings, args.channel, args.type)
    stored = {}
    try:
        conn = _open_database(settings, "probes", read_only=True)
        try:
            stored = calibrations.get_all(conn)
        finally:
            conn.close()
    except (CommandError, sqlite3.Error, ValueError) as exc:
        print(f"Hinweis: Fühlertypen nicht lesbar, nur Rohwerte. {exc}")
    hw = settings.hardware
    types = probetest.channel_types(stored, current_sensor=hw.current_sensor)
    print(f"MCP3204 an /dev/spidev{hw.spi_bus}.0 (Rohwert von 0 bis 4095)")
    adc = open_mcp3204(hw.spi_bus)
    ok = probetest.run(adc, types, interval=args.interval, out=sys.stdout)
    return EXIT_OK if ok else EXIT_FAILURE


def _scale(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import scaletest
    from reifeos.db import calibrations
    from reifeos.hardware.hx711 import open_scale, scale_calibration
    from reifeos.hardware.interfaces import SensorError

    if args.scale_action is None:
        stored = {}
        readable = True
        try:
            conn = _open_database(settings, "scale", read_only=True)
            try:
                stored = calibrations.get_all(conn)
            finally:
                conn.close()
        except (CommandError, sqlite3.Error, ValueError) as exc:
            readable = False
            print(f"Hinweis: Kalibrierung nicht lesbar, nur Rohwerte. {exc}")
        numbers = list(range(1, settings.hardware.scales + 1)) or [1, 2]
        scales = []
        try:
            for number in numbers:
                calibration, problem = scale_calibration(number, stored)
                if problem is not None and readable:
                    print(f"Hinweis: {problem}")
                scales.append((number, open_scale(number, calibration)))
        except HardwareUnavailableError as exc:
            for _, scale in scales:
                scale.close()
            raise CommandError(str(exc)) from None
        ok = scaletest.run(scales, interval=args.interval, out=sys.stdout)
        return EXIT_OK if ok else EXIT_FAILURE

    number = args.number
    device = f"scale_{number}"
    command = f"scale {args.scale_action} {number}"
    conn = _open_database(settings, command, read_only=False)
    try:
        previous = calibrations.get(conn, device)
        calibration, problem = scale_calibration(number, {device: previous} if previous else {})
        if problem is not None and args.scale_action == "tare":
            print(f"Hinweis: {problem}")
        try:
            scale = open_scale(number, calibration)
        except HardwareUnavailableError as exc:
            raise CommandError(str(exc)) from None
        try:
            if args.scale_action == "tare":
                new = scaletest.tare(scale, sys.stdout)
            else:
                new = scaletest.calibrate(scale, args.weight, ask=input, out=sys.stdout)
        except (KeyboardInterrupt, EOFError):
            print()
            raise CommandError("Abgebrochen, nichts gespeichert.") from None
        except (SensorError, scaletest.CalibrationError) as exc:
            raise CommandError(f"{exc} Nichts gespeichert.") from None
        finally:
            scale.close()
        with conn:
            calibrations.save(conn, device, new.stored(previous))
    except sqlite3.Error as exc:
        raise CommandError(f"{settings.database_path}: {exc}") from None
    finally:
        conn.close()
    print(f"Waage {number} gespeichert: {scaletest.describe_calibration(new)}.")
    print("Der Dienst übernimmt es beim nächsten Start: sudo systemctl restart reifeos")
    return EXIT_OK


def _probes_set(settings: Settings, channel: int, type_text: str) -> int:
    from reifeos import probetest
    from reifeos.db import calibrations
    from reifeos.hardware.mcp3204 import CURRENT_CHANNEL

    try:
        value = probetest.calibration_for(channel, type_text)
    except probetest.ProbeTypeError as exc:
        raise CommandError(str(exc)) from None
    device = f"meat_probe_{channel}"
    conn = _open_database(settings, f"probes set {channel} {type_text}", read_only=False)
    try:
        with conn:
            if value is None:
                calibrations.delete(conn, device)
            else:
                calibrations.save(conn, device, value)
    except sqlite3.Error as exc:
        raise CommandError(f"{settings.database_path}: {exc}") from None
    finally:
        conn.close()
    hw = settings.hardware
    if value is None:
        print(f"Kanal {channel}: kein Fühler mehr eingestellt.")
    else:
        print(f"Kanal {channel}: {value['name']} gespeichert.")
    is_current = value is not None and "mode" in value
    if is_current and not hw.current_sensor:
        print("Hinweis: Der Strom wird erst mit current_sensor = true unter [hardware] gemessen.")
    elif not is_current and value is not None:
        if channel == CURRENT_CHANNEL and hw.current_sensor:
            print(
                f"Hinweis: Mit current_sensor = true misst Kanal {CURRENT_CHANNEL} den Strom, "
                "dieser Fühler wird nicht gelesen."
            )
        elif channel > hw.meat_probes:
            print(
                f"Hinweis: Der Dienst liest nur Kanal 1 bis {hw.meat_probes} "
                f"(meat_probes = {hw.meat_probes} unter [hardware])."
            )
    print("Der Dienst übernimmt es beim Neustart: sudo systemctl restart reifeos")
    return EXIT_OK


def _open_database(settings: Settings, command: str, *, read_only: bool) -> sqlite3.Connection:
    """The service's database; :class:`CommandError` with a hint if it cannot be opened."""
    from reifeos.db.database import connect

    path = settings.database_path
    try:
        path.stat()
        if not read_only:
            path.open("r+b").close()
    except FileNotFoundError:
        raise CommandError(f"Keine Datenbank unter {path}, der Dienst legt sie an.") from None
    except PermissionError:
        raise CommandError(
            f"Keine Rechte für {path}, bitte als Dienstbenutzer aufrufen: "
            f"sudo -u reifeos reifeos {command}"
        ) from None
    try:
        return connect(path, read_only=read_only)
    except sqlite3.Error as exc:
        raise CommandError(f"{path} lässt sich nicht öffnen: {exc}") from None


def _climate(settings: Settings) -> int:
    from reifeos.control import describe, operation, program_commands
    from reifeos.control import settings as control_settings

    conn = _open_database(settings, "climate", read_only=True)
    try:
        setup = control_settings.load(conn)
        note = program_commands.running_note(conn)
        running = operation.is_running(conn)
    except sqlite3.Error as exc:
        print(f"reifeos: {settings.database_path} lässt sich nicht lesen: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    if not running:
        print("Die Regelung ist angehalten, die Relais sind aus (reifeos control start).")
    for line in describe.describe(setup):
        print(line)
    if note is not None:
        print(f"Hinweis: {note}")
    return EXIT_OK


def _program(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos.control import program_commands

    action = args.program_action
    conn = _open_database(
        settings, f"program {action}", read_only=action in {"list", "show", "status"}
    )
    try:
        if action == "list":
            lines = program_commands.list_lines(conn)
        elif action == "show":
            lines = program_commands.show_lines(conn, args.name)
        elif action == "start":
            lines = program_commands.start(conn, args.name, args.phase, args.hour)
        elif action == "stop":
            lines = program_commands.stop(conn)
        else:
            lines = program_commands.status_lines(conn)
    except program_commands.ProgramCommandError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    except sqlite3.Error as exc:
        print(f"reifeos: {settings.database_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    for line in lines:
        print(line)
    return EXIT_OK


def _control(settings: Settings, action: str | None) -> int:
    from reifeos.control import operation

    command = f"control {action}" if action else "control"
    conn = _open_database(settings, command, read_only=action is None)
    try:
        if action is None:
            lines = ["Die Regelung läuft."]
            if not operation.is_running(conn):
                lines = [
                    "Die Regelung ist angehalten, die Relais sind aus.",
                    "Starten mit: sudo -u reifeos reifeos control start",
                ]
        else:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if action == "start":
                    operation.start(conn)
                    stopped = None
                else:
                    stopped = operation.stop(conn)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            if action == "start":
                lines = ["Regelung gestartet."]
            else:
                lines = [
                    "Regelung angehalten: die Relais gehen aus, Licht-Taste und Schalter "
                    "wirken weiter."
                ]
                if stopped is not None:
                    lines.append(f"Das Reifeprogramm „{stopped.program_name}“ ist mit angehalten.")
            lines.append("Der laufende Dienst übernimmt es innerhalb von 10 s.")
    except sqlite3.Error as exc:
        print(f"reifeos: {settings.database_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    for line in lines:
        print(line)
    return EXIT_OK


def _settings(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos.control import edit, program_commands

    command = f"settings {args.settings_action}"
    conn = _open_database(settings, command, read_only=args.settings_action == "show")
    try:
        if args.settings_action == "show":
            print(edit.show(conn, args.key))
            return EXIT_OK
        new = edit.update(conn, args.key, args.change)
        note = program_commands.running_note(conn) if args.key in {"climate", "timers"} else None
    except edit.EditError as exc:
        print(f"reifeos: nicht geändert: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    except sqlite3.Error as exc:
        print(f"reifeos: {settings.database_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    print(new.model_dump_json(indent=2))
    print("Gespeichert. Der Dienst übernimmt es beim Neustart: sudo systemctl restart reifeos")
    if note is not None:
        print(f"Hinweis: {note}")
    return EXIT_OK


def _simulate(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos.hardware.simulator_control import CONTROL_FILENAME, SimulatorControlError
    from reifeos.iotest import control_lines, simulate

    path = settings.state_dir / CONTROL_FILENAME
    what = args.simulate_what
    try:
        control = simulate(path, what, getattr(args, "state", None))
    except PermissionError:
        raise CommandError(
            f"Keine Rechte für {path}, bitte als Dienstbenutzer aufrufen: "
            "sudo -u reifeos reifeos simulate ..."
        ) from None
    except (SimulatorControlError, OSError) as exc:
        raise CommandError(str(exc)) from None
    print("Simulierter Schrank:" if what is None else "Simulierter Schrank, jetzt:")
    for line in control_lines(control, settings.simulator.compressor_fault):
        print(line)
    if not settings.hardware.simulated:
        print(
            "Hinweis: Der Dienst läuft mit echter Hardware (backend), das gilt erst im Simulator."
        )
    elif what is not None:
        print("Der laufende Dienst übernimmt es in unter einer Sekunde.")
    return EXIT_OK


def _inputs(args: argparse.Namespace) -> int:
    from reifeos import iotest

    try:
        iotest.watch_inputs(interval=args.interval, out=sys.stdout)
    except HardwareUnavailableError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK


def _buzzer(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos import iotest
    from reifeos.control import settings as control_settings
    from reifeos.control.monitoring_settings import BuzzerSettings

    buzzer: BuzzerSettings | None = None
    try:
        conn = _open_database(settings, "buzzer", read_only=True)
    except CommandError:
        print("Einstellungen nicht lesbar, es gelten die Standard-Tonfolgen.")
    else:
        try:
            buzzer = control_settings.load(conn).buzzer
        finally:
            conn.close()
    patterns = (buzzer or BuzzerSettings()).patterns
    if args.pattern not in patterns:
        known = ", ".join(sorted(patterns))
        raise CommandError(f"Keine Tonfolge {args.pattern!r}, vorhanden: {known}")
    try:
        iotest.play(patterns[args.pattern].pattern(), sys.stdout)
    except HardwareUnavailableError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK


SEVERITY_NAMES = {"info": "Info", "warning": "Warnung", "alarm": "Alarm"}


def _events(settings: Settings, args: argparse.Namespace) -> int:
    from datetime import datetime

    from reifeos.db import history

    conn = _open_database(settings, "events", read_only=True)
    try:
        events = history.events(conn, limit=args.limit)
    finally:
        conn.close()
    if not events:
        print("Noch keine Ereignisse.")
    for event in reversed(events):  # the oldest first, like a log
        at = datetime.fromtimestamp(event.ts)
        severity = SEVERITY_NAMES.get(event.severity, event.severity)
        text = f"{at:%d.%m. %H:%M:%S}  {severity:<7}  {event.kind}"
        print(f"{text}: {event.message}" if event.message else text)
    return EXIT_OK


def _password(settings: Settings, args: argparse.Namespace) -> int:
    import getpass

    from reifeos import passwords
    from reifeos.db import auth, history, users

    conn = _open_database(settings, "password", read_only=False)
    try:
        everyone = users.all_users(conn)
        user = everyone[0] if len(everyone) == 1 else None
        if args.name is not None:
            user = users.find(conn, args.name)
            if user is None and (everyone or users.name_key(args.name) != users.FIRST_NAME):
                names = ", ".join(u.name for u in everyone) or users.FIRST_NAME
                print(
                    f"reifeos: Einen Benutzer „{args.name}“ gibt es nicht. Es gibt: {names}.",
                    file=sys.stderr,
                )
                return EXIT_FAILURE
        elif len(everyone) > 1:
            names = ", ".join(f"{u.name} ({u.role.label})" for u in everyone)
            print(
                f"reifeos: Es gibt mehrere Benutzer: {names}. Bitte einen angeben, zum "
                f"Beispiel: reifeos password '{everyone[0].name}'",
                file=sys.stderr,
            )
            return EXIT_FAILURE
        try:
            password = getpass.getpass("Neues Passwort: ")
            problem = passwords.problem(password)
            if problem is None and getpass.getpass("Noch einmal: ") != password:
                problem = "Die beiden Eingaben sind verschieden."
        except (EOFError, KeyboardInterrupt):
            print()
            problem = "Abgebrochen."
        if problem is not None:
            print(f"reifeos: {problem} Das Passwort bleibt, wie es war.", file=sys.stderr)
            return EXIT_FAILURE
        hashed = passwords.hash_password(password)
        conn.execute("BEGIN IMMEDIATE")
        try:
            if user is None:
                ended = 0
                added = users.add_first(conn, hashed)
                if added is None:  # the service was faster
                    raise sqlite3.IntegrityError("Inzwischen gibt es einen Benutzer.")
                name = added.name
            else:
                name = user.name
                users.set_password(conn, user.id, hashed)
                ended = auth.delete_sessions(conn, user.id)
            history.add_event(
                conn,
                "password_set",
                "info",
                f"Passwort von „{name}“ auf dem Pi gesetzt (reifeos password)"
                + ("" if ended == 0 else f", {ended} Sitzung(en) beendet"),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    except sqlite3.Error as exc:
        print(f"reifeos: {settings.database_path}: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    if user is None:
        print(f"Passwort gesetzt. Damit kann sich „{name}“ jetzt anmelden.")
    else:
        print(f"Passwort von „{name}“ geändert, {ended} Browser abgemeldet.")
    return EXIT_OK


def _show_config(settings: Settings) -> int:
    print(settings.model_dump_json(indent=2))
    print(f"# Datenbank: {settings.database_path}")
    return EXIT_OK


def _moment(text: str) -> float:
    """A local time on the command line: 2026-10-26, 2026-10-26 16:20 or ISO 8601."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        raise argparse.ArgumentTypeError(
            f'keine Zeit: {text!r} (so: 2026-10-26 oder "2026-10-26 16:20")'
        ) from None


def _add_compare_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    from reifeos.piager_compare import TOLERANCE_S

    compare = commands.add_parser(
        "compare-piager",
        help="Regelung mit der Aufzeichnung in einer Pi-Ager-Kopie vergleichen (Freigabe 1)",
        description="Spielt die Messwerte aus einer Kopie der Pi-Ager-Datenbank in die "
        "ReifeOS-Regelung ein und vergleicht deren Schaltentscheidungen mit den "
        "aufgezeichneten Relaiswechseln. Liest nur die Kopie, braucht weder den Dienst noch "
        "die ReifeOS-Datenbank. Rückgabe 1, wenn eine Abweichung nicht erklärt ist.",
    )
    compare.add_argument("source", type=Path, metavar="KOPIE", help="Kopie von pi-ager.sqlite3")
    compare.add_argument(
        "--from",
        dest="start",
        type=_moment,
        metavar="ZEIT",
        help='Beginn, z. B. 2026-10-26 oder "2026-10-26 16:20" (Standard: der letzte Start '
        "von Pi-Ager oder die letzte Änderung seiner Einstellungen)",
    )
    compare.add_argument(
        "--to", dest="end", type=_moment, metavar="ZEIT", help="Ende (Standard: letzter Messwert)"
    )
    compare.add_argument(
        "--tolerance",
        type=_seconds,
        default=TOLERANCE_S,
        metavar="SEKUNDEN",
        help=f"so lange dürfen die Relais verschieden sein (Standard: {round(TOLERANCE_S)})",
    )
    compare.add_argument("--all", action="store_true", help="jede Abweichung einzeln zeigen")


def _compare_piager(args: argparse.Namespace) -> int:
    from reifeos.piager_compare import CompareError, compare, report

    print(
        f"Spiele die Aufzeichnung aus {args.source} ein (auf dem Pi einige Minuten) ...",
        file=sys.stderr,
    )
    try:
        recording, result = compare(args.source, args.start, args.end, tolerance_s=args.tolerance)
    except CompareError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    for line in report(recording, result, tolerance_s=args.tolerance, every_deviation=args.all):
        print(line)
    return EXIT_FAILURE if result.unexplained else EXIT_OK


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
        return _run(settings, args.config)
    if settings.hardware.demo and args.command not in {"update", "database", "restore"}:
        print(
            "Hinweis: Der Demo-Modus ist an. Einstellungen und Daten hier gehören zur Demo und "
            f"sind weg, sobald er aus ist ({settings.state_dir}).",
            file=sys.stderr,
        )
    if args.command == "import-piager":
        return _import_piager(settings, args.source, history=not args.no_history)
    if args.command == "compare-piager":
        return _compare_piager(args)
    if args.command == "relay":
        return _relay(settings, args)
    if args.command == "sensor":
        return _sensor(settings, args)
    if args.command == "inputs":
        return _inputs(args)
    if args.command == "display":
        return _display(settings, args)
    if args.command == "camera":
        return _camera(settings, args)
    if args.command == "update":
        return update_cli.update_command(settings, args.config, args)
    if args.command == "database":
        return update_cli.database_command(settings, args)
    if args.command == "restore":
        return restore_cli.restore_command(settings, args.config, args)
    try:
        if args.command == "control":
            return _control(settings, args.action)
        if args.command == "probes":
            return _probes(settings, args)
        if args.command == "scale":
            return _scale(settings, args)
        if args.command == "simulate":
            return _simulate(settings, args)
        if args.command == "buzzer":
            return _buzzer(settings, args)
        if args.command == "climate":
            return _climate(settings)
        if args.command == "settings":
            return _settings(settings, args)
        if args.command == "program":
            return _program(settings, args)
        if args.command == "events":
            return _events(settings, args)
        if args.command == "password":
            return _password(settings, args)
    except CommandError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    return _show_config(settings)
