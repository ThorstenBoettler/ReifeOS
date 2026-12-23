# SPDX-License-Identifier: GPL-3.0-only
"""The database around an update (step 5.2): save, bring up to date, put back.

The update runs as root, but these steps run as the user of the service
(``reifeos database ...``): SQLite creates ``-wal`` and ``-shm`` files beside the
database, and if root owned them, the service could no longer open its database.
"""

import contextlib
import sqlite3
from pathlib import Path

from reifeos.backup import BackupError, make_snapshot
from reifeos.db.database import connect
from reifeos.db.migrate import MigrationError, migrate, schema_version


class DatabaseStepError(Exception):
    """A step did not work; ``str()`` says why, in German."""


def save(database: Path, target: Path) -> int:
    """A checked copy of ``database`` in ``target``; returns its schema version."""
    if not database.is_file():
        raise DatabaseStepError(f"Die Datenbank {database} fehlt")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        return make_snapshot(database, target)
    except (BackupError, sqlite3.Error, OSError) as exc:
        target.unlink(missing_ok=True)
        raise DatabaseStepError(f"Die Datenbank ließ sich nicht sichern: {exc}") from None


def bring_up_to_date(database: Path) -> tuple[int, int]:
    """Apply the migrations of this version; returns the schema version before and after."""
    try:
        conn = connect(database)
    except (sqlite3.Error, RuntimeError) as exc:
        raise DatabaseStepError(f"Die Datenbank lässt sich nicht öffnen: {exc}") from None
    try:
        before = schema_version(conn)
        migrate(conn)
        return before, schema_version(conn)
    except (MigrationError, sqlite3.Error) as exc:
        raise DatabaseStepError(str(exc)) from None
    finally:
        conn.close()


def put_back(database: Path, saved: Path) -> int:
    """Replace ``database`` with the copy ``saved`` (only while the service is stopped);
    returns the schema version. The ``-wal`` file of the replaced database goes too:
    SQLite would otherwise apply it to the copy."""
    try:
        source = sqlite3.connect(f"file:{saved}?mode=ro", uri=True)
        try:
            check = source.execute("PRAGMA quick_check").fetchone()[0]
            if check != "ok":
                raise DatabaseStepError(f"Die Sicherung {saved} ist fehlerhaft: {check}")
            tmp = database.with_name(database.name + ".restore")
            tmp.unlink(missing_ok=True)
            copy = sqlite3.connect(tmp)
            try:
                source.backup(copy)
                version: int = copy.execute("PRAGMA user_version").fetchone()[0]
            finally:
                copy.close()
        finally:
            source.close()
        with contextlib.suppress(OSError):
            tmp.chmod(database.stat().st_mode & 0o777)
        for suffix in ("-wal", "-shm"):
            database.with_name(database.name + suffix).unlink(missing_ok=True)
        tmp.replace(database)
    except (sqlite3.Error, OSError) as exc:
        raise DatabaseStepError(f"Die Sicherung ließ sich nicht zurückspielen: {exc}") from None
    return version
