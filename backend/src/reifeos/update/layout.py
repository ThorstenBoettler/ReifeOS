# SPDX-License-Identifier: GPL-3.0-only
"""Where the installed versions live (step 5.2).

Each version has its own Python environment, ``/opt/reifeos/versions/<version>``, and
``/opt/reifeos/current`` points to the one that runs: the systemd units start
``/opt/reifeos/current/bin/reifeos``. So a new version can be installed while the old one
runs, and switching (or going back) is replacing one symlink.

Up to 0.7.0 there was only ``/opt/reifeos/venv``; once a version from ``versions/`` runs,
it becomes a symlink to ``current``, so commands written down with the old path still work.

``install.sh`` uses this module too (``python -m reifeos.update.layout``), with the
Python of the version it just installed.
"""

import argparse
import contextlib
import re
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Final

PREFIX: Final = Path("/opt/reifeos")
_NAME: Final = re.compile(r"^[0-9][0-9A-Za-z.+_-]{0,63}$")
"""A version as a folder name: digits first, no slash, no dots alone."""


class LayoutError(Exception):
    """The installation does not look as expected; ``str()`` says why, in German."""


def valid_name(version: str) -> bool:
    return bool(_NAME.match(version)) and ".." not in version


class Layout:
    def __init__(self, prefix: Path = PREFIX) -> None:
        self.prefix = prefix

    @property
    def versions(self) -> Path:
        return self.prefix / "versions"

    @property
    def current_link(self) -> Path:
        return self.prefix / "current"

    @property
    def legacy(self) -> Path:
        """The one environment of the versions before 0.8.0."""
        return self.prefix / "venv"

    def version_dir(self, version: str) -> Path:
        if not valid_name(version):
            raise LayoutError(f"„{version}“ ist keine gültige Versionsnummer")
        return self.versions / version

    def current_version(self) -> str | None:
        """The version ``current`` points to; ``None`` without (an installation before
        0.8.0, or a checkout)."""
        try:
            target = self.current_link.readlink()
        except OSError:
            return None
        name = target.name
        if target.parent.name != "versions" or not valid_name(name):
            return None
        return name if (self.versions / name).is_dir() else None

    def version_of(self, prefix: Path) -> str | None:
        """Which installed version the Python environment ``prefix`` is (``sys.prefix`` of
        a running program); ``None`` if it is none of them."""
        try:
            resolved = prefix.resolve()
            versions = self.versions.resolve()
        except OSError:
            return None
        if resolved.parent != versions or not valid_name(resolved.name):
            return None
        return resolved.name

    def installed(self) -> list[str]:
        try:
            entries = list(self.versions.iterdir())
        except OSError:
            return []
        return sorted(
            entry.name
            for entry in entries
            if entry.is_dir() and not entry.is_symlink() and valid_name(entry.name)
        )

    def switch(self, version: str) -> None:
        """Let ``current`` point to ``version`` in one step (a symlink replaced by rename)."""
        target = self.version_dir(version)
        if not (target / "bin" / "reifeos").exists():
            raise LayoutError(f"{target} ist keine vollständige ReifeOS-Installation")
        tmp = self.prefix / ".current.new"
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()
        tmp.symlink_to(f"versions/{version}")
        tmp.replace(self.current_link)

    def remove(self, version: str) -> bool:
        """Delete an installed version, never the one that runs."""
        if version == self.current_version():
            raise LayoutError(f"ReifeOS {version} läuft gerade und bleibt")
        target = self.version_dir(version)
        if not target.exists():
            return False
        shutil.rmtree(target)
        return True

    def prune(self, keep: Iterable[str]) -> list[str]:
        """Delete every installed version except ``keep`` and the current one."""
        keeping = {*keep, self.current_version()}
        removed = []
        for version in self.installed():
            if version not in keeping:
                shutil.rmtree(self.versions / version)
                removed.append(version)
        return removed

    def replace_legacy(self) -> bool:
        """Remove the environment of the versions before 0.8.0 and leave a symlink to
        ``current`` in its place. Only once ``current`` exists, so something always runs."""
        if self.current_version() is None:
            return False
        removed = False
        if self.legacy.is_dir() and not self.legacy.is_symlink():
            shutil.rmtree(self.legacy)
            removed = True
        if not self.legacy.is_symlink() and not self.legacy.exists():
            self.legacy.symlink_to("current")
        return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reifeos.update.layout",
        description="Installierte ReifeOS-Versionen unter /opt/reifeos (für install.sh).",
    )
    parser.add_argument("--prefix", type=Path, default=PREFIX)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("current", help="welche Version läuft")
    switch = commands.add_parser("switch", help="auf eine installierte Version umschalten")
    switch.add_argument("version")
    prune = commands.add_parser(
        "prune", help="alle Versionen außer diesen und der laufenden löschen"
    )
    prune.add_argument("keep", nargs="*")
    commands.add_parser("legacy", help="/opt/reifeos/venv durch einen Verweis ersetzen")
    args = parser.parse_args(argv)

    layout = Layout(args.prefix)
    try:
        if args.command == "current":
            print(layout.current_version() or "")
        elif args.command == "switch":
            layout.switch(args.version)
        elif args.command == "prune":
            for version in layout.prune(args.keep):
                print(f"ReifeOS {version} gelöscht")
        elif args.command == "legacy" and layout.replace_legacy():
            print(f"{layout.legacy} gelöscht, jetzt ein Verweis auf {layout.current_link}")
    except (LayoutError, OSError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
