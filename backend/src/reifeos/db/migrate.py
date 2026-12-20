# SPDX-License-Identifier: GPL-3.0-only
"""Numbered schema migrations.

Every schema change is a file ``NNNN_short_name.sql`` in :mod:`reifeos.db.migrations`.
The number of the last applied migration is stored in ``PRAGMA user_version``. Each
migration runs in its own transaction together with the version bump, so a failing
migration leaves the database exactly as it was before.

Migrations are never edited after they were merged; a change is a new file.
"""

import logging
import re
import sqlite3
from dataclasses import dataclass
from importlib import resources

logger = logging.getLogger(__name__)

_FILENAME = re.compile(r"^(?P<version>\d{4})_(?P<name>[a-z0-9_]+)\.sql$")


class MigrationError(Exception):
    """The schema cannot be brought to the version this code expects."""


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    sql: str


def load_migrations() -> list[Migration]:
    """All migrations shipped with this package, sorted and checked for gaps."""
    migrations = []
    for entry in resources.files("reifeos.db.migrations").iterdir():
        match = _FILENAME.match(entry.name)
        if match:
            migrations.append(
                Migration(int(match["version"]), match["name"], entry.read_text(encoding="utf-8"))
            )
    migrations.sort(key=lambda m: m.version)
    expected = list(range(1, len(migrations) + 1))
    if [m.version for m in migrations] != expected:
        raise MigrationError(f"Migrations must be numbered 1..n without gaps, got {migrations}")
    return migrations


def schema_version(conn: sqlite3.Connection) -> int:
    version: int = conn.execute("PRAGMA user_version").fetchone()[0]
    return version


def migrate(conn: sqlite3.Connection, migrations: list[Migration] | None = None) -> list[int]:
    """Apply all pending migrations and return the versions that were applied.

    ``conn`` must be in autocommit mode (``autocommit=True``); transactions are
    controlled here explicitly.
    """
    migrations = load_migrations() if migrations is None else migrations
    latest = migrations[-1].version if migrations else 0
    current = schema_version(conn)
    if current > latest:
        raise MigrationError(
            f"Die Datenbank hat Schema-Version {current}, diese ReifeOS-Version kennt nur "
            f"bis {latest}. Bitte die passende ReifeOS-Version installieren."
        )

    applied = []
    for migration in migrations:
        if migration.version <= current:
            continue
        logger.info("Applying migration %04d_%s", migration.version, migration.name)
        try:
            # executescript() does no implicit transaction handling in autocommit mode,
            # so BEGIN ... COMMIT around the script makes it atomic.
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{migration.sql}\n;"
                f"PRAGMA user_version = {migration.version};\nCOMMIT;"
            )
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(
                f"Migration {migration.version:04d}_{migration.name} failed: {exc}"
            ) from exc
        applied.append(migration.version)
    return applied
