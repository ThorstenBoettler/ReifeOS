# SPDX-License-Identifier: GPL-3.0-only
"""Data backup onto an NFS or SMB share, while the control keeps running (step 3.5).

Pi-Ager copies the whole SD card with ``dd`` and stops its control for it, for hours over
WLAN. ReifeOS backs up its data instead (decided for ReifeOS): one file
``<name>_<YYYY-MM-DD-HHMMSS>.tar.gz`` (``…_auto.tar.gz`` if made automatically) with

* ``reifeos.sqlite3``: a consistent copy of the database, made with SQLite's backup
  while the service keeps writing, and checked (``PRAGMA quick_check``);
* ``reifeos.toml``: the configuration file, if there is one;
* ``credentials.json``: the access data of messages, MQTT and the SMB share, if any, so
  that nothing has to be typed in again after a restore (the share should therefore not be
  readable for everyone);
* ``manifest.json``: ReifeOS version, database version, host and time.

:mod:`reifeos.restore` puts such a file back (0.17.0).

The service packs the file beside its database and hands it to the system helper
(:mod:`reifeos.helper.backup`), which mounts the share and copies it there; then the local
copies are deleted again. Where to (``protocol``, ``share``, ``options``), under which name and
how many to keep is stored as setting ``backup``; the result is an event (``backup_finished``
or ``backup_failed``), which the messages can report.

Before it packs anything, the service lets the helper try the share out: a wrong password or
a NAS that is off shows at once, not after minutes of copying (0.10.1).

Besides a backup by hand there are automatic ones, every ``auto_days`` days at ``auto_at``
(0.11.0). :meth:`Backup.keep_schedule` looks regularly whether one is due; when, says
:mod:`reifeos.backup_plan`. Old ones are deleted, those made by hand never (0.11.1).

An SMB share needs a user and a password (:class:`ShareLogin`). They are not in the database
but with the other access data (:mod:`reifeos.notify.credentials`).
"""

import asyncio
import contextlib
import io
import json
import logging
import os
import shutil
import socket
import sqlite3
import tarfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from reifeos import backup_plan
from reifeos.backup_plan import Plan
from reifeos.core.events import EventLog
from reifeos.db import Database, settings
from reifeos.helper import checks
from reifeos.helper.client import HelperClient
from reifeos.helper.protocol import HelperError, InvalidRequestError
from reifeos.notify.channels import MASK
from reifeos.notify.credentials import CredentialsError, CredentialStore

logger = logging.getLogger(__name__)

BACKUP_KEY: Final = "backup"
FORMAT: Final = 1
SNAPSHOT_NAME: Final = ".backup.sqlite3"
ARCHIVE_NAME: Final = ".backup.tar.gz"
STORE_TIMEOUT_S: Final = 3600.0
"""A slow WLAN and a big database: give it an hour."""
CHECK_TIMEOUT_S: Final = 150.0
"""Mounting may take a minute, unmounting too if the NAS goes away in between."""
AUTO_DAYS_MAX: Final = 365
FIRST_LOOK_S: Final = 300.0
"""After a start the network and the clock of the Pi need a moment."""
LOOK_S: Final = 30.0
"""How often the service looks whether an automatic backup is due."""
SPACE_MARGIN: Final = 16 * 1024 * 1024
FINISHED_KIND: Final = "backup_finished"
FAILED_KIND: Final = "backup_failed"


class BackupSettings(BaseModel):
    """Where the backup goes (as Pi-Ager's table ``config_nfs_backup``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: Literal["nfs", "smb"] = "nfs"
    """How the NAS offers the share; SMB asks for a user and a password."""
    share: str | None = None
    """``host:/path`` (NFS) or ``//host/share`` (SMB); ``None``: not set up."""
    options: str = "soft"
    """Mount options, comma separated (``nosuid,nodev,noexec`` always apply)."""
    name: str | None = None
    """Start of the file name; ``None``: ``ReifeOS-<host name>``."""
    keep: int = Field(default=3, ge=1, le=checks.KEEP_MAX)
    """Automatic backups of this name to keep, the oldest beyond are deleted. Those made by
    hand do not count and are never deleted."""
    auto_days: int | None = Field(default=None, ge=1, le=AUTO_DAYS_MAX)
    """An automatic backup every so many days; ``None``: only by hand."""
    auto_at: str = Field(default="03:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    """When on that day, ``HH:MM`` in the Pi's time zone."""

    @field_validator("share")
    @classmethod
    def _share(cls, value: str | None, info: ValidationInfo) -> str | None:
        smb = info.data.get("protocol") == "smb"
        return None if value is None else _checked(checks.smb_share if smb else checks.share, value)

    @field_validator("options")
    @classmethod
    def _options(cls, value: str, info: ValidationInfo) -> str:
        smb = info.data.get("protocol") == "smb"
        return ",".join(_checked(checks.smb_options if smb else checks.mount_options, value))

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _checked(checks.backup_name, value)

    def file_name(self, host: str) -> str:
        if self.name is not None:
            return self.name
        # host names have letters, digits and minus only
        return checks.backup_name(f"ReifeOS-{host}"[:64])


class ShareLogin(BaseModel):
    """Who the Pi is on an SMB share."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    user: str
    """Name on the NAS, with a domain in front if it needs one: ``DOMAIN\\name``."""
    password: str = Field(default="", repr=False)

    @field_validator("user")
    @classmethod
    def _user(cls, value: str) -> str:
        return _checked(checks.smb_user, value)

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        return _checked(checks.smb_password, value)


class BackupView(BackupSettings):
    """The settings and the login together, as the API shows them."""

    user: str | None = None
    """SMB: the user on the NAS, if needed as ``DOMAIN\\name``."""
    password: str = Field(default="", repr=False)
    """SMB: ``***`` once stored; ``***`` sent back keeps it."""

    @classmethod
    def of(cls, value: BackupSettings, login: ShareLogin | None) -> Self:
        shown = value.model_dump()
        if login is not None and value.protocol == "smb":
            shown |= {"user": login.user, "password": MASK if login.password else ""}
        return cls(**shown)


class BackupSetup(BackupView):
    """The same as the API takes it: an SMB share needs a user."""

    @model_validator(mode="after")
    def _login(self) -> Self:
        if self.protocol == "nfs":
            if self.user or self.password:
                raise ValueError("Benutzer und Passwort gibt es nur bei SMB, NFS kennt keine.")
        elif self.share is not None and not self.user:
            raise ValueError("Für eine SMB-Freigabe fehlt der Benutzer.")
        if self.user:
            _checked(checks.smb_user, self.user)
            _checked(checks.smb_password, self.password)
        if self.auto_days is not None and self.share is None:
            raise ValueError("Für das automatische Backup fehlt die Freigabe.")
        return self

    def settings(self) -> BackupSettings:
        return BackupSettings(**self.model_dump(exclude={"user", "password"}))

    def login(self, stored: ShareLogin | None) -> ShareLogin | None:
        """The login to store; a password sent as ``***`` comes from ``stored``."""
        if not self.user:
            return None
        if self.password != MASK:
            return ShareLogin(user=self.user, password=self.password)
        if stored is None:
            raise ValueError("Es ist noch kein Passwort gespeichert.")
        return ShareLogin(user=self.user, password=stored.password)


def _checked[T](check: Callable[[object], T], value: object) -> T:
    try:
        return check(value)
    except InvalidRequestError as exc:
        raise ValueError(str(exc)) from None


def from_piager(rows: list[dict[str, Any]]) -> tuple[BackupSettings | None, str]:
    """The active row of Pi-Ager's ``config_nfs_backup``, and a warning if any.

    ``None`` without a share. Mount options that ReifeOS does not allow are dropped.
    """
    row = next((r for r in rows if str(r.get("active")) in ("1", "1.0")), None)
    share = str(row.get("nfsvol") or "").strip() if row is not None else ""
    if row is None or not share:
        return None, ""
    keep = row.get("number_of_backups")
    values: dict[str, Any] = {
        "share": share,
        "name": str(row.get("backup_name") or "").strip() or None,
        "keep": min(max(int(keep), 1), checks.KEEP_MAX) if isinstance(keep, int | float) else 3,
    }
    options = str(row.get("nfsopt") or "").strip()
    warning = ""
    if options:
        try:
            values["options"] = ",".join(checks.mount_options(options))
        except InvalidRequestError as exc:
            warning = f"NFS-Optionen „{options}“ nicht übernommen ({exc}), es gilt „soft“"
    try:
        return BackupSettings.model_validate(values), warning
    except ValidationError as exc:
        problems = "; ".join(str(error["msg"]) for error in exc.errors())
        return None, f"Backup-Einstellungen nicht übernommen: {problems}"


def load_settings(conn: sqlite3.Connection) -> BackupSettings:
    value = settings.get(conn, BACKUP_KEY)
    if value is None:
        return BackupSettings()
    try:
        return BackupSettings.model_validate(value)
    except ValidationError as exc:
        logger.warning("Stored backup settings are invalid, using none: %s", exc)
        return BackupSettings()


def save_settings(conn: sqlite3.Connection, value: BackupSettings) -> None:
    settings.save(conn, {BACKUP_KEY: value.model_dump(mode="json")})


class BackupError(Exception):
    """A backup cannot start or failed; the message says why, in German."""


class BackupRunningError(BackupError):
    """There is one already."""


@dataclass(slots=True)
class BackupResult:
    at: int
    """When it ended, unix seconds."""
    ok: bool
    message: str
    file: str | None = None
    bytes: int | None = None
    removed: list[str] = field(default_factory=list)
    seconds: float = 0.0
    auto: bool = False
    """Made by the schedule, not by hand."""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def megabytes(size: int) -> str:
    return f"{size / 1_000_000:.1f} MB".replace(".", ",")


def make_snapshot(database: Path, target: Path) -> int:
    """A consistent, checked copy of the database; returns its database version."""
    target.unlink(missing_ok=True)
    source = sqlite3.connect(database, timeout=30)
    try:
        source.execute("PRAGMA query_only = ON")
        copy = sqlite3.connect(target)
        try:
            source.backup(copy)  # in one step: the copy is of one moment
            copy.execute("PRAGMA journal_mode = DELETE")  # a single file, without -wal
            check = copy.execute("PRAGMA quick_check").fetchone()[0]
            if check != "ok":
                raise BackupError(f"Die Kopie der Datenbank ist fehlerhaft: {check}")
            version: int = copy.execute("PRAGMA user_version").fetchone()[0]
        finally:
            copy.close()
    finally:
        source.close()
    return version


def write_archive(target: Path, members: list[tuple[str, Path]], manifest: dict[str, Any]) -> None:
    """Pack ``members`` (name in the archive, file) and the manifest as tar.gz."""
    target.unlink(missing_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w|gz") as archive:
        data = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size, info.mtime, info.mode = len(data), int(manifest["created_at"]), 0o600
        archive.addfile(info, io.BytesIO(data))
        for name, path in members:
            info = archive.gettarinfo(str(path), arcname=name)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o600
            with path.open("rb") as file:
                archive.addfile(info, file)


class Backup:
    """Makes a backup on request or when one is due, one at a time."""

    def __init__(
        self,
        db: Database,
        database_path: Path,
        files: dict[str, Path | None],
        helper: HelperClient,
        events: EventLog,
        credentials: CredentialStore,
        *,
        version: str,
        host: str | None = None,
        work_dir: Path | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db = db
        self.database_path = database_path
        self.files = files
        """Name in the archive -> file; missing files are left out."""
        self.helper = helper
        self.events = events
        self.credentials = credentials
        """Holds the login of an SMB share."""
        self.version = version
        self.host = host or socket.gethostname()
        self.work_dir = work_dir or database_path.parent
        self.clock = clock
        self.last: BackupResult | None = None
        self._task: asyncio.Task[BackupResult] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def settings(self) -> BackupSettings:
        return await self.db.read(load_settings)

    async def login(self) -> ShareLogin | None:
        """The stored login of the SMB share; ``None`` if there is none that can be used."""
        try:
            value = await asyncio.to_thread(self.credentials.load_backup)
            return None if value is None else ShareLogin.model_validate(value)
        except ValidationError:
            logger.warning("The stored login of the backup's share is invalid, using none")
        except CredentialsError as exc:
            logger.warning("Cannot read the login of the backup's share: %s", exc)
        return None

    async def view(self) -> BackupView:
        config = await self.settings()
        login = await self.login() if config.protocol == "smb" else None
        return BackupView.of(config, login)

    async def configure(self, value: BackupSetup) -> None:
        """Store the settings and the login. :class:`ValueError` if the password is to be
        kept but there is none, :class:`CredentialsError` if it cannot be stored."""
        stored = await self.login()
        login = value.login(stored)
        if login != stored:
            content = None if login is None else login.model_dump()
            await asyncio.to_thread(self.credentials.save_backup, content)
        config = value.settings()
        await self.db.write(lambda conn: save_settings(conn, config))
        await self.update_plan()

    async def plan(self) -> Plan:
        """When the next automatic backup is due."""
        return await self.db.read(backup_plan.load)

    async def update_plan(self) -> Plan:
        """Make the plan follow the settings."""

        def update(conn: sqlite3.Connection) -> Plan:
            config, before = load_settings(conn), backup_plan.load(conn)
            days = config.auto_days if config.share is not None else None
            plan = before.updated(days, config.auto_at, self.clock())
            if plan != before:
                backup_plan.save(conn, plan)
            return plan

        return await self.db.write(update)

    async def keep_schedule(self) -> None:
        """Make the automatic backups, as long as the service runs."""
        await asyncio.sleep(FIRST_LOOK_S)
        while True:
            await self.run_if_due()
            await asyncio.sleep(LOOK_S)

    async def run_if_due(self) -> BackupResult | None:
        """Make the automatic backup if it is due, and plan the next one."""
        plan = await self.update_plan()
        started = self.clock()
        if not plan.due(started):
            return None
        try:
            await self.start(auto=True)
        except BackupRunningError:  # one by hand was faster, this one follows it
            return None
        except BackupError as exc:
            result = await self._failed(str(exc), auto=True)
        else:
            assert self._task is not None
            await self.events.emit("backup_started", "info", "Automatisches Backup gestartet.")
            result = await self._task

        def finish(conn: sqlite3.Connection) -> None:
            before = backup_plan.load(conn)  # the settings may have changed meanwhile
            backup_plan.save(conn, before.after(started, self.clock(), ok=result.ok))

        await self.db.write(finish)
        return result

    async def start(self, *, auto: bool = False) -> None:
        """Start a backup in the background; :class:`BackupError` if it cannot start."""
        config, login = await self.ready()
        if self.running:
            raise BackupRunningError("Es läuft schon ein Backup.")
        self._task = asyncio.create_task(self.run(config, login, auto=auto), name="backup")

    async def ready(self) -> tuple[BackupSettings, ShareLogin | None]:
        """The settings and the login; :class:`BackupError` if something is missing."""
        config = await self.settings()
        if config.share is None:
            raise BackupError("Das Backup ist noch nicht eingerichtet (Freigabe fehlt).")
        login = await self.login() if config.protocol == "smb" else None
        if config.protocol == "smb" and login is None:
            raise BackupError("Für die SMB-Freigabe fehlen Benutzer und Passwort.")
        return config, login

    async def check(self) -> None:
        """Try the share out: mount it, write a small file, delete it. :class:`BackupError`
        or :class:`HelperError` say why a backup would not arrive."""
        if self.running:
            raise BackupError("Es läuft gerade ein Backup, geprüft wird erst danach wieder.")
        await self._check(*await self.ready())

    async def wait(self) -> BackupResult | None:
        """The running backup's result (for tests and the end of the service)."""
        return await self._task if self._task is not None else self.last

    async def _failed(self, reason: str, *, auto: bool) -> BackupResult:
        what = "Automatisches Backup" if auto else "Backup"
        await self.events.emit(FAILED_KIND, "warning", f"{what} gescheitert: {reason}")
        self.last = BackupResult(int(self.clock()), False, reason, auto=auto)
        return self.last

    async def run(
        self, config: BackupSettings, login: ShareLogin | None = None, *, auto: bool = False
    ) -> BackupResult:
        started = time.monotonic()
        try:
            stored = await self._run(config, login, auto=auto)
        except (BackupError, HelperError) as exc:
            result = await self._failed(str(exc), auto=auto)
        except Exception as exc:
            logger.exception("Backup failed")
            result = await self._failed(f"Interner Fehler: {exc}", auto=auto)
        else:
            removed = stored.get("removed", [])
            size = int(stored.get("bytes", 0))
            what = "Automatisches Backup" if auto else "Backup"
            text = f"{what} {stored.get('file')} gespeichert ({megabytes(size)})"
            if len(removed) == 1:
                text += ", 1 altes gelöscht"
            elif removed:
                text += f", {len(removed)} alte gelöscht"
            result = BackupResult(
                int(self.clock()),
                True,
                text + ".",
                file=str(stored.get("file")),
                bytes=size,
                removed=list(removed),
                auto=auto,
            )
            await self.events.emit(
                FINISHED_KIND, "info", result.message, data={"file": result.file, "bytes": size}
            )
        result.seconds = round(time.monotonic() - started, 1)
        self.last = result
        return result

    def _check_space(self) -> None:
        database = SPACE_MARGIN
        for suffix in ("", "-wal"):
            with contextlib.suppress(OSError):
                database += Path(f"{self.database_path}{suffix}").stat().st_size
        needed = database * 3 // 2  # the copy and the packed file beside it
        free = shutil.disk_usage(self.work_dir).free
        if free < needed:
            raise BackupError(
                f"Auf der SD-Karte ist zu wenig Platz für das Backup "
                f"({megabytes(free)} frei, {megabytes(needed)} nötig)."
            )

    def _pack(self, snapshot: Path, packed: Path) -> int:
        """Copy the database and pack everything; returns the size of the packed file."""
        self._check_space()
        logger.info("Backup: copying the database")
        schema = make_snapshot(self.database_path, snapshot)
        members = [("reifeos.sqlite3", snapshot)]
        members += [(name, path) for name, path in self.files.items() if path and path.is_file()]
        names = [name for name, _ in members]
        manifest = {
            "format": FORMAT,
            "reifeos": self.version,
            "schema": schema,
            "host": self.host,
            "created_at": int(self.clock()),
            "files": names,
        }
        logger.info("Backup: packing %s", ", ".join(names))
        write_archive(packed, members, manifest)
        snapshot.unlink(missing_ok=True)
        return packed.stat().st_size

    async def _run(
        self, config: BackupSettings, login: ShareLogin | None, *, auto: bool
    ) -> dict[str, Any]:
        snapshot = self.work_dir / SNAPSHOT_NAME
        packed = self.work_dir / ARCHIVE_NAME
        await self._check(config, login)  # nothing is copied for a NAS that takes nothing
        try:
            size = await asyncio.to_thread(self._pack, snapshot, packed)
            return await self._store(config, login, packed, size, auto=auto)
        finally:
            for path in (snapshot, packed):
                await asyncio.to_thread(path.unlink, missing_ok=True)

    def share_args(self, config: BackupSettings, login: ShareLogin | None) -> dict[str, Any]:
        """How the system helper reaches the share."""
        args: dict[str, Any] = {
            "protocol": config.protocol,
            "share": config.share,
            "options": config.options,
            "name": config.file_name(self.host),
        }
        if login is not None:
            args |= {"user": login.user, "password": login.password}
        return args

    async def _check(self, config: BackupSettings, login: ShareLogin | None) -> None:
        logger.info("Backup: checking %s", config.share)
        args = self.share_args(config, login)
        await self.helper.call("backup.check", args, timeout_s=CHECK_TIMEOUT_S)

    async def _store(
        self,
        config: BackupSettings,
        login: ShareLogin | None,
        packed: Path,
        size: int,
        *,
        auto: bool,
    ) -> dict[str, Any]:
        args = self.share_args(config, login)
        args |= {"keep": config.keep, "size": size, "auto": auto}
        logger.info("Backup: storing %d bytes on %s", size, config.share)
        fd = os.open(packed, os.O_RDONLY)  # the client closes it once sent
        result = await self.helper.call("backup.store", args, fds=[fd], timeout_s=STORE_TIMEOUT_S)
        if not isinstance(result, dict):
            raise BackupError("Der Systemhelfer hat keine Datei genannt.")
        return result
