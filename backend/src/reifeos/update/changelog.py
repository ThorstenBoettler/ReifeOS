# SPDX-License-Identifier: GPL-3.0-only
"""What is new between two versions, cut out of the changelog of the repository.

Not every version gets a release on GitHub, so the texts of the releases have gaps.
``CHANGELOG.md`` has a section ``## X.Y.Z (TT.MM.JJJJ)`` for every version, newest first;
``CHANGELOG.en.md`` has the same ones in English.
The service shows everything since the installed version (:mod:`.watch`); the release
workflow writes the text of a release with ``python -m reifeos.update.changelog``.
"""

import argparse
import re
import sys
from pathlib import Path
from typing import Final

from reifeos.update.versions import is_newer, is_version

CHANGELOG: Final = "CHANGELOG.md"
"""In the root of the repository; the service reads it at the tag of the new version."""
CHANGELOG_EN: Final = "CHANGELOG.en.md"
"""The same in English, since 0.13.0."""
_SECTION: Final = re.compile(r"^## (\d+\.\d+\.\d+)\b.*$", re.MULTILINE)


def between(changelog: str, after: str, until: str) -> str:
    """The sections of all versions newer than ``after``, up to and with ``until``, with
    their headings; ``""`` if there are none."""
    text = changelog.replace("\r\n", "\n")
    headings = list(_SECTION.finditer(text))
    starts = [heading.start() for heading in headings]
    return "\n\n".join(
        text[start:end].strip()
        for heading, start, end in zip(headings, starts, [*starts[1:], None], strict=False)
        if is_newer(heading[1], after) and not is_newer(heading[1], until)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reifeos.update.changelog",
        description="Schreibt, was seit einer Version neu ist (für den Text eines Release).",
    )
    parser.add_argument("changelog", type=Path)
    parser.add_argument("--after", required=True, help="die Version des vorigen Release")
    parser.add_argument("--until", required=True, help="die neue Version")
    args = parser.parse_args(argv)
    for version in (args.after, args.until):
        if not is_version(version):
            print(f"Fehler: „{version}“ ist keine Versionsnummer (X.Y.Z)", file=sys.stderr)
            return 1
    text = between(args.changelog.read_text("utf-8"), args.after, args.until)
    if not text:
        print(
            f"Fehler: {args.changelog} hat nichts nach {args.after} bis {args.until}",
            file=sys.stderr,
        )
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
