# SPDX-License-Identifier: GPL-3.0-only
"""Checking an unpacked backup and getting it ready, while the control keeps running.

The database is checked and brought to the version this ReifeOS expects right here, on the
copy: neither a damaged one nor a failing migration can get as far as stopping the service,
and the change itself is quick. What is in it (:class:`Contents`) is for the person who has
to decide.
"""

import logging
import os
import sqlite3
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import ValidationError

from reifeos.config import CREDENTIALS_FILENAME, DATABASE_FILENAME, Settings
from reifeos.control import operation
from reifeos.db import program_runs, users
from reifeos.db.database import connect
from reifeos.db.migrate import MigrationError, load_migrations, migrate, schema_version
from reifeos.helper.hardware import describe
from reifeos.notify.credentials import CredentialsError, CredentialStore
from reifeos.restore.archive import DAMAGED, Manifest, RestoreError
from reifeos.restore.folder import CONFIG_NAME

logger = logging.getLogger(__name__)

type ConfigState = Literal["missing", "same", "different", "unusable"]
"""The configuration file in the backup, compared with the one on the Pi."""

FIXED: Final = ("data_dir", "update.repository")
"""What a backup must not change: where the data are, and where root loads updates from."""


@dataclass(frozen=True, slots=True)
class Contents:
    """What a person wants to know before it replaces everything."""

    users: tuple[str, ...]
    """Who can log in afterwards."""
    measured_from: int | None
    measured_to: int | None
    """The first and the last measurement, unix seconds; ``None``: there are none."""
    control: bool
    """The control runs afterwards; ``False``: it was stopped."""
    program: str | None
    """The aging program that goes on afterwards."""
    program_phase: int | None
    program_phases: int
    credentials: bool
    """The access data of the messages and the share are in it."""
    config: ConfigState
    config_changes: tuple[str, ...]
    """The keys that differ, e.g. ``hardware.scales``, if ``config`` is ``different``."""


def check(folder: Path, manifest: Manifest, version: str, config_file: Path | None) -> Contents:
    """Check the files in ``folder`` and bring the database up to date.

    ``config_file`` is the configuration of the running service, ``version`` its version.
    """
    credentials = _check_credentials(folder / CREDENTIALS_FILENAME)
    config, changes = compare_config(folder / CONFIG_NAME, config_file)
    if manifest.schema_version > load_migrations()[-1].version:
        raise _too_new(manifest, version)
    database = folder / DATABASE_FILENAME
    try:
        conn = connect(database)
        try:
            _bring_up_to_date(conn, manifest, version)
            contents = _contents(conn, credentials, config, changes)
        finally:
            conn.close()  # the last one: everything is in the one file now
    except sqlite3.Error as exc:
        logger.warning("The database in the backup is not usable: %s", exc)
        raise RestoreError(DAMAGED) from None
    _sync(database)
    return contents


def _too_new(manifest: Manifest, version: str) -> RestoreError:
    return RestoreError(
        f"Dieses Backup ist von ReifeOS {manifest.version}, hier läuft {version}. "
        "Bitte zuerst ReifeOS aktualisieren."
    )


def _bring_up_to_date(conn: sqlite3.Connection, manifest: Manifest, version: str) -> None:
    result = conn.execute("PRAGMA quick_check").fetchone()[0]
    if result != "ok":
        logger.warning("The database in the backup is damaged: %s", result)
        raise RestoreError(DAMAGED)
    if schema_version(conn) > load_migrations()[-1].version:
        raise _too_new(manifest, version)
    try:
        migrate(conn)
    except MigrationError as exc:
        raise RestoreError(
            f"Die Datenbank im Backup lässt sich nicht auf den Stand von ReifeOS {version} "
            f"bringen: {exc}"
        ) from None


def _contents(
    conn: sqlite3.Connection, credentials: bool, config: ConfigState, changes: tuple[str, ...]
) -> Contents:
    names = tuple(user.name for user in users.all_users(conn))
    if not names:
        # ReifeOS would then let anyone in the network set the first password
        raise RestoreError("In diesem Backup gibt es keinen Benutzer, der sich anmelden könnte.")
    first, last = conn.execute("SELECT min(ts), max(ts) FROM measurements").fetchone()
    run = program_runs.running(conn)
    return Contents(
        users=names,
        measured_from=first,
        measured_to=last,
        control=operation.is_running(conn),
        program=None if run is None else run.program_name,
        program_phase=None if run is None else run.phase,
        program_phases=0 if run is None else len(run.phases),
        credentials=credentials,
        config=config,
        config_changes=changes,
    )


def _check_credentials(path: Path) -> bool:
    """Whether there are access data; unusable ones are left out, the ones on the Pi stay."""
    if not path.is_file():
        return False
    try:
        CredentialStore(path).load()
    except CredentialsError as exc:
        logger.warning("The access data in the backup are not usable: %s", exc)
        path.unlink()
        return False
    return True


def _sync(path: Path) -> None:
    """Everything is on the SD card, not only on its way there."""
    for name in (path, path.parent):
        fd = os.open(name, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


# --- the configuration ----------------------------------------------------------------------


def parse_config(data: bytes) -> Settings:
    """A configuration file, checked as the service does it when it starts;
    :class:`ValueError` if it would refuse it."""
    try:
        return Settings.model_validate(tomllib.loads(data.decode("utf-8")))
    except ValidationError as exc:
        raise ValueError(describe(exc)) from None


def _flat(value: dict[str, Any], prefix: str = "") -> Iterator[tuple[str, Any]]:
    for key, item in value.items():
        if isinstance(item, dict):
            yield from _flat(item, f"{prefix}{key}.")
        else:
            yield prefix + key, item


def config_changes(new: Settings, current: Settings) -> tuple[str, ...]:
    """The keys whose values differ, e.g. ``hardware.scales``."""
    before = dict(_flat(current.model_dump(mode="json")))
    after = dict(_flat(new.model_dump(mode="json")))
    return tuple(key for key in before | after if before.get(key) != after.get(key))


def compare_config(path: Path, config_file: Path | None) -> tuple[ConfigState, tuple[str, ...]]:
    """The configuration of the backup beside the one of the service."""
    if not path.is_file():
        return "missing", ()
    if config_file is None:
        return "unusable", ()
    try:
        changes = config_changes(
            parse_config(path.read_bytes()), parse_config(config_file.read_bytes())
        )
    except (OSError, ValueError) as exc:
        logger.warning("The configuration in the backup is not usable: %s", exc)
        return "unusable", ()
    if any(key in FIXED for key in changes):
        logger.warning("The configuration in the backup has another %s", " or ".join(FIXED))
        return "unusable", ()
    return ("different", changes) if changes else ("same", ())
