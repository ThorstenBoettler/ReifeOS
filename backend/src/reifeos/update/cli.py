# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos update`` and ``reifeos database`` (step 5.2)."""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from reifeos import __version__
from reifeos.config import DEFAULT_CONFIG_PATH, Settings
from reifeos.logsetup import setup_logging, stored_language, use_language
from reifeos.update.layout import Layout
from reifeos.update.status import STATUS_FILE, Stage, read_status

EXIT_OK = 0
EXIT_FAILURE = 1


def add_parsers(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    update = commands.add_parser(
        "update",
        help="neue ReifeOS-Version von GitHub installieren",
        description="Neue Versionen kommen als Release von GitHub. Das Update installiert sie "
        "neben der laufenden, hält die Regelung ein bis zwei Minuten an, sichert die "
        "Datenbank und schaltet um. Läuft die neue Version nicht, kommt die alte mit der "
        "Datenbank von vorher zurück.",
    )
    actions = update.add_subparsers(dest="update_action", metavar="AKTION", required=True)
    actions.add_parser("status", help="laufende und installierte Versionen, letztes Update")
    actions.add_parser("check", help="auf GitHub nach der neuesten Version sehen")
    for name, text in (
        ("install", "Update starten (mit sudo) und verfolgen, bis es fertig ist"),
        ("run", "das Update selbst (läuft sonst in der Unit reifeos-update)"),
    ):
        action = actions.add_parser(name, help=text)
        action.add_argument(
            "version", nargs="?", metavar="VERSION", help="z. B. 0.8.1 (Standard: die neueste)"
        )
        action.add_argument(
            "--file",
            type=Path,
            metavar="DATEI",
            help="diese Update-Datei (reifeos-X.Y.Z-update.tar.gz) statt von GitHub laden",
        )
        action.add_argument(
            "--simulate-failure",
            action="store_true",
            help="nach dem Start der neuen Version absichtlich scheitern (Rückfall ausprobieren)",
        )

    database = commands.add_parser(
        "database",
        help="Datenbank sichern, zurückspielen oder auf den Stand bringen",
        description="Als Benutzer des Dienstes ausführen: sudo -u reifeos reifeos database ...",
    )
    steps = database.add_subparsers(dest="database_action", metavar="AKTION", required=True)
    save = steps.add_parser("backup", help="geprüfte Kopie anlegen (auch im Betrieb)")
    save.add_argument("target", type=Path, metavar="DATEI")
    put_back = steps.add_parser(
        "restore", help="die Datenbank durch eine Kopie ersetzen (nur bei gestopptem Dienst)"
    )
    put_back.add_argument("source", type=Path, metavar="DATEI")
    steps.add_parser("migrate", help="die Datenbank auf den Stand dieser Version bringen")


def database_command(settings: Settings, args: argparse.Namespace) -> int:
    from reifeos.update.database import DatabaseStepError, bring_up_to_date, put_back, save

    database = settings.database_path
    try:
        if args.database_action == "backup":
            version = save(database, args.target)
            print(f"{database} gesichert nach {args.target} (Schema-Version {version})")
        elif args.database_action == "restore":
            version = put_back(database, args.source)
            print(f"{database} aus {args.source} zurückgespielt (Schema-Version {version})")
        else:
            before, after = bring_up_to_date(database)
            if before == after:
                print(f"{database}: Schema-Version {after}, nichts zu tun")
            else:
                print(f"{database}: Schema-Version {before} -> {after}")
    except DatabaseStepError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK


def _show_status(layout: Layout) -> int:
    current = layout.current_version()
    print(f"Läuft:        ReifeOS {__version__}")
    if current is None:
        print(f"Installiert:  nicht unter {layout.versions} (Updates gehen erst nach einer")
        print("              Installation mit deploy.sh oder dem SD-Karten-Image ab 0.8.0)")
    else:
        others = [version for version in layout.installed() if version != current]
        print(f"Aktiv:        {layout.version_dir(current)}")
        print(f"Daneben:      {', '.join(others) or '-'}")
    status = read_status(STATUS_FILE)
    if status is None:
        print("Letztes Update: noch keines")
    else:
        when = time.strftime("%d.%m.%Y %H:%M", time.localtime(status.updated_at))
        print(f"Letztes Update: {when}, {status.stage.value}: {status.message}")
    return EXIT_OK


def _check(settings: Settings) -> int:
    from reifeos.update.releases import ReleaseError, Releases
    from reifeos.update.versions import is_newer

    try:
        release = Releases(settings.update.repository).latest()
    except ReleaseError as exc:
        print(f"reifeos: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    print(f"Neueste Version: {release.version} ({release.published_at}) {release.url}")
    if release.asset is None:
        print("Sie hat (noch) keine Update-Datei.")
    elif is_newer(release.version, __version__):
        print(f"Neuer als {__version__}: sudo reifeos update install {release.version}")
    else:
        print(f"ReifeOS {__version__} ist auf dem neuesten Stand.")
    return EXIT_OK


def _follow(since: int) -> int:
    """Print the steps of the update that started at ``since`` or later, until it ends."""
    seen = ""
    try:
        while True:
            status = read_status(STATUS_FILE)
            if status is not None and status.started_at >= since:
                if status.message != seen:
                    print(f"{time.strftime('%H:%M:%S')}  {status.message}", flush=True)
                    seen = status.message
                if status.stage.final:
                    return EXIT_OK if status.stage is Stage.DONE else EXIT_FAILURE
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nDas Update läuft im Hintergrund weiter: journalctl -u reifeos-update -f")
        return EXIT_FAILURE


def update_command(settings: Settings, config: Path | None, args: argparse.Namespace) -> int:
    from reifeos.update.job import UpdateJob, UpdateRequest
    from reifeos.update.launch import own_program, systemd_run_args
    from reifeos.update.system import AlreadyRunningError

    layout = Layout()
    if args.update_action == "status":
        return _show_status(layout)
    if args.update_action == "check":
        return _check(settings)
    if os.geteuid() != 0:
        print("reifeos: Das Update braucht root: sudo reifeos update ...", file=sys.stderr)
        return EXIT_FAILURE
    config_file = config or DEFAULT_CONFIG_PATH
    file = None if args.file is None else args.file.resolve()
    if file is not None and not file.is_file():
        print(f"reifeos: {file} gibt es nicht", file=sys.stderr)
        return EXIT_FAILURE
    if args.update_action == "run":
        use_language(stored_language(settings.database_path))
        setup_logging(settings.log_level)
        job = UpdateJob(settings, config_file)
        request = UpdateRequest(args.version, file, args.simulate_failure)
        try:
            status = job.run(request)
        except AlreadyRunningError as exc:
            print(f"reifeos: {exc}", file=sys.stderr)
            return EXIT_FAILURE
        return EXIT_OK if status.stage is Stage.DONE else EXIT_FAILURE

    since = int(time.time())
    command = systemd_run_args(
        own_program(),
        config_file,
        version=args.version,
        file=file,
        simulate_failure=args.simulate_failure,
    )
    done = subprocess.run(command, check=False)
    if done.returncode != 0:
        print("reifeos: Das Update ließ sich nicht starten (läuft schon eins?)", file=sys.stderr)
        return EXIT_FAILURE
    print("Update gestartet, Protokoll: journalctl -u reifeos-update -f", flush=True)
    return _follow(since)
