# SPDX-License-Identifier: GPL-3.0-only
"""Putting a backup in place (0.17.0): ``reifeos restore run``, as root in its own unit.

The service has unpacked and checked the backup and brought its database up to date
(:mod:`.staged`), all while the control went on. What is left here is short:

1. Check the configuration of the backup, if it is to be taken over.
2. Stop the service and let ``reifeos restore swap`` put the data in place, as the user of
   the service (:mod:`.swap`). Write the configuration.
3. Start the service and watch it: its API must answer and it must keep running.
4. If anything after the stop fails: stop it again, bring back what was there before and
   start it with that.

What lies in the data folder belongs to the user of the service, and this job is root. So it
does not open anything there itself, but lets a program of that user read the two files it
needs, and it refuses a configuration that would move the data folder or load updates (which
root installs) from somewhere else.
"""

import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from reifeos import __version__
from reifeos.config import Settings
from reifeos.helper.base import Completed
from reifeos.helper.hardware import replace_file
from reifeos.restore.archive import SMALL_MAX, Manifest
from reifeos.restore.folder import CONFIG_NAME, MANIFEST_NAME, RestoreFolder
from reifeos.restore.staged import FIXED, config_changes, parse_config
from reifeos.restore.status import (
    RESTORE_STATUS_NAME,
    RestoreStage,
    RestoreStatus,
    write_status,
)
from reifeos.update.status import STATE_DIR
from reifeos.update.system import (
    SERVICE_USER,
    RealSystem,
    ServiceControl,
    System,
    UpdateError,
    locked,
    must,
)

logger = logging.getLogger(__name__)

SWAP_TIMEOUT_S: Final = 900.0
READ_TIMEOUT_S: Final = 30.0


def made(created_at: int | None) -> str:
    """``Backup vom 25.12.2026 14:05``, in the time zone of the Pi."""
    if created_at is None:
        return "Backup"
    return f"Backup vom {time.strftime('%d.%m.%Y %H:%M', time.localtime(created_at))}"


def _why(exc: Exception) -> str:
    """The reason inside a sentence that goes on."""
    return str(exc).removesuffix(".")


class RestoreJob:
    def __init__(
        self,
        settings: Settings,
        config_file: Path,
        *,
        system: System | None = None,
        state_dir: Path = STATE_DIR,
        program: Path | None = None,
        service_user: str | None = SERVICE_USER,
        version: str = __version__,
    ) -> None:
        self.settings = settings
        self.config_file = config_file
        self.system = system or RealSystem()
        self.state_dir = state_dir
        self.program = program or Path(sys.prefix) / "bin" / "reifeos"
        self.service_user = service_user
        self.version = version
        self.folder = RestoreFolder(settings.data_dir)
        self._started = 0
        self._created_at: int | None = None

    @property
    def status_file(self) -> Path:
        return self.state_dir / RESTORE_STATUS_NAME

    def _status(self, stage: RestoreStage, message: str) -> RestoreStatus:
        status = RestoreStatus(
            created_at=self._created_at,
            stage=stage,
            message=message,
            started_at=self._started,
            updated_at=int(self.system.now()),
        )
        bad = stage in {RestoreStage.FAILED, RestoreStage.ROLLED_BACK}
        level = logging.WARNING if bad else logging.INFO
        logger.log(level, "Restore %s: %s", stage.value, message)
        write_status(self.status_file, status)
        return status

    def run(self, *, with_config: bool) -> RestoreStatus:
        with locked(self.state_dir):
            self._started = int(self.system.now())
            self._status(RestoreStage.PREPARE, "Einspielen wird vorbereitet")
            try:
                self._created_at = self._manifest().created_at
                config = self._new_config() if with_config else None
            except Exception as exc:
                if not isinstance(exc, UpdateError):
                    logger.error("Restore failed", exc_info=exc)
                return self._status(
                    RestoreStage.FAILED,
                    f"{made(self._created_at)} nicht eingespielt: {_why(exc)}. "
                    "ReifeOS läuft weiter wie bisher.",
                )
            return self._switch(config)

    # --- before the stop: the service runs on ---------------------------------------

    def _read(self, name: str) -> bytes:
        """A small file of the backup, read by the user of the service."""
        path = self.folder.ready / name
        done = self.system.run(
            ["head", "-c", str(SMALL_MAX + 1), "--", str(path)],
            timeout=READ_TIMEOUT_S,
            user=self.service_user,
        )
        if not done.ok:
            raise UpdateError(f"Es liegt kein geprüftes Backup bereit ({name} fehlt)")
        data = done.stdout.encode("utf-8")
        if len(data) > SMALL_MAX:
            raise UpdateError(f"{name} im Backup ist zu groß")
        return data

    def _manifest(self) -> Manifest:
        try:
            return Manifest.model_validate_json(self._read(MANIFEST_NAME))
        except ValidationError:
            raise UpdateError("Es liegt kein geprüftes Backup bereit") from None

    def _new_config(self) -> tuple[bytes, Settings]:
        data = self._read(CONFIG_NAME)
        try:
            settings = parse_config(data)
        except ValueError as exc:
            raise UpdateError(f"Die Konfiguration im Backup ist ungültig: {exc}") from None
        if any(key in FIXED for key in config_changes(settings, self.settings)):
            raise UpdateError(
                f"Die Konfiguration im Backup ändert {' oder '.join(FIXED)}, das geht nur direkt "
                "auf dem Pi"
            )
        return data, settings

    # --- the change: from here a failure leads back -----------------------------------

    def _restore(self, action: str) -> Completed:
        """``reifeos restore swap`` or ``undo``, as the user of the service."""
        command = [
            str(self.program),
            "--config",
            str(self.config_file),
            "restore",
            action,
            "--job",
            str(self._started),
        ]
        return self.system.run(command, timeout=SWAP_TIMEOUT_S, user=self.service_user)

    def _write_config(self, data: bytes, like: os.stat_result) -> None:
        replace_file(self.config_file, data, like)

    def _switch(self, config: tuple[bytes, Settings] | None) -> RestoreStatus:
        service = ServiceControl(self.system, self.settings.api)
        old_config: tuple[bytes, os.stat_result] | None = None
        try:
            self._status(RestoreStage.SWITCH, "Halte ReifeOS an")
            must(service.stop(), "Anhalten")
            self._status(RestoreStage.SWITCH, "Spiele das Backup ein")
            must(self._restore("swap"), "Tauschen der Daten")
            if config is not None:
                data, settings = config
                old_config = (self.config_file.read_bytes(), self.config_file.stat())
                replace_file(
                    self.config_file.with_name(self.config_file.name + ".bak"), *old_config
                )
                self._write_config(data, old_config[1])
                service = ServiceControl(self.system, settings.api)
            self._status(RestoreStage.CHECK, "Starte ReifeOS und prüfe, ob es läuft")
            service.start_and_check(self.version)
        except Exception as exc:
            if not isinstance(exc, UpdateError):
                logger.error("Restore failed after stopping the service", exc_info=exc)
            return self._roll_back(old_config, exc)
        return self._status(RestoreStage.DONE, f"{made(self._created_at)} eingespielt.")

    def _roll_back(
        self, old_config: tuple[bytes, os.stat_result] | None, reason: Exception
    ) -> RestoreStatus:
        self._status(
            RestoreStage.SWITCH, f"Fehler: {_why(reason)}. Hole den Stand von vorher zurück"
        )
        problems: list[str] = []
        service = ServiceControl(self.system, self.settings.api)

        def step(what: str, action: Callable[[], Completed | None]) -> None:
            try:
                done = action()
                if done is not None and not done.ok:
                    problems.append(f"{what}: {done.reason()}")
            except Exception as exc:
                logger.exception("Going back: %s failed", what)
                problems.append(f"{what}: {exc}")

        step("Anhalten", service.stop)
        if old_config is not None:
            data, like = old_config
            step("Konfiguration", lambda: self._write_config(data, like))
        step("Daten zurückholen", lambda: self._restore("undo"))
        step("Starten", lambda: service.start_and_check(self.version))
        if problems:
            return self._status(
                RestoreStage.FAILED,
                f"{made(self._created_at)} nicht eingespielt ({_why(reason)}), und der Weg "
                f"zurück hat nicht ganz geklappt: {'; '.join(problems)}. Bitte nachsehen: "
                "journalctl -u reifeos-restore",
            )
        return self._status(
            RestoreStage.ROLLED_BACK,
            f"{made(self._created_at)} nicht eingespielt: {_why(reason)}. ReifeOS läuft "
            "wieder mit dem Stand von vorher.",
        )
