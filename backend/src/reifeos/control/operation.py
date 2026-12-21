# SPDX-License-Identifier: GPL-3.0-only
"""Start and stop of the control, kept in the database (step 2.10).

Pi-Ager keeps ``status_pi_ager`` in its table ``current_values``: the start/stop button
on the display and the web page set it, and after a restart Pi-Ager only controls if it
is 1. ReifeOS keeps it in the settings table under ``running`` (``true`` if missing).
Stopping also stops a running aging program, as both of Pi-Ager's stop buttons do.
"""

import sqlite3

from reifeos.db import program_runs, settings
from reifeos.db.program_runs import ProgramRun

RUNNING_KEY = "running"


def is_running(conn: sqlite3.Connection) -> bool:
    """Whether the control should run (it does unless it was stopped)."""
    return settings.get(conn, RUNNING_KEY, True) is not False


def start(conn: sqlite3.Connection, ts: int | None = None) -> None:
    settings.save(conn, {RUNNING_KEY: True}, ts)


def stop(conn: sqlite3.Connection, ts: int | None = None) -> ProgramRun | None:
    """Stop the control and a running aging program; returns that program, if any."""
    settings.save(conn, {RUNNING_KEY: False}, ts)
    return program_runs.stop(conn, ts)
