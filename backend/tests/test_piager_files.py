# SPDX-License-Identifier: GPL-3.0-only
"""Pi-Ager's firmware files that ReifeOS brings along, and ReifeOS' look in them."""

import hashlib
import re
import struct
from importlib.resources import files
from pathlib import Path

import pytest

from reifeos.display_firmware import TAIL_MIX, Checksum, NotConvertibleError, convert, marker
from reifeos.piager_files import MODELS, unpack

FOLDER = files("reifeos").joinpath("display_data/pi-ager")


def test_a_file_for_each_model() -> None:
    names = {item.name for item in FOLDER.iterdir()}
    assert names == {f"{model}.tft.gz" for model in MODELS} | {"README.md"}


@pytest.mark.parametrize("model", MODELS)
def test_unchanged(tmp_path: Path, model: str) -> None:
    """The files are Pi-Ager's to the last bit; the README has their checksums."""
    readme = FOLDER.joinpath("README.md").read_text("utf-8")
    row = re.search(rf"\| {model} \| (\d+) \| `([0-9a-f]{{64}})` \|", readme)
    assert row is not None
    unpack(model, tmp_path / "pi-ager.tft")
    data = (tmp_path / "pi-ager.tft").read_bytes()
    assert (len(data), hashlib.sha256(data).hexdigest()) == (int(row[1]), row[2])
    assert whole_checksum_fits(data)


@pytest.mark.parametrize("model", MODELS)
def test_look(tmp_path: Path, model: str) -> None:
    source, target = tmp_path / "pi-ager.tft", tmp_path / "reifeos.tft"
    unpack(model, source)
    if not MODELS[model]:
        with pytest.raises(NotConvertibleError):
            convert(source, target)
        return
    assert convert(source, target) == source.stat().st_size
    data = target.read_bytes()
    assert marker().encode() + b"\0" in data
    assert b"Starting" in source.read_bytes()
    assert b"Starting" not in data
    assert whole_checksum_fits(data)


def whole_checksum_fits(data: bytes) -> bool:
    """The last four bytes, which the display looks at before it starts."""
    checksum = Checksum()
    checksum.add(data[:-4])
    last = bytearray(struct.pack("<I", checksum.value))
    for at in TAIL_MIX:
        last[0] ^= data[at]
    return bytes(last) == data[-4:]
