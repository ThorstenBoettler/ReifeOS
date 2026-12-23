# SPDX-License-Identifier: GPL-3.0-only
"""A made-up firmware file with the layout of Pi-Ager's ``pi-ager.tft``.

It is small, only has what :mod:`reifeos.display_firmware` looks at and can be broken in
any way. The tests with Pi-Ager's real files are in ``test_piager_files.py``.
"""

import struct
import zlib

from reifeos.display_firmware import ROOM, TAIL_MIX, Checksum

RESOURCES = 0x10000
TABLE = RESOURCES + 0x200
COUNT = 56
KEY = b"\x5a\xc3\x11\xe7"
TEXTS = (
    b"..steak\0\0\0\0\0..Starting Pi-Ager\0..Starting\r\nPi-Ager...\0..v.1.2\0..more texts.."
    + struct.pack("<6H", 112, 41, 200, 64, 311, 104)
    + b".."
    + struct.pack("<6H", 112, 201, 200, 30, 311, 230)
    + b".."
)


def checksum(data: bytes | bytearray) -> bytes:
    crc = Checksum()
    crc.add(bytes(data))
    return struct.pack("<I", crc.value)


def sealed(data: bytearray, pages: int) -> bytes:
    """``data`` with every checksum calculated anew."""
    data[0x44:0x48] = checksum(data[RESOURCES:pages])
    data[0xC4:0xC8] = checksum(data[:0xC4])
    data[0xC8 + 0xC4 : 0xC8 + 0xC8] = checksum(data[0xC8 : 0xC8 + 0xC4])
    data[-4:] = checksum(data[:-4])
    for at in TAIL_MIX:
        data[-4] ^= data[at]
    return bytes(data)


def pi_ager_tft(
    *, texts: bytes = TEXTS, room: tuple[int, int] = (512, 512), count: int = COUNT
) -> bytes:
    pictures = bytearray()
    entries = b""
    start = 24 * count
    for number in range(count):
        width, height = (320, 240) if number == 0 else room if number in ROOM else (8, 8)
        length = width * height * 2
        entries += struct.pack(
            "<IIIHHII", 0x010A, number, start + len(pictures), width, height, length, 0
        )
        pictures += zlib.crc32(bytes([number])).to_bytes(4, "little") * (length // 4)
    pages = TABLE + len(entries) + len(pictures)
    size = pages + len(texts) + 4
    header = bytearray(0xC8)
    header[:4] = b"\x00\x35\x34N"
    header[0x2E] = 0x21
    struct.pack_into("<I", header, 0x3C, size)
    words = [0] * 49
    words[4], words[5], words[8], words[15] = RESOURCES, pages, TABLE, count
    plain = struct.pack("<49I", *words)
    second = bytes(byte ^ KEY[i % 4] for i, byte in enumerate(plain)) + bytes(4)
    data = bytearray(size)
    data[:0xC8] = header
    data[0xC8 : 0xC8 + 0xC8] = second
    data[RESOURCES:TABLE] = b"program " * 64
    data[TABLE:pages] = entries + pictures
    data[pages : pages + len(texts)] = texts
    return sealed(data, pages)
