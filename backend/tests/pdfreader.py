# SPDX-License-Identifier: GPL-3.0-only
"""Reads the PDF files of ``reifeos.report.pdf`` back: the texts of each page and where."""

import re
import zlib
from dataclasses import dataclass

from reifeos.report.pdf import FIRST_CODE, FONT_KEYS, load_font

_OBJECT = re.compile(rb"(\d+) 0 obj\n(.*?)\nendobj\n", re.DOTALL)
_TEXT = re.compile(
    rb"BT /(F\d) ([\d.]+) Tf (-?[\d.]+) (-?[\d.]+) Td \(((?:\\.|[^\\)])*)\) Tj ET", re.DOTALL
)
_NAMES = {key: name for name, key in FONT_KEYS.items()}


@dataclass(frozen=True)
class Text:
    text: str
    x: float
    y: float
    """From the bottom, as in the file."""
    size: float
    width: float


@dataclass(frozen=True)
class PdfFile:
    objects: dict[int, bytes]
    pages: list[list[Text]]
    drawing: list[bytes]
    """What each page draws."""

    def text(self, page: int | None = None) -> str:
        """The texts of one page or of all, one per line."""
        pages = self.pages if page is None else [self.pages[page]]
        return "\n".join(one.text for texts in pages for one in texts).replace("\u00a0", " ")


def _stream(body: bytes) -> bytes:
    head, _, rest = body.partition(b"\nstream\n")
    found = re.search(rb"/Length (\d+)", head)
    assert found is not None
    assert rest[int(found[1]) :] == b"\nendstream"
    return zlib.decompress(rest[: int(found[1])])


def _texts(drawing: bytes) -> list[Text]:
    texts = []
    for key, size, x, y, raw in _TEXT.findall(drawing):
        data = re.sub(rb"\\(.)", rb"\1", raw)
        widths = load_font(_NAMES[key.decode()]).widths
        width = sum(widths[code - FIRST_CODE] for code in data) * float(size) / 1000
        texts.append(Text(data.decode("cp1252"), float(x), float(y), float(size), width))
    return texts


def read(data: bytes) -> PdfFile:
    """Checks the frame of the file (every object is where the table at the end says)."""
    assert data.startswith(b"%PDF-1.7\n")
    assert data.endswith(b"%%EOF\n")
    found = re.search(rb"startxref\n(\d+)\n%%EOF\n$", data)
    assert found is not None
    table = data[int(found[1]) :]
    assert table.startswith(b"xref\n0 ")
    offsets = [int(line) for line in re.findall(rb"(\d{10}) 00000 n ", table)]
    for number, offset in enumerate(offsets, 1):
        assert data[offset:].startswith(b"%d 0 obj\n" % number)
    objects = {int(match[1]): match[2] for match in _OBJECT.finditer(data)}
    assert sorted(objects) == list(range(1, len(offsets) + 1))
    for body in objects.values():  # every reference leads somewhere
        head = body.partition(b"\nstream\n")[0]
        assert all(int(n) in objects for n in re.findall(rb"(\d+) 0 R", head))
    kids = next(re.search(rb"/Kids \[(.*?)\]", b) for b in objects.values() if b"/Kids" in b)
    assert kids is not None
    drawing = []
    for page in re.findall(rb"(\d+) 0 R", kids[1]):
        content = re.search(rb"/Contents (\d+) 0 R", objects[int(page)])
        assert content is not None
        drawing.append(_stream(objects[int(content[1])]))
    return PdfFile(objects, [_texts(one) for one in drawing], drawing)
