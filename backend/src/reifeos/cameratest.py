# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos camera``: find the USB webcam and take a picture (step 3.6)."""

import time
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from reifeos.config import Settings
from reifeos.hardware import CameraError
from reifeos.hardware.v4l2 import (
    LinuxSystem,
    System,
    device_paths,
    jpeg_size,
    list_cameras,
    take_picture,
)


def run(
    settings: Settings,
    *,
    output: Path | None,
    list_only: bool,
    out: TextIO,
    system: System | None = None,
    paths: Callable[[], list[str]] | None = None,
) -> bool:
    """List the video devices and, unless ``list_only``, take a picture; True if it worked."""
    system = system or LinuxSystem()
    paths = paths or device_paths
    hw = settings.hardware
    found = paths()
    if not found:
        print("Kein Gerät /dev/video*: ist eine USB-Webcam eingesteckt?", file=out)
    for entry in list_cameras(found, system):
        if isinstance(entry, CameraError):
            print(f"  {entry}", file=out)
            continue
        formats = ", ".join(entry.formats) or "keine Bilder"
        mark = "JPEG, geeignet" if entry.jpeg else "kein JPEG"
        print(f"  {entry.path}: {entry.card} ({entry.driver}) - {formats} - {mark}", file=out)
    if list_only:
        return bool(found)

    wanted = hw.camera_device or "die erste Webcam mit JPEG-Bildern"
    print(f"Nehme ein Bild ({hw.camera_width} x {hw.camera_height}) von {wanted} ...", file=out)
    started = time.monotonic()
    try:
        device, picture = take_picture(
            hw.camera_device, hw.camera_width, hw.camera_height, system=system, paths=paths
        )
        width, height = jpeg_size(picture)
    except CameraError as exc:
        print(f"Kein Bild: {exc}", file=out)
        return False
    seconds = f"{time.monotonic() - started:.1f}".replace(".", ",")
    size = f"{width} x {height}, {len(picture) / 1000:.0f} kB"
    print(f"Bild von {device}: {size} in {seconds} s", file=out)
    if output is not None:
        try:
            output.write_bytes(picture)
        except OSError as exc:
            print(f"Nicht gespeichert: {exc}", file=out)
            return False
        print(f"Gespeichert unter {output}", file=out)
    return True
