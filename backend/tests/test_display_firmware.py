# SPDX-License-Identifier: GPL-3.0-only
"""ReifeOS' look in Pi-Ager's firmware file."""

import random
import struct
from pathlib import Path

import pytest

from reifeos.display_firmware import (
    PICTURES,
    START_FIELDS,
    Checksum,
    NotConvertibleError,
    convert,
    marker,
    turned,
)
from reifeos.display_sheets import HEIGHT, WIDTH, load, pictures
from tft import RESOURCES, TABLE, TEXTS, pi_ager_tft, sealed


def picture(data: bytes, number: int) -> tuple[int, int, bytes]:
    """Width, height and points of a picture, as the display finds it."""
    entry = data[TABLE + 24 * number : TABLE + 24 * (number + 1)]
    _, index, distance, width, height, length, _ = struct.unpack("<IIIHHII", entry)
    assert index == number
    start = TABLE + distance
    return width, height, data[start : start + length]


def test_checksum_is_the_one_of_the_display() -> None:
    """CRC-32 from the highest bit over 32-bit numbers, one per byte."""
    data = random.Random(4).randbytes(300)
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(32):
            crc = (crc << 1 ^ (0x04C11DB7 if crc & 0x80000000 else 0)) & 0xFFFFFFFF
    checksum = Checksum()
    checksum.add(data[:100])
    checksum.add(data[100:])
    assert checksum.value == crc


def test_turned() -> None:
    """The display wants column by column, each from the bottom up."""
    points = [y * WIDTH + x for y in range(HEIGHT) for x in range(WIDTH)]
    out = struct.unpack(
        f"<{len(points)}H",
        turned(struct.pack(f"<{len(points)}H", *(point & 0xFFFF for point in points))),
    )
    assert out[0] == (HEIGHT - 1) * WIDTH & 0xFFFF
    assert out[HEIGHT - 1] == 0
    assert out[HEIGHT] == (HEIGHT - 1) * WIDTH + 1 & 0xFFFF


def test_convert(tmp_path: Path) -> None:
    source, target = tmp_path / "pi-ager.tft", tmp_path / "reifeos.tft"
    before = pi_ager_tft()
    source.write_bytes(before)
    assert convert(source, target) == len(before)
    assert source.read_bytes() == before
    data = target.read_bytes()
    assert len(data) == len(before)

    start, *sheets = pictures()
    assert picture(data, 0) == (WIDTH, HEIGHT, turned(start))
    assert len(sheets) == load().count == len(PICTURES)
    for number, sheet in zip(PICTURES, sheets, strict=True):
        assert picture(data, number) == (WIDTH, HEIGHT, turned(sheet))
    for number in set(range(1, 56)) - set(PICTURES):
        assert picture(data, number) == picture(before, number)

    texts = data[-4 - len(TEXTS) : -4]
    assert marker().encode() + b"\0" in texts
    for text in (b"Starting", b"Pi-Ager", b"v.1.2"):
        assert text not in texts
    assert struct.pack("<6H", 253, 3, 60, 30, 312, 32) in texts
    assert struct.pack("<6H", 60, 201, 200, 30, 259, 230) in texts
    assert data == sealed(bytearray(data), len(data) - 4 - len(TEXTS))  # every checksum fits
    assert data[RESOURCES:TABLE] == before[RESOURCES:TABLE]

    again = tmp_path / "again.tft"
    assert convert(target, again) == len(data)
    assert again.read_bytes() == data


def test_the_start_picture_is_black_where_the_display_draws() -> None:
    """Its fields have a black background, which would cut a hole into the picture."""
    points = struct.unpack(f"<{WIDTH * HEIGHT}H", pictures()[0])
    assert any(points)
    for _, (left, top, width, height) in START_FIELDS:
        for y in range(top, top + height):
            assert not any(points[y * WIDTH + left : y * WIDTH + left + width])
    middle = [x for x in range(WIDTH) if any(points[x::WIDTH])]
    assert abs(middle[0] - (WIDTH - 1 - middle[-1])) <= 2


def broken(data: bytes, at: int) -> bytes:
    return data[:at] + bytes([data[at] ^ 1]) + data[at + 1 :]


@pytest.mark.parametrize(
    ("data", "text"),
    [
        (b"", "keine Firmware für ein Nextion"),
        (b"GIF89a" * 100, "keine Firmware für ein Nextion"),
        (pi_ager_tft()[:-10], "nicht vollständig"),
        (broken(pi_ager_tft(), 0x20), "beschädigt"),
        (broken(pi_ager_tft(), 0x100), "beschädigt"),
        (pi_ager_tft(count=20), "mit K oder T im Namen"),
        (pi_ager_tft(room=(320, 480)), "kein Platz"),
        (pi_ager_tft(texts=TEXTS.replace(b"Pi-Ager", b"MyAgent")), "nicht die von Pi-Ager"),
    ],
)
def test_other_files(tmp_path: Path, data: bytes, text: str) -> None:
    source, target = tmp_path / "other.tft", tmp_path / "reifeos.tft"
    source.write_bytes(data)
    with pytest.raises(NotConvertibleError, match=text):
        convert(source, target)
    assert not target.exists()
