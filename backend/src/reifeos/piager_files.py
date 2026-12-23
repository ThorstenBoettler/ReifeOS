# SPDX-License-Identifier: GPL-3.0-only
"""Pi-Ager's firmware files for the display, which ReifeOS brings along.

``display_data/pi-ager/`` has Pi-Ager's ``pi-ager.tft`` for each model Pi-Ager knows,
unchanged but packed with gzip (its README says where they are from and what to clear
before publishing them). So nobody has to find the file that fits the display.
"""

import gzip
import shutil
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path
from typing import Final

MODELS: Final[Mapping[str, bool]] = {
    "NX3224F024": False,
    "NX3224F028": False,
    "NX3224K024": True,
    "NX3224K028": True,
    "NX3224T024": True,
    "NX3224T028": True,
}
"""The models there is a file for, and whether ReifeOS' look fits into it
(:mod:`reifeos.display_firmware`)."""


def unpack(model: str, target: Path) -> None:
    """Pi-Ager's firmware for ``model`` (one of :data:`MODELS`) as ``target``.

    Piece by piece, for the little memory of the Pi; gzip checks what comes out.
    """
    packed = files("reifeos").joinpath(f"display_data/pi-ager/{model}.tft.gz")
    with packed.open("rb") as raw, gzip.open(raw) as source, target.open("wb") as out:
        shutil.copyfileobj(source, out, 64 * 1024)
