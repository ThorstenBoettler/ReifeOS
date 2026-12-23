#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Lets the Raspberry Pi Imager offer its settings (user, SSH, WLAN) for the ReifeOS image.

Imager 2.x does not know how to customise an image file chosen with "Use custom" and so
offers no settings. A manifest file next to the image tells it (init_format). Imager
accepts the image there only as an absolute file:// URL, which is known only on the PC
where the image was unpacked.

On the PC, in the folder with the image (needs only Python 3):

    python3 imager-manifest.py

then double-click the .rpi-imager-manifest file, Imager opens with ReifeOS in its list.

image/build.sh creates the manifest with --create from the entry of the base image in the
official Raspberry Pi list: same devices, same way of customising. For a GitHub release,
--publish points it at the image on GitHub instead (step 5.2): then the manifest alone is
enough, Imager downloads the image itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import pathlib
import sys
import urllib.parse
import urllib.request
from collections.abc import Iterator
from typing import Any

OFFICIAL_LIST = "https://downloads.raspberrypi.com/os_list_imagingutility_v4.json"
SUFFIX = ".rpi-imager-manifest"
# Imager would offer to switch these on through raspi-config; ReifeOS sets the buses in
# config.txt itself, and i2c_arm would take GPIO 3, the heater relay.
INTERFACE_CAPABILITIES = {"i2c", "spi", "serial", "onewire", "usb_otg"}
CHUNK = 1 << 20


def os_entries(entries: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Every image entry of an Imager list, also those in sub-lists."""
    for entry in entries:
        if isinstance(entry.get("subitems"), list):
            yield from os_entries(entry["subitems"])
        elif "url" in entry:
            yield entry


def base_entry(official: dict[str, Any], base_url: str) -> dict[str, Any]:
    """The entry of the official list for the image ReifeOS was built on."""
    name = pathlib.PurePosixPath(urllib.parse.urlparse(base_url).path).name
    for entry in os_entries(official["os_list"]):
        if pathlib.PurePosixPath(urllib.parse.urlparse(entry["url"]).path).name == name:
            return entry
    raise LookupError(f"{name} steht nicht in der Liste des Raspberry Pi Imager")


def sha256_and_size(path: pathlib.Path, *, xz: bool = False) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    opener = lzma.open if xz else open
    with opener(path, "rb") as file:
        while chunk := file.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def create_manifest(
    official: dict[str, Any], base_url: str, image: pathlib.Path, version: str, release_date: str
) -> dict[str, Any]:
    """Manifest for the packed image; its url is still the bare file name."""
    base = base_entry(official, base_url)
    devices = base.get("devices", [])
    extract_sha256, extract_size = sha256_and_size(image, xz=True)
    download_sha256, download_size = sha256_and_size(image)
    entry: dict[str, Any] = {
        "name": f"ReifeOS {version}",
        "description": f"Steuerung für Reifeschränke, auf Basis von {base['name']}",
        "icon": base.get("icon", ""),
        "url": image.name,
        "extract_size": extract_size,
        "extract_sha256": extract_sha256,
        "image_download_size": download_size,
        "image_download_sha256": download_sha256,
        "release_date": release_date,
        "devices": devices,
        "init_format": base.get("init_format", "none"),
    }
    if "architecture" in base:
        entry["architecture"] = base["architecture"]
    capabilities = [c for c in base.get("capabilities", []) if c not in INTERFACE_CAPABILITIES]
    if capabilities:
        entry["capabilities"] = capabilities
    manifest: dict[str, Any] = {"os_list": [entry]}
    imager = official.get("imager", {})
    if "devices" in imager:
        manifest["imager"] = {
            "devices": [
                device
                for device in imager["devices"]
                if not device.get("tags") or set(device["tags"]) & set(devices)
            ]
        }
    return manifest


def localize(manifest: dict[str, Any], folder: pathlib.Path) -> list[pathlib.Path]:
    """Points every entry at its image in `folder`; returns images that are missing."""
    missing = []
    for entry in manifest["os_list"]:
        url = urllib.parse.urlparse(entry["url"])
        name = pathlib.PurePosixPath(url.path).name if url.scheme else entry["url"]
        image = (folder / name).resolve()
        if not image.is_file():
            missing.append(image)
        entry["url"] = image.as_uri()
    return missing


def publish(manifest: dict[str, Any], base_url: str) -> None:
    """Points every entry at its image under `base_url` (the downloads of a release)."""
    for entry in manifest["os_list"]:
        url = urllib.parse.urlparse(entry["url"])
        name = pathlib.PurePosixPath(url.path).name if url.scheme else entry["url"]
        entry["url"] = f"{base_url.rstrip('/')}/{urllib.parse.quote(name)}"


def write_json(path: pathlib.Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_create(args: argparse.Namespace) -> int:
    try:
        with urllib.request.urlopen(OFFICIAL_LIST, timeout=60) as response:
            official = json.load(response)
    except (OSError, ValueError) as exc:
        print(f"Fehler: Die Liste des Raspberry Pi Imager kam nicht: {exc}", file=sys.stderr)
        return 1
    image = pathlib.Path(args.create)
    try:
        manifest = create_manifest(official, args.base_url, image, args.version, args.release_date)
    except LookupError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    target = image.with_name(image.name.removesuffix(".img.xz") + SUFFIX)
    write_json(target, manifest)
    entry = manifest["os_list"][0]
    devices = ", ".join(entry["devices"])
    print(f"{target.name}: init_format {entry['init_format']}, Geräte {devices}")
    return 0


def run_localize(folder: pathlib.Path) -> int:
    manifests = sorted(folder.glob(f"*{SUFFIX}"))
    if not manifests:
        print(f"Keine *{SUFFIX}-Datei in {folder}", file=sys.stderr)
        return 1
    for path in manifests:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        missing = localize(manifest, folder)
        if missing:
            print(f"Fehler: {missing[0].name} fehlt neben {path.name}", file=sys.stderr)
            return 1
        write_json(path, manifest)
        print(f"Fertig. Jetzt {path.name} doppelklicken, der Raspberry Pi Imager öffnet sich")
        print("mit ReifeOS in der Liste. Der Ordner muss dabei bleiben, wo er ist.")
    return 0


def run_publish(folder: pathlib.Path, base_url: str) -> int:
    if not base_url.startswith("https://"):
        print(f"Fehler: {base_url} ist keine https-Adresse", file=sys.stderr)
        return 1
    manifests = sorted(folder.glob(f"*{SUFFIX}"))
    if not manifests:
        print(f"Keine *{SUFFIX}-Datei in {folder}", file=sys.stderr)
        return 1
    for path in manifests:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        publish(manifest, base_url)
        write_json(path, manifest)
        print(f"{path.name}: " + ", ".join(entry["url"] for entry in manifest["os_list"]))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--create", metavar="IMAGE_XZ", help="Manifest anlegen (image/build.sh)")
    parser.add_argument("--base-url", help="Adresse des Raspberry-Pi-OS-Image (mit --create)")
    parser.add_argument("--version", help="ReifeOS-Version (mit --create)")
    parser.add_argument("--release-date", help="Datum JJJJ-MM-TT (mit --create)")
    parser.add_argument(
        "--publish", metavar="URL", help="auf das Image unter dieser Adresse zeigen (Release)"
    )
    args = parser.parse_args(argv)
    if args.publish:
        return run_publish(pathlib.Path(__file__).resolve().parent, args.publish)
    if args.create:
        if not (args.base_url and args.version and args.release_date):
            parser.error("--create braucht --base-url, --version und --release-date")
        return run_create(args)
    return run_localize(pathlib.Path(__file__).resolve().parent)


if __name__ == "__main__":
    sys.exit(main())
