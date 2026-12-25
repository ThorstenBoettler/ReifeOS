# SPDX-License-Identifier: GPL-3.0-only
"""When the next automatic backup is due (0.11.0), see :mod:`reifeos.backup`.

Every so many days at a time of the day, in the Pi's time zone. The plan is stored, so it
survives a restart, and a backup that was missed while the Pi was off is made up for:

* the first one comes at the next occurrence of the time;
* after a good one the next follows ``days`` days later;
* after a failed one the next try is at the same time on the next day, not only after
  ``days`` days.

Changed settings count from the last good automatic backup, but never start one at once.
Backups made by hand do not move the plan.
"""

import sqlite3
import time
from typing import Final, Self

from pydantic import BaseModel, ConfigDict, ValidationError

from reifeos.db import settings

PLAN_KEY: Final = "backup_plan"


def on_day(moment: float, days: int, at: str) -> int:
    """The time ``at`` (``HH:MM``) on the day ``days`` after the one of ``moment``."""
    hour, minute = (int(part) for part in at.split(":"))
    day = time.localtime(moment)
    # mktime sorts out the end of the month, -1 lets it look up summer time
    return int(
        time.mktime((day.tm_year, day.tm_mon, day.tm_mday + days, hour, minute, 0, 0, 0, -1))
    )


def next_occurrence(now: float, at: str) -> int:
    today = on_day(now, 0, at)
    return today if today > now else on_day(now, 1, at)


class Plan(BaseModel):
    """The stored plan and the settings it was made for."""

    model_config = ConfigDict(frozen=True)

    days: int | None = None
    """``None``: no automatic backups."""
    at: str = ""
    next_at: int | None = None
    """When the next one is due, unix seconds."""
    last_at: int | None = None
    """When the last good one started."""

    def due(self, now: float) -> bool:
        return self.next_at is not None and now >= self.next_at

    def updated(self, days: int | None, at: str, now: float) -> Self:
        """The plan for these settings: the same one as long as they have not changed."""
        if days is None:
            return type(self)(last_at=self.last_at)
        # further off than possible: it was made while the clock was wrong
        possible = self.next_at is not None and self.next_at <= on_day(now, days + 1, at)
        if possible and (self.days, self.at) == (days, at):
            return self
        following = next_occurrence(now, at)
        if self.last_at is not None and self.last_at <= now:
            following = max(following, on_day(self.last_at, days, at))
        return type(self)(days=days, at=at, next_at=following, last_at=self.last_at)

    def after(self, started: float, now: float, *, ok: bool) -> Self:
        """The plan once the backup that was due is through."""
        if self.days is None:  # switched off in the meantime
            return self
        if not ok:
            return self.model_copy(update={"next_at": next_occurrence(now, self.at)})
        following = max(on_day(started, self.days, self.at), next_occurrence(now, self.at))
        return self.model_copy(update={"next_at": following, "last_at": int(started)})


def load(conn: sqlite3.Connection) -> Plan:
    try:
        return Plan.model_validate(settings.get(conn, PLAN_KEY) or {})
    except ValidationError:
        return Plan()


def save(conn: sqlite3.Connection, plan: Plan) -> None:
    settings.save(conn, {PLAN_KEY: plan.model_dump(mode="json")})
