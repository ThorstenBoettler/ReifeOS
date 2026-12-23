# SPDX-License-Identifier: GPL-3.0-only
# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools>=4.60", "brotli>=1.1"]
# ///
"""The fonts of the PDF report (reifeos.report): fixed cuts of the interface's Archivo.

A PDF cannot use a variable font. This makes one small TrueType file per weight and width,
with the characters a PDF names by one byte (Windows-1252), and notes how wide they are.
The files are in the repository; run this again only when the look should change:

    npm run report-fonts        (needs uv and node_modules)
"""

import json
from pathlib import Path

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent / "node_modules/@fontsource-variable/archivo"
SOURCE = PACKAGE / "files/archivo-latin-standard-normal.woff2"
TARGET = HERE.parents[1] / "backend/src/reifeos/report/fonts"

FIRST, LAST = 32, 255
WINDOWS_1252 = {code: bytes([code]).decode("cp1252", "ignore") for code in range(FIRST, LAST + 1)}
ALL = "".join(WINDOWS_1252.values())
CUTS = {
    # name: (weight, width, characters)
    "regular": (400, 100, ALL),
    "bold": (650, 100, ALL),
    # the large numbers, narrow as on the overview, and the name of the program
    "narrow": (650, 84, ALL),
    # the wordmark beside the logo
    "wide": (700, 118, "ReifeOS"),
}
TABLES = ["GDEF", "GPOS", "GSUB", "STAT", "gasp", "prep", "OS/2", "DSIG"]


def even_digits(font: TTFont) -> None:
    """Digits of one width, so that the numbers in a column stand below each other."""
    gsub = font["GSUB"].table
    lookups = {
        index
        for record in gsub.FeatureList.FeatureRecord
        if record.FeatureTag == "tnum"
        for index in record.Feature.LookupListIndex
    }
    names = {}
    for index in lookups:
        for table in gsub.LookupList.Lookup[index].SubTable:
            names |= getattr(table, "ExtSubTable", table).mapping
    for table in font["cmap"].tables:
        table.cmap = {code: names.get(name, name) for code, name in table.cmap.items()}


def cut(weight: int, width: int, characters: str) -> TTFont:
    font = TTFont(SOURCE)
    even_digits(font)
    font = instantiateVariableFont(font, {"wght": weight, "wdth": width})
    options = Options(
        drop_tables=TABLES,
        hinting=False,
        notdef_outline=True,
        name_IDs=[0, 5, 14],  # copyright, version and license stay in the file
        glyph_names=False,
    )
    subsetter = Subsetter(options)
    subsetter.populate(text=characters)
    subsetter.subset(font)
    font.flavor = None
    return font


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    about = {}
    for name, (weight, width, characters) in CUTS.items():
        cap = TTFont(SOURCE)["OS/2"].sCapHeight
        font = cut(weight, width, characters)
        units, names, metrics = font["head"].unitsPerEm, font.getBestCmap(), font["hmtx"]

        def scaled(value: float, units: int = units) -> int:
            return round(value * 1000 / units)

        about[name] = {
            "ascent": scaled(font["hhea"].ascent),
            "descent": scaled(font["hhea"].descent),
            "box": [
                scaled(getattr(font["head"], side)) for side in ("xMin", "yMin", "xMax", "yMax")
            ],
            "cap": scaled(cap),
            "weight": weight,
            # one per byte from 32 on; 0: the font does not have it
            "widths": [
                scaled(metrics[names[ord(char)]][0]) if char and ord(char) in names else 0
                for char in WINDOWS_1252.values()
            ],
        }
        path = TARGET / f"{name}.ttf"
        font.save(path)
        print(f"{path.name}: {path.stat().st_size} bytes")
    (TARGET / "fonts.json").write_text(json.dumps(about, separators=(",", ":")) + "\n")
    (TARGET / "OFL.txt").write_text((PACKAGE / "LICENSE").read_text())


if __name__ == "__main__":
    main()
