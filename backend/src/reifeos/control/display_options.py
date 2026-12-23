# SPDX-License-Identifier: GPL-3.0-only
"""When the cabinet display goes dark, kept in the database.

Only ReifeOS' own pages use it (:mod:`reifeos.display_pages`); Pi-Ager's display keeps its
own time. The person changes it on the display itself.
"""

import sqlite3
from typing import Final

from reifeos.db import settings
from reifeos.db._common import JsonValue
from reifeos.hardware.interfaces import DisplayOptions

OPTIONS_KEY: Final = "display"


def load(conn: sqlite3.Connection) -> DisplayOptions:
    """The stored options; whatever is missing or makes no sense has its default.

    A stored ``brightness`` is from before 23.12.2026 and does not count any more.
    """
    stored = settings.get(conn, OPTIONS_KEY, None)
    if not isinstance(stored, dict):
        return DisplayOptions()
    default = DisplayOptions()
    dark = stored.get("dark_after_s")
    if not isinstance(dark, int) or isinstance(dark, bool):
        return default
    return DisplayOptions(dark_after_s=max(dark, 0))


def save(conn: sqlite3.Connection, options: DisplayOptions) -> None:
    value: dict[str, JsonValue] = {"dark_after_s": options.dark_after_s}
    settings.save(conn, {OPTIONS_KEY: value})
