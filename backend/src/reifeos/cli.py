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
from reifeos.hardware import HardwareUnavailableError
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
    return parser


def _run(settings: Settings) -> int:
    from reifeos.service import run

    setup_logging(settings.log_level)
    try:
        asyncio.run(run(settings))
    except HardwareUnavailableError as exc:
        logger.critical("%s", exc)
        return EXIT_CONFIG
    except OSError as exc:
        logger.critical("Cannot start: %s", exc)
        return EXIT_FAILURE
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
    return _show_config(settings)
