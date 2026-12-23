# SPDX-License-Identifier: GPL-3.0-only
"""Persistence: SQLite database, migrations and the functions that read and write it.

The functions in :mod:`.settings`, :mod:`.programs`, :mod:`.program_runs`,
:mod:`.calibrations`, :mod:`.history` and :mod:`.auth` take a ``sqlite3.Connection`` and
are meant to be passed to :meth:`Database.write` or :meth:`Database.read`, for example::

    await db.write(lambda conn: settings.save(conn, {"setpoint.temperature": 14.0}))
"""

from reifeos.db import auth, calibrations, history, program_runs, programs, settings, timelapses
from reifeos.db.database import Database, DatabaseClosedError
from reifeos.db.migrate import MigrationError

__all__ = [
    "Database",
    "DatabaseClosedError",
    "MigrationError",
    "auth",
    "calibrations",
    "history",
    "program_runs",
    "programs",
    "settings",
    "timelapses",
]
