# SPDX-License-Identifier: GPL-3.0-only
"""The update file of a release (step 5.2).

``reifeos-<version>-update.tar.gz`` holds one folder ``reifeos-<version>/`` with

- ``manifest.json``: format, version and the SHA-256 of every other file,
- the ReifeOS package (``reifeos-<version>-py3-none-any.whl``, with the web pages),
- ``requirements.txt``: the exact dependencies with their hashes (from ``uv.lock``),
- ``deploy/``: ``install.sh`` and the files it installs (systemd units and the like).

The release workflow builds it with ``python -m reifeos.update.bundle``. On the Pi,
:func:`unpack` refuses an archive with anything unexpected in it: links, files outside
its folder, files the manifest does not list, or a file whose checksum does not match.
"""

import argparse
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Final

from reifeos.update.versions import is_version

FORMAT: Final = 1
MANIFEST: Final = "manifest.json"
REQUIREMENTS: Final = "requirements.txt"
DEPLOY: Final = "deploy"
INSTALL_SCRIPT: Final = "install.sh"
SKIPPED_DEPLOY_FILES: Final = frozenset({"deploy.sh"})
"""Runs on the PC, not on the Pi."""
MAX_BUNDLE_BYTES: Final = 64 * 1024 * 1024
MAX_UNPACKED_BYTES: Final = 160 * 1024 * 1024
MAX_MEMBERS: Final = 400
_CHUNK: Final = 1024 * 1024


class BundleError(Exception):
    """Not a usable update file; ``str()`` says why, in German."""


def bundle_name(version: str) -> str:
    return f"reifeos-{version}-update.tar.gz"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class Bundle:
    """An unpacked and checked update file."""

    root: Path
    version: str
    wheel: Path
    requirements: Path

    @property
    def deploy(self) -> Path:
        return self.root / DEPLOY

    @property
    def install_script(self) -> Path:
        return self.deploy / INSTALL_SCRIPT


def create(
    out_dir: Path, *, version: str, wheel: Path, requirements: Path, deploy_dir: Path
) -> Path:
    """Pack the update file for ``version`` into ``out_dir``; returns its path."""
    if not is_version(version):
        raise BundleError(f"„{version}“ ist keine Versionsnummer (X.Y.Z)")
    if not wheel.name.startswith(f"reifeos-{version}-") or wheel.suffix != ".whl":
        raise BundleError(f"{wheel.name} ist nicht das ReifeOS-Paket für {version}")
    files: dict[str, Path] = {wheel.name: wheel, REQUIREMENTS: requirements}
    for path in sorted(deploy_dir.iterdir()):
        if path.is_file() and path.name not in SKIPPED_DEPLOY_FILES:
            files[f"{DEPLOY}/{path.name}"] = path
    if f"{DEPLOY}/{INSTALL_SCRIPT}" not in files:
        raise BundleError(f"{deploy_dir}/{INSTALL_SCRIPT} fehlt")
    created = int(time.time())
    manifest = {
        "format": FORMAT,
        "version": version,
        "created_at": created,
        "files": {name: sha256_of(path) for name, path in files.items()},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / bundle_name(version)
    top = f"reifeos-{version}"
    with tarfile.open(target, "w:gz") as archive:
        data = json.dumps(manifest, indent=2).encode()
        info = tarfile.TarInfo(f"{top}/{MANIFEST}")
        info.size, info.mtime, info.mode = len(data), created, 0o644
        archive.addfile(info, io.BytesIO(data))
        for name, path in files.items():
            info = archive.gettarinfo(str(path), f"{top}/{name}")
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            with path.open("rb") as file:
                archive.addfile(info, file)
    return target


def _check_members(archive: tarfile.TarFile) -> str:
    """The name of the one top folder; refuses links, devices and oversized archives."""
    members = archive.getmembers()
    if len(members) > MAX_MEMBERS:
        raise BundleError(f"Die Update-Datei hat zu viele Einträge ({len(members)})")
    total = 0
    tops = set()
    for member in members:
        if not (member.isfile() or member.isdir()):
            raise BundleError(f"Unerwarteter Eintrag in der Update-Datei: {member.name}")
        path = PurePosixPath(member.name)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise BundleError(f"Unerwarteter Pfad in der Update-Datei: {member.name}")
        tops.add(path.parts[0])
        total += member.size
    if total > MAX_UNPACKED_BYTES:
        raise BundleError("Die Update-Datei ist ausgepackt zu groß")
    if len(tops) != 1:
        raise BundleError("Die Update-Datei muss genau einen Ordner enthalten")
    top = tops.pop()
    if not re.fullmatch(r"reifeos-[0-9][0-9A-Za-z.+-]*", top):
        raise BundleError(f"Unerwarteter Ordner in der Update-Datei: {top}")
    return top


def _manifest(root: Path) -> tuple[str, dict[str, str]]:
    try:
        data: Any = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BundleError(f"{MANIFEST} fehlt oder ist nicht lesbar: {exc}") from None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise BundleError(
            "Diese Update-Datei hat ein unbekanntes Format; bitte zuerst eine Version "
            "dazwischen installieren"
        )
    version = data.get("version")
    files = data.get("files")
    if not isinstance(version, str) or not is_version(version):
        raise BundleError(f"{MANIFEST} nennt keine gültige Version")
    if not isinstance(files, dict) or not all(
        isinstance(name, str) and isinstance(digest, str) for name, digest in files.items()
    ):
        raise BundleError(f"{MANIFEST} hat keine gültige Dateiliste")
    return version, files


def unpack(archive_path: Path, dest: Path) -> Bundle:
    """Unpack the update file into the empty or missing folder ``dest`` and check it."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, mode=0o700)
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            top = _check_members(archive)
            archive.extractall(dest, filter="data")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise BundleError(f"Die Update-Datei ist beschädigt: {exc}") from None
    root = dest / top
    version, files = _manifest(root)
    if top != f"reifeos-{version}":
        raise BundleError(f"Ordner {top} passt nicht zur Version {version}")
    found = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    found.discard(MANIFEST)
    if found != set(files):
        extra = sorted(found - set(files))
        missing = sorted(set(files) - found)
        raise BundleError(
            f"Die Dateien passen nicht zur Liste in {MANIFEST} "
            f"(zu viel: {', '.join(extra) or '-'}; fehlt: {', '.join(missing) or '-'})"
        )
    for name, digest in files.items():
        if sha256_of(root / name) != digest:
            raise BundleError(f"Prüfsumme von {name} stimmt nicht")
    wheels = [name for name in files if "/" not in name and name.endswith(".whl")]
    if len(wheels) != 1 or not wheels[0].startswith(f"reifeos-{version}-"):
        raise BundleError(f"Das ReifeOS-Paket für {version} fehlt in der Update-Datei")
    if REQUIREMENTS not in files or f"{DEPLOY}/{INSTALL_SCRIPT}" not in files:
        raise BundleError(f"{REQUIREMENTS} oder {DEPLOY}/{INSTALL_SCRIPT} fehlt")
    return Bundle(root, version, root / wheels[0], root / REQUIREMENTS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reifeos.update.bundle",
        description="Baut die Update-Datei einer ReifeOS-Version (für den Release).",
    )
    parser.add_argument("--version", required=True)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--requirements", type=Path, required=True)
    parser.add_argument("--deploy", type=Path, required=True, help="der Ordner backend/deploy")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        target = create(
            args.out,
            version=args.version,
            wheel=args.wheel,
            requirements=args.requirements,
            deploy_dir=args.deploy,
        )
        unpack(target, args.out / ".check")  # what the Pi will do with it
    except (BundleError, OSError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(args.out / ".check", ignore_errors=True)
    size = target.stat().st_size
    if size > MAX_BUNDLE_BYTES:
        print(f"Fehler: {target.name} ist mit {size} Byte zu groß", file=sys.stderr)
        return 1
    print(f"{target} ({size / 1_000_000:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
