# SPDX-License-Identifier: GPL-3.0-only
"""Version numbers of releases: ``MAJOR.MINOR.PATCH``, nothing else."""

import re
from typing import Final

_VERSION: Final = re.compile(r"^(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})$")


def parse_version(text: str) -> tuple[int, int, int] | None:
    """``(0, 8, 1)`` for ``"0.8.1"``; ``None`` for anything else (``0+unknown``, ``v0.8``)."""
    match = _VERSION.match(text)
    if match is None:
        return None
    return int(match[1]), int(match[2]), int(match[3])


def is_version(text: str) -> bool:
    return parse_version(text) is not None


def is_newer(candidate: str, current: str) -> bool:
    """Whether ``candidate`` comes after ``current``; a build without a release number
    (``0+unknown``, a checkout) counts as older than every release."""
    new = parse_version(candidate)
    if new is None:
        return False
    old = parse_version(current)
    return old is None or new > old
