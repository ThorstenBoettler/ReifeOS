# SPDX-License-Identifier: GPL-3.0-only
"""The QR code on the display, read back the way a phone does."""

import pytest

from reifeos.qr import CHECK_WORDS, DATA_WORDS, MAX_BYTES, SIZE, bars, matrix


def is_function(x: int, y: int) -> bool:
    """Points that carry no data in version 3."""
    corner = (x < 9 and y < 9) or (x > SIZE - 9 and y < 9) or (x < 9 and y > SIZE - 9)
    return corner or x == 6 or y == 6 or (20 <= x <= 24 and 20 <= y <= 24)


def read(points: list[list[bool]]) -> tuple[str, list[int]]:
    """Text and all code words of a version 3-M code with mask 0."""
    bits = []
    columns = [x for x in range(SIZE - 1, 0, -1) if x != 6]
    if SIZE % 2:
        columns.append(0)
    pairs = [(columns[i], columns[i + 1]) for i in range(0, len(columns), 2)]
    for i, pair in enumerate(pairs):
        for step in range(SIZE):
            y = step if i % 2 else SIZE - 1 - step
            for x in pair:
                if not is_function(x, y):
                    bits.append(points[y][x] ^ ((x + y) % 2 == 0))
    words = [
        sum(bit << (7 - i) for i, bit in enumerate(bits[at : at + 8]))
        for at in range(0, 8 * (DATA_WORDS + CHECK_WORDS), 8)
    ]
    stream = "".join(f"{word:08b}" for word in words)
    assert stream[:4] == "0100"  # bytes
    length = int(stream[4:12], 2)
    text = bytes(int(stream[at : at + 8], 2) for at in range(12, 12 + 8 * length, 8))
    return text.decode("utf-8"), words


def times(a: int, b: int) -> int:
    """Product in the field of the check words (GF(256), 0x11D)."""
    product = 0
    while b:
        if b & 1:
            product ^= a
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return product


@pytest.mark.parametrize("text", ["http://192.168.1.20:8080", "http://10.42.0.1:8080", "x" * 42])
def test_a_phone_can_read_it(text: str) -> None:
    points = matrix(text)
    found, words = read(points)
    assert found == text
    root = 1
    for _ in range(CHECK_WORDS):  # a correct code word is 0 at every root
        value = 0
        for word in words:
            value = times(value, root) ^ word
        assert value == 0
        root = times(root, 2)


def test_corners_and_format() -> None:
    points = matrix("http://192.168.1.20:8080")
    for left, top in ((0, 0), (SIZE - 7, 0), (0, SIZE - 7)):
        rows = ["".join(".#"[p] for p in row[left : left + 7]) for row in points[top : top + 7]]
        assert rows == ["#######", "#.....#", *["#.###.#"] * 3, "#.....#", "#######"]
    # error correction M, mask 0: 101010000010010, both times it is written
    across = [*points[8][:6], points[8][7], points[8][8]]
    across += [points[7][8], *[points[y][8] for y in range(5, -1, -1)]]
    assert "".join("01"[p] for p in across) == "101010000010010"
    down = [points[y][8] for y in range(SIZE - 1, SIZE - 8, -1)] + points[8][SIZE - 8 :]
    assert "".join("01"[p] for p in down) == "101010000010010"
    assert points[SIZE - 8][8]


def test_too_long() -> None:
    with pytest.raises(ValueError, match="42 bytes"):
        matrix("x" * (MAX_BYTES + 1))


def test_bars_cover_exactly_the_dark_points() -> None:
    points = matrix("http://192.168.1.20:8080")
    covered = [[False] * SIZE for _ in range(SIZE)]
    for x, y, width, height in bars(points):
        for row in range(y, y + height):
            for column in range(x, x + width):
                assert not covered[row][column]
                covered[row][column] = True
    assert covered == points
    assert len(bars(points)) < sum(map(sum, points)) / 2
