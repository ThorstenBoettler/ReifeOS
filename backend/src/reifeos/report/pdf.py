# SPDX-License-Identifier: GPL-3.0-only
"""Writes PDF files: text, lines and filled shapes, nothing more.

Just what the report (:mod:`reifeos.report.layout`) needs, instead of a library that would
bring an image library and tens of megabytes of memory to the Pi. Every page is compressed
and written as soon as it is full, so only the finished bytes are held.

Coordinates are in points (1/72 inch) from the top left corner. The text is in the fonts of
the interface (Archivo, ``fonts/``, made by ``frontend/scripts/report-fonts.py``), which go
into the file. A PDF names their characters by one byte, Windows-1252: enough for German
and its neighbours. Other letters lose their accents, emojis are left out, and what still
has no character (Greek, Chinese) becomes a "?".
"""

import json
import math
import unicodedata
import zlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from importlib.resources import files
from typing import Final, Literal

A4: Final = (595.28, 841.89)
MM: Final = 72 / 25.4

type FontName = Literal["regular", "bold", "narrow", "wide"]
type Align = Literal["left", "right", "center"]
type Point = tuple[float, float]

FIRST_CODE: Final = 32
FONT_KEYS: Final[dict[FontName, str]] = {
    "regular": "F1",
    "bold": "F2",
    "narrow": "F3",
    "wide": "F4",
}
_REPLACEMENTS: Final = str.maketrans(
    {
        "\u2212": "\u2013",  # minus
        "\u2010": "-",
        "\u2011": "-",
        "\u202f": "\u00a0",  # narrow blanks
        "\u2009": "\u00a0",
        "\u2192": ">",
        "\u2264": "<",
        "\u2265": ">",
        "\u0141": "L",  # "Kiełbasa"; these have no accent to take off
        "\u0142": "l",
        "\u0110": "D",
        "\u0111": "d",
        "\u0131": "i",
    }
)
_LEFT_OUT: Final = frozenset({"So", "Sk", "Mn", "Me", "Cf", "Cc"})
"""Emojis, and what only changes the character before it."""


@dataclass(frozen=True, slots=True)
class Font:
    name: FontName
    data: bytes
    """The TrueType file."""
    ascent: int
    descent: int
    cap: int
    """Height of a capital letter."""
    box: tuple[int, int, int, int]
    weight: int
    widths: tuple[int, ...]
    """Per byte from :data:`FIRST_CODE` on, in thousandths of the size."""

    def has(self, code: int) -> bool:
        return code >= FIRST_CODE and self.widths[code - FIRST_CODE] > 0


@cache
def _about() -> dict[FontName, dict[str, object]]:
    about: dict[FontName, dict[str, object]] = json.loads(
        files("reifeos.report").joinpath("fonts/fonts.json").read_text("utf-8")
    )
    return about


def load_font(name: FontName) -> Font:
    about = _about()[name]
    box, widths = about["box"], about["widths"]
    assert isinstance(box, list) and isinstance(widths, list)
    ascent, descent, cap, weight = (about[key] for key in ("ascent", "descent", "cap", "weight"))
    assert isinstance(ascent, int) and isinstance(descent, int)
    assert isinstance(cap, int) and isinstance(weight, int)
    data = files("reifeos.report").joinpath(f"fonts/{name}.ttf").read_bytes()
    x0, y0, x1, y1 = box
    return Font(name, data, ascent, descent, cap, (x0, y0, x1, y1), weight, tuple(widths))


def encode(text: str, font: Font) -> bytes:
    """``text`` as the bytes of ``font``; what it does not have becomes the nearest thing."""
    result = bytearray()
    for char in unicodedata.normalize("NFC", text).translate(_REPLACEMENTS):
        if char.isspace() and char != "\u00a0":
            char = " "
        codes = char.encode("cp1252", "ignore")
        if not codes or not font.has(codes[0]):
            plain = unicodedata.normalize("NFKD", char)  # "č" is "c" with an accent
            codes = bytes(c for c in plain.encode("cp1252", "ignore") if font.has(c))
            if not codes and unicodedata.category(char) not in _LEFT_OUT:
                codes = b"?"
        result += codes
    return bytes(result)


def readable(text: str) -> str:
    """``text`` as the report shows it, with "?" for letters it does not have."""
    return encode(text, load_font("regular")).decode("cp1252")


def _number(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _literal(data: bytes) -> bytes:
    """A string in the page's instructions."""
    escaped = data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    return b"(" + escaped + b")"


def _text_string(text: str) -> bytes:
    """A string in the file's properties: UTF-16 in hex digits."""
    return b"<" + (b"\xfe\xff" + text.encode("utf-16-be", "replace")).hex().encode() + b">"


def _date(moment: datetime) -> str:
    offset = moment.astimezone().strftime("%z")
    return moment.strftime("D:%Y%m%d%H%M%S") + f"{offset[:3]}'{offset[3:5]}'"


def tint(color: str, share: float) -> str:
    """``color`` (``#rrggbb``) thinned to ``share`` on white paper."""
    parts = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(255 - (255 - part) * share):02x}" for part in parts)


class Page:
    """The page being filled; :meth:`Pdf.page` starts one."""

    def __init__(self, pdf: "Pdf") -> None:
        self._pdf = pdf
        self._ops = bytearray()
        self._fill = self._stroke = ""
        self._width = -1.0

    def _op(self, *parts: str) -> None:
        self._ops += " ".join(parts).encode("ascii") + b"\n"

    def _point(self, x: float, y: float) -> str:
        return f"{_number(x)} {_number(self._pdf.height - y)}"

    def _set_fill(self, color: str) -> None:
        if color != self._fill:
            self._fill = color
            self._op(_rgb(color), "rg")

    def _set_stroke(self, color: str, width: float) -> None:
        if color != self._stroke:
            self._stroke = color
            self._op(_rgb(color), "RG")
        if width != self._width:
            self._width = width
            self._op(_number(width), "w")

    # --- text ---------------------------------------------------------------------------

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float = 8.5,
        font: FontName = "regular",
        color: str = "#000000",
        align: Align = "left",
    ) -> float:
        """Writes ``text`` with its baseline at ``y``; returns how wide it is."""
        data = encode(text, self._pdf.font(font))
        width = self._pdf.measure(data, size, font)
        if not data:
            return 0.0
        x -= {"left": 0.0, "center": width / 2, "right": width}[align]
        self._set_fill(color)
        head = f"BT /{FONT_KEYS[font]} {_number(size)} Tf {self._point(x, y)} Td "
        self._ops += head.encode("ascii") + _literal(data) + b" Tj ET\n"
        return width

    def total_pages(self, x: float, y: float) -> None:
        """The number of pages, known only at the end (see :meth:`Pdf.finish`)."""
        self._op("q 1 0 0 1", self._point(x, y), "cm /Total Do Q")

    # --- lines and shapes ---------------------------------------------------------------

    def line(self, points: Sequence[Point], color: str, width: float = 0.5) -> None:
        """A line through ``points``."""
        if len(points) < 2:
            return
        self._set_stroke(color, width)
        self._path(points)
        self._op("S")

    def fill(self, points: Sequence[Point], color: str) -> None:
        """A filled polygon."""
        self._set_fill(color)
        self._path(points)
        self._op("f")

    def rect(self, x: float, y: float, width: float, height: float, color: str) -> None:
        self._set_fill(color)
        self._op(self._point(x, y + height), _number(width), _number(height), "re f")

    def _path(self, points: Iterable[Point]) -> None:
        operator = "m"
        for x, y in points:
            self._op(self._point(x, y), operator)
            operator = "l"

    def hook(self, x: float, y: float, size: float, color: str) -> None:
        """The logo of ReifeOS (``frontend/public/favicon.svg``) in a square of ``size``."""
        scale = size / 32

        def at(px: float, py: float) -> str:
            return self._point(x + px * scale, y + py * scale)

        # M16 5 v6, then 3/4 of a circle of radius 5 around (16, 16) to (11, 16)
        k = 5 * 4 / 3 * math.tan(math.pi / 8)
        self._set_stroke(color, 3 * scale)
        self._op("1 J", at(16, 5), "m", at(16, 11), "l")
        for a, b, end in (
            ((16 + k, 11), (21, 16 - k), (21, 16)),
            ((21, 16 + k), (16 + k, 21), (16, 21)),
            ((16 - k, 21), (11, 16 + k), (11, 16)),
        ):
            self._op(at(*a), at(*b), at(*end), "c")
        self._op("S 0 J")

    def content(self) -> bytes:
        return bytes(self._ops)


@cache
def _rgb(color: str) -> str:
    return " ".join(_number(round(int(color[i : i + 2], 16) / 255, 2)) for i in (1, 3, 5))


class Pdf:
    """One PDF file. Add pages with :meth:`page`, then :meth:`finish` returns the bytes."""

    def __init__(
        self,
        title: str,
        created: datetime,
        producer: str = "ReifeOS",
        language: str = "de",
        size: Point = A4,
    ) -> None:
        self.title = title
        self.language = language
        self.created = created
        self.producer = producer
        self.width, self.height = size
        self._fonts: dict[FontName, Font] = {}
        self._out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        self._offsets: list[int] = []
        """Where each object starts; object 1 is the first."""
        self._pages: list[int] = []
        self._page: Page | None = None
        self._catalog, self._tree, self._resources, self._total = (
            self._reserve() for _ in range(4)
        )
        self._total_style: tuple[float, FontName, str] = (7.0, "regular", "#000000")

    # --- fonts --------------------------------------------------------------------------

    def font(self, name: FontName) -> Font:
        if name not in self._fonts:
            self._fonts[name] = load_font(name)
        return self._fonts[name]

    def measure(self, data: bytes, size: float, font: FontName) -> float:
        widths = self.font(font).widths
        return sum(widths[code - FIRST_CODE] for code in data) * size / 1000

    def text_width(self, text: str, size: float, font: FontName = "regular") -> float:
        return self.measure(encode(text, self.font(font)), size, font)

    def fit(self, text: str, width: float, size: float, font: FontName = "regular") -> str:
        """``text``, cut with "…" if it is wider than ``width``."""
        if self.text_width(text, size, font) <= width:
            return text
        room = width - self.text_width("…", size, font)
        return text[: self._fitting(text, room, size, font)].rstrip() + "…"

    def _fitting(self, text: str, width: float, size: float, font: FontName) -> int:
        """How many characters of ``text`` fit into ``width``."""
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if self.text_width(text[:middle], size, font) <= width:
                low = middle
            else:
                high = middle - 1
        return low

    def wrap(self, text: str, width: float, size: float, font: FontName = "regular") -> list[str]:
        """``text`` in lines of at most ``width``; a word longer than a line is broken."""
        lines = []
        for paragraph in text.splitlines():
            line = ""
            for word in filter(None, paragraph.replace("\t", " ").split(" ")):
                longer = f"{line} {word}" if line else word
                if self.text_width(longer, size, font) <= width:
                    line = longer
                    continue
                if line:
                    lines.append(line)
                while self.text_width(word, size, font) > width and len(word) > 1:
                    cut = max(self._fitting(word, width, size, font), 1)
                    lines.append(word[:cut])
                    word = word[cut:]
                line = word
            if line:
                lines.append(line)
        return lines

    # --- objects ------------------------------------------------------------------------

    def _reserve(self) -> int:
        self._offsets.append(0)
        return len(self._offsets)

    def _object(self, body: bytes, number: int | None = None) -> int:
        number = self._reserve() if number is None else number
        self._offsets[number - 1] = len(self._out)
        self._out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        return number

    def _stream(self, data: bytes, extra: str = "", number: int | None = None) -> int:
        packed = zlib.compress(data)
        head = f"<< /Length {len(packed)} /Filter /FlateDecode {extra}>>".encode()
        return self._object(head + b"\nstream\n" + packed + b"\nendstream", number)

    # --- pages --------------------------------------------------------------------------

    @property
    def page_count(self) -> int:
        return len(self._pages) + (self._page is not None)

    def page(self) -> Page:
        """Ends the page so far and starts the next one."""
        self._end_page()
        self._page = Page(self)
        return self._page

    def _end_page(self) -> None:
        if self._page is None:
            return
        content = self._stream(self._page.content())
        self._pages.append(
            self._object(
                f"<< /Type /Page /Parent {self._tree} 0 R /Resources {self._resources} 0 R "
                f"/MediaBox [0 0 {_number(self.width)} {_number(self.height)}] "
                f"/Contents {content} 0 R >>".encode()
            )
        )
        self._page = None

    def total_style(self, size: float, font: FontName, color: str) -> None:
        """How :meth:`Page.total_pages` looks."""
        self._total_style = (size, font, color)

    def _embed(self, font: Font) -> int:
        file = self._stream(font.data, f"/Length1 {len(font.data)} ")
        name = f"REIFEO+Archivo-{font.name.capitalize()}"
        descriptor = self._object(
            f"<< /Type /FontDescriptor /FontName /{name} /Flags 32 "
            f"/FontBBox [{' '.join(map(str, font.box))}] /ItalicAngle 0 /Ascent {font.ascent} "
            f"/Descent {font.descent} /CapHeight {font.cap} /StemV {round(font.weight / 5)} "
            f"/FontFile2 {file} 0 R >>".encode()
        )
        return self._object(
            f"<< /Type /Font /Subtype /TrueType /BaseFont /{name} /FirstChar {FIRST_CODE} "
            f"/LastChar {FIRST_CODE + len(font.widths) - 1} "
            f"/Widths [{' '.join(map(str, font.widths))}] /Encoding /WinAnsiEncoding "
            f"/FontDescriptor {descriptor} 0 R >>".encode()
        )

    def finish(self) -> bytes:
        """Writes what is still missing and returns the file."""
        self._end_page()
        size, name, color = self._total_style
        font = self.font(name)
        fonts = {FONT_KEYS[key]: self._embed(self._fonts[key]) for key in self._fonts}
        font_list = " ".join(f"/{key} {number} 0 R" for key, number in fonts.items())
        head = f"{_rgb(color)} rg BT /{FONT_KEYS[name]} {_number(size)} Tf 0 0 Td "
        total = head.encode() + _literal(encode(str(len(self._pages)), font)) + b" Tj ET"
        self._stream(
            total,
            f"/Type /XObject /Subtype /Form /BBox [0 {_number(-size)} 100 {_number(size)}] "
            f"/Resources << /Font << {font_list} >> >> ",
            self._total,
        )
        self._object(
            f"<< /Font << {font_list} >> /XObject << /Total {self._total} 0 R >> >>".encode(),
            self._resources,
        )
        kids = " ".join(f"{number} 0 R" for number in self._pages)
        self._object(
            f"<< /Type /Pages /Count {len(self._pages)} /Kids [{kids}] >>".encode(), self._tree
        )
        self._object(
            f"<< /Type /Catalog /Pages {self._tree} 0 R /Lang ({self.language}) "
            "/ViewerPreferences << /DisplayDocTitle true >> >>".encode(),
            self._catalog,
        )
        info = self._object(
            b"<< /Title %s /Producer %s /Creator %s /CreationDate (%s) >>"
            % (
                _text_string(self.title),
                _text_string(self.producer),
                _text_string("ReifeOS"),
                _date(self.created).encode(),
            )
        )
        start = len(self._out)
        self._out += f"xref\n0 {len(self._offsets) + 1}\n0000000000 65535 f \n".encode()
        for offset in self._offsets:
            self._out += b"%010d 00000 n \n" % offset
        self._out += (
            f"trailer\n<< /Size {len(self._offsets) + 1} /Root {self._catalog} 0 R "
            f"/Info {info} 0 R >>\nstartxref\n{start}\n%%EOF\n"
        ).encode()
        return bytes(self._out)
