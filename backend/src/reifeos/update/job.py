# SPDX-License-Identifier: GPL-3.0-only
"""The update itself (step 5.2): ``reifeos update run``, as root in its own unit.

1. Load the update file of the release from GitHub (or take a given file), unpack and
   check it (:mod:`.bundle`).
2. Install the new version beside the running one (``install.sh --prepare``) and let it
   check the configuration. Until here the service runs on; anything that fails leaves
   it as it was.
3. Stop the service, save the database (as the user of the service), let the new version
   bring the database up to date, install its system files (``install.sh --activate``,
   which also switches ``/opt/reifeos/current``).
4. Start the service and watch it: its API must answer and it must keep running for a
   while without systemd restarting it.
5. If anything after the stop fails: stop it again, put back the saved database and the
   system files as they were, switch back and start the old version.

The steps run with the program of the old version (this code); from the new version only
its ``install.sh`` and the commands ``reifeos --version``, ``reifeos config`` and
``reifeos database migrate`` are used. Later versions must keep those.
"""

import contextlib
import fcntl
import logging
import pwd
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from reifeos import __version__
from reifeos.config import Settings
from reifeos.helper.base import ENVIRONMENT, Completed
from reifeos.update.bundle import Bundle, BundleError, bundle_name, unpack
from reifeos.update.layout import Layout, LayoutError
from reifeos.update.releases import ReleaseError, Releases
from reifeos.update.status import STATE_DIR, Stage, UpdateStatus, write_status
from reifeos.update.versions import is_newer

logger = logging.getLogger(__name__)

SERVICE: Final = "reifeos.service"
HELPER: Final = "reifeos-helper.service"
SERVICE_USER: Final = "reifeos"
PREPARE_TIMEOUT_S: Final = 60 * 60.0
"""pip on a Zero 2 W with a slow connection."""
START_TIMEOUT_S: Final = 180.0
READY_TIMEOUT_S: Final = 90.0
"""After the start, the API must answer within this time."""
STEADY_S: Final = 30.0
"""… and the service keep running this long."""
POLL_S: Final = 2.0
SPARE_BYTES: Final = 64 * 1024 * 1024
BACKUP_DIRNAME: Final = "update"
"""In the data folder: the database as it was before the last update."""
SYSTEM_FILES: Final = (
    "systemd/journald.conf.d/90-reifeos.conf",
    "systemd/system.conf.d/90-reifeos-watchdog.conf",
    "NetworkManager/dnsmasq-shared.d/90-reifeos-portal.conf",
    "modules-load.d/reifeos.conf",
)
"""Files install.sh writes outside ``/etc/reifeos`` and ``reifeos*`` units."""


class UpdateError(Exception):
    """A step failed; ``str()`` says why, in German."""


class AlreadyRunningError(UpdateError):
    pass


class System(Protocol):
    """What the update does on the Pi (tests replace it)."""

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float = 120.0,
        user: str | None = None,
        capture: bool = True,
    ) -> Completed: ...

    def http_ok(self, url: str) -> bool: ...

    def sleep(self, seconds: float) -> None: ...

    def now(self) -> float: ...


class RealSystem:
    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float = 120.0,
        user: str | None = None,
        capture: bool = True,
    ) -> Completed:
        env = dict(ENVIRONMENT)
        entry = None if user is None else pwd.getpwnam(user)
        if entry is not None:
            env["HOME"] = entry.pw_dir
        logger.debug("Running %s", " ".join(args))
        try:
            done = subprocess.run(
                list(args),
                capture_output=capture,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
                stdin=subprocess.DEVNULL,
                cwd="/",
                check=False,
                user=None if entry is None else entry.pw_uid,
                group=None if entry is None else entry.pw_gid,
                extra_groups=None if entry is None else [],
            )
        except FileNotFoundError:
            raise UpdateError(f"{args[0]} fehlt auf diesem System") from None
        except subprocess.TimeoutExpired:
            raise UpdateError(f"{args[0]} ist nach {timeout:.0f} s nicht fertig geworden") from None
        if capture and done.returncode != 0:
            for line in (done.stderr or done.stdout or "").splitlines()[-20:]:
                logger.info("  %s", line)
        return Completed(done.returncode, done.stdout or "", done.stderr or "")

    def http_ok(self, url: str) -> bool:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with direct.open(url, timeout=3.0) as answer:
                return bool(answer.status == 200)
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self) -> float:
        return time.time()


@dataclass(frozen=True, slots=True)
class UpdateRequest:
    version: str | None = None
    """``None``: the newest release."""
    file: Path | None = None
    """An update file on the Pi instead of loading one from GitHub."""
    simulate_failure: bool = False
    """Fail after the new version started, to try the way back."""


def system_files(etc: Path) -> list[Path]:
    """Everything of ReifeOS that install.sh puts into ``/etc``."""
    files = [
        path
        for pattern in ("systemd/system/reifeos*", "reifeos/*")
        for path in sorted(etc.glob(pattern))
        if path.is_file() and not path.is_symlink()
    ]
    files += [etc / name for name in SYSTEM_FILES if (etc / name).is_file()]
    return files


def _space_used(path: Path) -> int:
    total = 0
    for root, _dirs, names in path.walk():
        for name in names:
            with contextlib.suppress(OSError):
                total += (root / name).lstat().st_size
    return total


class UpdateJob:
    def __init__(
        self,
        settings: Settings,
        config_file: Path,
        *,
        system: System | None = None,
        layout: Layout | None = None,
        releases: Releases | None = None,
        state_dir: Path = STATE_DIR,
        etc: Path = Path("/etc"),
        own_prefix: Path | None = None,
        service_user: str | None = SERVICE_USER,
        version: str = __version__,
    ) -> None:
        self.settings = settings
        self.config_file = config_file
        self.system = system or RealSystem()
        self.layout = layout or Layout()
        self.releases = releases
        self.state_dir = state_dir
        self.etc = etc
        self.own_prefix = own_prefix or Path(sys.prefix)
        self.service_user = service_user
        self.version = version
        self._started = 0
        self._to: str | None = None
        self._installing: str | None = None

    @property
    def status_file(self) -> Path:
        return self.state_dir / "status.json"

    @property
    def work(self) -> Path:
        return self.state_dir / "work"

    def _status(self, stage: Stage, message: str) -> UpdateStatus:
        status = UpdateStatus(
            from_version=self.version,
            to_version=self._to,
            stage=stage,
            message=message,
            started_at=self._started,
            updated_at=int(self.system.now()),
        )
        log = logger.warning if stage in {Stage.FAILED, Stage.ROLLED_BACK} else logger.info
        log("Update %s: %s", stage.value, message)
        write_status(self.status_file, status)
        return status

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir.chmod(0o755)
        with (self.state_dir / "lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise AlreadyRunningError("Es läuft schon ein Update") from None
            yield

    def run(self, request: UpdateRequest) -> UpdateStatus:
        with self._locked():
            self._started = int(self.system.now())
            self._to = request.version
            self._status(Stage.DOWNLOAD, "Update wird vorbereitet")
            try:
                old = self._own_version()
                bundle = self._fetch(request)
                self._to = bundle.version
                if not is_newer(bundle.version, self.version):
                    raise UpdateError(
                        f"ReifeOS {bundle.version} ist nicht neuer als {self.version}"
                    )
                new_program = self._install(bundle, old)
                saved = self._snapshot(self.work / "etc")
            except Exception as exc:
                return self._failed_early(exc)
            return self._switch(bundle, old, new_program, saved, request.simulate_failure)

    # --- before the stop: the service runs on ---------------------------------------

    def _own_version(self) -> str:
        own = self.layout.version_of(self.own_prefix)
        current = self.layout.current_version()
        if own is None or own != current:
            raise UpdateError(
                f"Diese Installation kann sich nicht selbst aktualisieren: ReifeOS läuft nicht "
                f"aus {self.layout.current_link}. Einmal mit deploy.sh oder dem SD-Karten-Image "
                "installieren, dann gehen Updates."
            )
        return own

    def _check_space(self, old: str) -> None:
        database = self.settings.database_path
        needed_opt = _space_used(self.layout.version_dir(old)) + SPARE_BYTES
        needed_data = (database.stat().st_size if database.exists() else 0) + SPARE_BYTES // 2
        free_opt = shutil.disk_usage(self.layout.prefix).free
        data_dir = database.parent if database.parent.exists() else self.layout.prefix
        free_data = shutil.disk_usage(data_dir).free
        same = self.layout.prefix.stat().st_dev == data_dir.stat().st_dev
        if free_opt < needed_opt + (needed_data if same else 0):
            raise UpdateError(
                f"Zu wenig Platz auf der SD-Karte: frei {free_opt // 1_000_000} MB, "
                f"nötig etwa {(needed_opt + (needed_data if same else 0)) // 1_000_000} MB"
            )
        if not same and free_data < needed_data:
            raise UpdateError(f"Zu wenig Platz für die Sicherung der Datenbank in {data_dir}")

    def _fetch(self, request: UpdateRequest) -> Bundle:
        if self.work.exists():
            shutil.rmtree(self.work)
        self.work.mkdir(mode=0o700)
        if request.file is not None:
            archive = request.file
            self._status(Stage.DOWNLOAD, f"Prüfe {archive.name}")
        else:
            releases = self.releases or Releases(self.settings.update.repository)
            try:
                release = (
                    releases.latest()
                    if request.version is None
                    else releases.tagged(request.version)
                )
            except ReleaseError as exc:
                raise UpdateError(str(exc)) from None
            self._to = release.version
            if release.asset is None:
                raise UpdateError(
                    f"ReifeOS {release.version} hat auf GitHub keine Update-Datei "
                    f"({bundle_name(release.version)})"
                )
            if not is_newer(release.version, self.version):
                raise UpdateError(f"ReifeOS {release.version} ist nicht neuer als {self.version}")
            self._status(
                Stage.DOWNLOAD,
                f"Lade ReifeOS {release.version} ({release.asset.size / 1_000_000:.1f} MB)",
            )
            archive = self.work / release.asset.name
            try:
                releases.download(release.asset, archive)
            except ReleaseError as exc:
                raise UpdateError(str(exc)) from None
        try:
            bundle = unpack(archive, self.work / "bundle")
        except BundleError as exc:
            raise UpdateError(str(exc)) from None
        if request.version is not None and bundle.version != request.version:
            raise UpdateError(
                f"Die Update-Datei ist für ReifeOS {bundle.version}, nicht {request.version}"
            )
        return bundle

    def _install(self, bundle: Bundle, old: str) -> Path:
        self._to = bundle.version
        for version in self.layout.prune(keep={old}):
            logger.info("Removed ReifeOS %s to make room", version)
        self._check_space(old)
        self._status(Stage.INSTALL, f"Installiere ReifeOS {bundle.version} neben {old}")
        self._installing = bundle.version
        done = self.system.run(
            ["bash", str(bundle.install_script), "--prepare", str(bundle.wheel),
             str(bundle.requirements)],
            timeout=PREPARE_TIMEOUT_S,
            capture=False,
        )  # fmt: skip
        if not done.ok:
            raise UpdateError(
                f"Installieren hat nicht geklappt (install.sh, Exit-Code {done.returncode}; "
                "Einzelheiten: journalctl -u reifeos-update)"
            )
        program = self.layout.version_dir(bundle.version) / "bin" / "reifeos"
        done = self.system.run([str(program), "--version"])
        if not done.ok or bundle.version not in done.stdout:
            raise UpdateError(f"Die neue Version meldet sich nicht richtig: {done.reason()}")
        self._status(Stage.TEST, f"ReifeOS {bundle.version} prüft die Konfiguration")
        done = self.system.run(
            [str(program), "--config", str(self.config_file), "config"], user=self.service_user
        )
        if not done.ok:
            raise UpdateError(
                f"ReifeOS {bundle.version} lehnt die Konfiguration ab: {done.reason()}"
            )
        return program

    def _failed_early(self, exc: Exception) -> UpdateStatus:
        """Nothing was stopped: remove what was installed, the old version runs on."""
        if not isinstance(exc, UpdateError | LayoutError):
            logger.error("Update failed", exc_info=exc)
        if self._installing is not None:
            with contextlib.suppress(LayoutError, OSError):
                if self.layout.remove(self._installing):
                    logger.info("Removed the unfinished ReifeOS %s", self._installing)
        shutil.rmtree(self.work, ignore_errors=True)
        target = f" auf {self._to}" if self._to else ""
        return self._status(
            Stage.FAILED,
            f"Update{target} fehlgeschlagen: {exc}. ReifeOS {self.version} läuft weiter.",
        )

    # --- the switch: from here a failure leads back ---------------------------------

    def _backup_file(self, version: str) -> Path:
        return self.settings.data_dir / BACKUP_DIRNAME / f"before-{version}.sqlite3"

    def _old_program(self, old: str) -> Path:
        return self.layout.version_dir(old) / "bin" / "reifeos"

    def _switch(
        self,
        bundle: Bundle,
        old: str,
        new_program: Path,
        saved: dict[Path, Path],
        simulate_failure: bool,
    ) -> UpdateStatus:
        version = bundle.version
        backup: Path | None = None
        config = ["--config", str(self.config_file)]
        try:
            self._status(Stage.SWITCH, f"Halte ReifeOS {old} an und sichere die Datenbank")
            self._must(self.system.run(["systemctl", "stop", SERVICE], timeout=60), "Anhalten")
            target = self._backup_file(version)
            self._must(
                self.system.run(
                    [str(self._old_program(old)), *config, "database", "backup", str(target)],
                    timeout=600,
                    user=self.service_user,
                ),
                "Sichern der Datenbank",
            )
            backup = target
            self._status(Stage.SWITCH, f"ReifeOS {version} bringt die Datenbank auf den Stand")
            self._must(
                self.system.run(
                    [str(new_program), *config, "database", "migrate"],
                    timeout=1800,
                    user=self.service_user,
                ),
                "Aktualisieren der Datenbank",
            )
            self._status(Stage.SWITCH, f"Schalte auf ReifeOS {version} um")
            done = self.system.run(
                ["bash", str(bundle.install_script), "--activate", str(bundle.wheel)],
                timeout=600,
                capture=False,
            )
            if not done.ok:
                raise UpdateError(f"install.sh --activate: Exit-Code {done.returncode}")
            if self.layout.current_version() != version:
                raise UpdateError(f"{self.layout.current_link} zeigt nicht auf {version}")
            self._status(Stage.CHECK, f"Starte ReifeOS {version} und prüfe, ob es läuft")
            self._start_and_check(version)
            if simulate_failure:
                raise UpdateError("absichtlicher Fehler zum Ausprobieren (--simulate-failure)")
        except Exception as exc:
            if not isinstance(exc, UpdateError | LayoutError):
                logger.error("Update failed after stopping the service", exc_info=exc)
            return self._roll_back(old, version, saved, backup, exc)
        self._finish(old, version)
        return self._status(Stage.DONE, f"ReifeOS {version} läuft (vorher {old}).")

    def _must(self, done: Completed, what: str) -> None:
        if not done.ok:
            raise UpdateError(f"{what} hat nicht geklappt: {done.reason()}")

    def _service_state(self) -> dict[str, str]:
        done = self.system.run(
            ["systemctl", "show", SERVICE, "--property=ActiveState,SubState,NRestarts"]
        )
        state = {}
        for line in done.stdout.splitlines():
            key, _, value = line.partition("=")
            state[key.strip()] = value.strip()
        return state

    def _api_url(self) -> str | None:
        api = self.settings.api
        if not api.enabled:
            return None
        host = "127.0.0.1" if api.host in {"0.0.0.0", "", "::"} else api.host
        if ":" in host:
            host = f"[{host}]"
        return f"http://{host}:{api.port}/api/auth"

    def _start_and_check(self, version: str) -> None:
        done = self.system.run(["systemctl", "start", SERVICE], timeout=START_TIMEOUT_S)
        if not done.ok:
            raise UpdateError(f"ReifeOS {version} startet nicht: {done.reason()}")
        restarts = self._service_state().get("NRestarts", "0")
        url = self._api_url()

        def problem() -> str | None:
            state = self._service_state()
            if state.get("NRestarts", "0") != restarts:
                return f"ReifeOS {version} ist abgestürzt und wurde neu gestartet"
            if state.get("ActiveState") != "active":
                return f"ReifeOS {version} läuft nicht mehr ({state.get('ActiveState', '?')})"
            return None

        deadline = self.system.now() + READY_TIMEOUT_S
        while True:
            if (reason := problem()) is not None:
                raise UpdateError(reason)
            if url is None or self.system.http_ok(url):
                break
            if self.system.now() > deadline:
                raise UpdateError(f"ReifeOS {version} antwortet nach {READY_TIMEOUT_S:.0f} s nicht")
            self.system.sleep(POLL_S)
        steady_until = self.system.now() + STEADY_S
        while self.system.now() < steady_until:
            self.system.sleep(POLL_S)
            if (reason := problem()) is not None:
                raise UpdateError(reason)

    def _snapshot(self, target: Path) -> dict[Path, Path]:
        """Copies of the system files as they are now, to put back after a failure."""
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True, mode=0o700)
        saved = {}
        for index, path in enumerate(system_files(self.etc)):
            copy = target / f"{index:03d}-{path.name}"
            shutil.copy2(path, copy)
            saved[path] = copy
        return saved

    def _restore_files(self, saved: dict[Path, Path]) -> None:
        for path, copy in saved.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(copy, path)
        for path in system_files(self.etc):
            if path in saved:
                continue
            if path.parent == self.etc / "systemd" / "system":  # a unit the new version added
                self.system.run(["systemctl", "disable", "--now", path.name], timeout=60)
            path.unlink()
            logger.info("Removed %s, which the new version added", path)

    def _roll_back(
        self,
        old: str,
        version: str,
        saved: dict[Path, Path],
        backup: Path | None,
        reason: Exception,
    ) -> UpdateStatus:
        self._status(Stage.SWITCH, f"Fehler: {reason}. Stelle ReifeOS {old} wieder her")
        problems: list[str] = []

        def step(what: str, action: Callable[[], object]) -> None:
            try:
                result = action()
                if isinstance(result, Completed) and not result.ok:
                    problems.append(f"{what}: {result.reason()}")
            except Exception as exc:
                logger.exception("Going back: %s failed", what)
                problems.append(f"{what}: {exc}")

        step("Anhalten", lambda: self.system.run(["systemctl", "stop", SERVICE], timeout=60))
        if backup is not None:
            program = str(self._old_program(old))
            config = ["--config", str(self.config_file)]
            step(
                "Datenbank zurückspielen",
                lambda: self.system.run(
                    [program, *config, "database", "restore", str(backup)],
                    timeout=600,
                    user=self.service_user,
                ),
            )
        if self.layout.current_version() != old:
            step("Zurückschalten", lambda: self.layout.switch(old))
        step("Systemdateien", lambda: self._restore_files(saved))
        step("systemd", lambda: self.system.run(["systemctl", "daemon-reload"], timeout=60))
        step("Systemhelfer", lambda: self.system.run(["systemctl", "stop", HELPER], timeout=60))
        try:
            self._start_and_check(old)
        except Exception as exc:
            problems.append(str(exc))
        if problems:
            return self._status(
                Stage.FAILED,
                f"Update auf {version} fehlgeschlagen ({reason}), und der Weg zurück auf {old} "
                f"hat nicht ganz geklappt: {'; '.join(problems)}. Bitte nachsehen: "
                "journalctl -u reifeos-update",
            )
        with contextlib.suppress(LayoutError, OSError):
            self.layout.remove(version)
        shutil.rmtree(self.work, ignore_errors=True)
        database = "mit der Datenbank von vorher" if backup is not None else "wieder"
        return self._status(
            Stage.ROLLED_BACK,
            f"Update auf {version} fehlgeschlagen: {reason}. ReifeOS {old} läuft {database}.",
        )

    def _finish(self, old: str, version: str) -> None:
        """Tidy up: two versions stay (the new one and the one before), one backup."""
        try:
            for removed in self.layout.prune(keep={version, old}):
                logger.info("Removed ReifeOS %s", removed)
            if self.layout.replace_legacy():
                logger.info("Removed %s (versions before 0.8.0)", self.layout.legacy)
        except (LayoutError, OSError) as exc:
            logger.warning("Could not tidy up the old versions: %s", exc)
        keep = self._backup_file(version)
        with contextlib.suppress(OSError):
            for path in keep.parent.glob("before-*.sqlite3"):
                if path != keep:
                    path.unlink()
        shutil.rmtree(self.work, ignore_errors=True)
