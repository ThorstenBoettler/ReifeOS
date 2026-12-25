# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos restore`` (0.17.0): the parts of putting back a backup that run without the
service. The browser starts them; by hand only ``undo`` is of use."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from reifeos.config import DEFAULT_CONFIG_PATH, Settings
from reifeos.logsetup import setup_logging, stored_language, use_language
from reifeos.restore.folder import RestoreFolder

EXIT_OK = 0
EXIT_FAILURE = 1


def add_parsers(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    restore = commands.add_parser(
        "restore",
        help="nach dem Einspielen eines Backups zum Stand von vorher zurück",
        description="Ein Backup spielt man im Browser ein, unter „System“. Der Stand von vorher "
        "bleibt danach auf dem Pi, bis zum nächsten Einspielen. So kommt er zurück: "
        "sudo systemctl stop reifeos; sudo -u reifeos reifeos restore undo; "
        "sudo systemctl start reifeos",
    )
    actions = restore.add_subparsers(dest="restore_action", metavar="AKTION", required=True)
    undo = actions.add_parser("undo", help="Datenbank und Zugangsdaten von vorher zurückholen")
    undo.add_argument("--job", type=int, help=argparse.SUPPRESS)
    run = actions.add_parser(
        "run", help="das Einspielen selbst (läuft sonst in der Unit reifeos-restore)"
    )
    run.add_argument(
        "--with-config", action="store_true", help="auch die Konfiguration aus dem Backup nehmen"
    )
    swap = actions.add_parser(
        "swap", help="nur die Daten tauschen (Teil von run, bei gestopptem Dienst)"
    )
    swap.add_argument("--job", type=int, required=True, help=argparse.SUPPRESS)


def restore_command(settings: Settings, config: Path | None, args: argparse.Namespace) -> int:
    from reifeos.restore.archive import RestoreError
    from reifeos.restore.swap import swap, undo

    if args.restore_action == "run":
        return _run(settings, config or DEFAULT_CONFIG_PATH, with_config=args.with_config)
    use_language(stored_language(settings.database_path))
    setup_logging(settings.log_level)
    folder = RestoreFolder(settings.data_dir)
    by_hand = args.job is None
    if by_hand and (why := _not_now()):
        print(f"reifeos: {why}", file=sys.stderr)
        return EXIT_FAILURE
    try:
        if args.restore_action == "swap":
            swap(folder, args.job)
            print("Backup eingespielt")
        elif undo(folder, args.job):
            print("Stand von vor dem Einspielen zurückgeholt")
        elif by_hand:
            print("reifeos: Es gibt keinen Stand von vorher.", file=sys.stderr)
            return EXIT_FAILURE
    except RestoreError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK


def _not_now() -> str:
    """Why a person cannot go back by hand right now, ``""`` if it is fine."""
    if os.geteuid() == 0:
        # what root creates beside the database, the service could not open
        return "Bitte mit sudo -u reifeos statt sudo aufrufen."
    try:
        done = subprocess.run(
            ["systemctl", "is-active", "--quiet", "reifeos.service"], check=False, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""  # no systemd here
    if done.returncode == 0:
        return "Bitte zuerst den Dienst anhalten: sudo systemctl stop reifeos"
    return ""


def _run(settings: Settings, config_file: Path, *, with_config: bool) -> int:
    from reifeos.restore.job import RestoreJob
    from reifeos.restore.status import RestoreStage
    from reifeos.update.system import AlreadyRunningError

    if os.geteuid() != 0:
        print("reifeos: Das Einspielen braucht root", file=sys.stderr)
        return EXIT_FAILURE
    use_language(stored_language(settings.database_path))
    setup_logging(settings.log_level)
    try:
        status = RestoreJob(settings, config_file).run(with_config=with_config)
    except AlreadyRunningError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK if status.stage is RestoreStage.DONE else EXIT_FAILURE
