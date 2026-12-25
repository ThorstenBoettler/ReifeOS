# SPDX-License-Identifier: GPL-3.0-only
"""The demo mode (0.22.0): a simulated cabinet to try things out and to show ReifeOS.

``[hardware] demo = true`` puts the simulator in place of the real sensors and relays, which
stay off. What it measures must not get into the history of the real cabinet, and what
somebody tries out must not change its settings, so the demo has a database of its own in
``<data_dir>/demo`` (:attr:`reifeos.config.Settings.state_dir`):

* It begins as a copy of the real one without the history: settings, programs, users with
  their logins, calibrations and languages, but no measurements, events, runs and pictures.
  A cabinet that is not set up yet gets the defaults of the control, so there is something
  to see (:func:`set_up`).
* It has no access data (``credentials.json``), so no simulated alarm reaches anybody.
* There are no backups of it, and no updates while it is on.
* It stays over a restart, and is gone once the service runs without the demo mode again
  (:func:`clear`): the next demo begins anew.

The page "Hardware" switches it (``PUT /api/system/demo``); the system helper writes the
configuration and restarts the service, as for the parts in the cabinet.
"""

import logging
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Final

from reifeos import timelapse, weight_goals
from reifeos.config import DATABASE_FILENAME, DEMO_DIRNAME, Settings
from reifeos.control import settings as control
from reifeos.db import settings as stored

logger = logging.getLogger(__name__)

HISTORY: Final = frozenset(
    {
        "measurements",
        "relay_changes",
        "events",
        "program_runs",
        "timelapses",
        "timelapse_pictures",
    }
)
"""The tables that begin empty."""
ABOUT_HISTORY: Final = (weight_goals.KEY, weight_goals.TOLD_KEY, timelapse.SKIP_RUN_KEY)
"""Settings that only mean something together with the history."""

EVENT: Final = "demo_mode"
BEGINS: Final = "Demo-Modus: ein simulierter Schrank mit eigenen Daten."
ENDED: Final = "Demo-Modus beendet, es gelten wieder die Daten von vorher."


def prepare(settings: Settings) -> bool:
    """Before the database is opened: give a new demo its data; whether it is a new one."""
    if not settings.hardware.demo:
        return False
    target = settings.database_path
    if target.exists():
        logger.info("The demo mode goes on, its data are in %s", settings.state_dir)
        return False
    settings.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    own = settings.data_dir / DATABASE_FILENAME
    if own.exists():
        # under another name until it is complete: a power cut must not leave half of it
        unfinished = target.with_name(f"{target.name}.new")
        unfinished.unlink(missing_ok=True)
        copy_without_history(own, unfinished)
        unfinished.replace(target)
    logger.info("The demo mode begins, its data are in %s", settings.state_dir)
    return True


def set_up(conn: sqlite3.Connection) -> None:
    """For a new demo of a cabinet without control settings: those of a new Pi-Ager."""
    if control.load(conn).climate is not None:
        return
    stored.save(conn, {control.CLIMATE_KEY: control.ClimateSettings().model_dump(mode="json")})


def clear(settings: Settings) -> bool:
    """Remove the data of a demo that is over; whether there were any."""
    if settings.hardware.demo:
        return False
    folder = settings.data_dir / DEMO_DIRNAME
    if not (folder / DATABASE_FILENAME).exists():
        return False
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        # the service must run; the next start tries again
        logger.warning("Could not remove the data of the demo mode: %s", exc)
        return False
    logger.info("The demo mode is over, its data are removed")
    return True


def copy_without_history(source: Path, target: Path) -> None:
    """A new database ``target`` like ``source``, with the tables of :data:`HISTORY` empty.

    Tables of later versions are copied unless they are listed there. The version of the
    schema goes along, so the service brings an older database up to date as usual.
    """
    with closing(sqlite3.connect(target, autocommit=True)) as conn:
        conn.execute("ATTACH DATABASE ? AS own", (str(source),))
        conn.execute("BEGIN")
        objects = conn.execute(
            "SELECT type, name, sql FROM own.sqlite_schema "
            "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite~_%' ESCAPE '~' "
            "ORDER BY type != 'table', rowid"  # the tables first, then what is about them
        ).fetchall()
        for kind, name, sql in objects:
            conn.execute(sql)
            if kind == "table" and name not in HISTORY:
                conn.execute(f'INSERT INTO main."{name}" SELECT * FROM own."{name}"')
        conn.executemany("DELETE FROM main.settings WHERE key = ?", [(k,) for k in ABOUT_HISTORY])
        version = int(conn.execute("PRAGMA own.user_version").fetchone()[0])
        conn.execute(f"PRAGMA main.user_version = {version}")
        conn.execute("COMMIT")
