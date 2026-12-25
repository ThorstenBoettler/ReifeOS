# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei usr/local/bin/pi-ager_backup.sh.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""Store a backup on an NFS or SMB share (step 3.5, SMB since 0.10.0).

The service packs the backup (:mod:`reifeos.backup`) and hands it over as an open file
descriptor with its size. The helper mounts the share in its own mount namespace (nobody
else sees it), writes the file under a temporary name, renames it once all bytes are
there, after an automatic backup deletes the oldest automatic ones of the same name beyond the
number to keep, and unmounts the share again. An SMB share takes a user and a password, see
:mod:`reifeos.helper.smb`.

:meth:`BackupStore.check` does the same with a tiny file and removes it again. It shows
within seconds whether a backup would arrive (0.10.1).

As in Pi-Ager: an NFS share is ``host:/path`` with NFS version 3 unless the options say
otherwise, the file is called ``<name>_<YYYY-MM-DD-HHMMSS>``, the oldest beyond
``keep`` are deleted. An automatic backup (0.11.0) ends in ``_auto``, after the time so that
no name a person picks can look like one. Only those are ever deleted (0.11.1): what a person
made stays until a person deletes it, as do all files from before 0.11.0.

Differences: a data backup instead of a copy of the whole SD card
(the control keeps running, decided for ReifeOS), ``nosuid,nodev,noexec`` always and
``nolock`` with version 3 (no lock service needed, ReifeOS is the only writer), the
mount options come from a fixed list, a half-written file never counts as a backup.
"""

import contextlib
import errno
import logging
import os
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Final

from reifeos.helper import checks, smb
from reifeos.helper.base import MissingProgramError, Outcome, Runner, SlowProgramError, run_program
from reifeos.helper.protocol import HelperError, InvalidRequestError

logger = logging.getLogger(__name__)

MOUNT_DIR: Final = Path("/run/reifeos-helper/share")
SUFFIX: Final = ".tar.gz"
AUTO: Final = "_auto"
"""Between time and suffix of a backup that nobody made by hand."""
CHUNK: Final = 1024 * 1024
MOUNT_TIMEOUT_S: Final = 60.0
CHECK_MOUNT_TIMEOUT_S: Final = 45.0
"""Somebody waits for the answer, and a proxy in front of the service often gives up after 60 s."""
FILE_MODE: Final = 0o640
TEST_TEXT: Final = b"ReifeOS tests the share for its backup. This file can be deleted.\n"
ALWAYS: Final = ("nosuid", "nodev", "noexec")
NFS_DENIED: Final = (
    "Auf der Freigabe darf der Pi nicht schreiben. Das NAS sieht ihn meist als "
    "Benutzer nobody (root squash): Die Freigabe muss für ihn beschreibbar sein."
)
SMB_DENIED: Final = (
    "Auf der Freigabe darf der Benutzer nicht schreiben. Er braucht auf dem NAS "
    "Schreibrechte für diese Freigabe."
)
NO_ANSWER: Final = "Das NAS antwortet nicht."
KEPT_FILE: Final = (
    "Auf der Freigabe lässt sich schreiben, aber nichts umbenennen oder löschen. Das braucht "
    "ReifeOS für seine eigenen Backups."
)


def mount_options(options: list[str]) -> str:
    names = {option.partition("=")[0] for option in options}
    extra = []
    if not names & {"nfsvers", "vers"}:
        extra.append("nfsvers=3")
    version = next(
        (o.partition("=")[2] for o in options if o.partition("=")[0] in ("nfsvers", "vers")), "3"
    )
    if version == "3" and "lock" not in names and "nolock" not in names:
        extra.append("nolock")
    wanted = [*ALWAYS, *extra, *(o for o in options if o not in ALWAYS)]
    return ",".join(dict.fromkeys(wanted))


def _mount_reason(text: str) -> str:
    lowered = text.lower()
    if "access denied" in lowered or "permission denied" in lowered:
        return "Das NAS verweigert den Zugriff. Ist die Freigabe für die Adresse des Pi erlaubt?"
    if "no such file or directory" in lowered:
        return "Die Freigabe gibt es auf dem NAS so nicht."
    if "timed out" in lowered or "no route" in lowered or "unreachable" in lowered:
        return NO_ANSWER
    if "temporarily unavailable" in lowered or "failed to resolve" in lowered:
        # what mount.nfs says when the name of the NAS is not known
        return "Das NAS ist unter diesem Namen im Netz nicht zu finden. Geht es mit der IP-Adresse?"
    if "helper program" in lowered or "wrong fs type" in lowered:
        return "Auf dem Pi fehlt NFS (Paket nfs-common)."
    return "Die NFS-Freigabe ließ sich nicht einhängen: " + text


def _write_error(exc: OSError) -> HelperError:
    if exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return HelperError("Auf der Freigabe ist kein Platz mehr.")
    if exc.errno == errno.EROFS:
        return HelperError("Die Freigabe ist auf dem NAS nur zum Lesen freigegeben.")
    return HelperError(f"Schreiben auf die Freigabe ging nicht: {exc.strerror}")


class BackupStore:
    """The backup action of the helper."""

    def __init__(
        self,
        run: Runner = run_program,
        *,
        mount_dir: Path = MOUNT_DIR,
        now: Callable[[], time.struct_time] = time.localtime,
        smb_mount: smb.Mount = smb.kernel_mount,
        smb_resolve: smb.Resolve = smb.resolve,
    ) -> None:
        self.run = run
        self.smb_mount = smb_mount
        self.smb_resolve = smb_resolve
        self.mount_dir = mount_dir
        self.now = now

    @contextlib.contextmanager
    def _mounted(self, mount: Callable[[], None]) -> Iterator[None]:
        self.mount_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.path.ismount(self.mount_dir):
            self._unmount()
        mount()
        try:
            yield
        finally:
            self._unmount()

    def _mount_nfs(self, share: str, options: str, timeout: float) -> None:
        # -n: the mount lives only in the helper's own mount namespace (systemd
        # PrivateMounts=yes), so it does not belong in /run/mount/utab
        args = ["mount", "-n", "-t", "nfs", "-o", options, share, str(self.mount_dir)]
        try:
            done = self.run(args, timeout)
        except MissingProgramError:
            raise HelperError("mount fehlt auf diesem System.") from None
        except SlowProgramError:  # NFS 4 waits in the kernel for a NAS that is off
            raise HelperError(NO_ANSWER) from None
        if not done.ok:
            raise HelperError(_mount_reason(done.reason()))

    def _unmount(self) -> None:
        done = self.run(["umount", "-n", str(self.mount_dir)], MOUNT_TIMEOUT_S)
        if not done.ok:
            logger.warning("umount failed (%s), unmounting lazily", done.reason())
            self.run(["umount", "-n", "-l", str(self.mount_dir)], MOUNT_TIMEOUT_S)

    def _copy(self, source: int, target: Path, denied: str) -> int:
        try:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
        except PermissionError:
            raise HelperError(denied) from None
        except FileExistsError:
            raise HelperError(f"{target.name} gibt es auf der Freigabe schon.") from None
        except OSError as exc:
            raise _write_error(exc) from None
        written = 0
        try:
            while chunk := os.read(source, CHUNK):
                view = memoryview(chunk)
                while view:
                    count = os.write(fd, view)
                    view = view[count:]
                    written += count
            os.fsync(fd)
        except OSError as exc:
            raise _write_error(exc) from None
        finally:
            os.close(fd)
        return written

    def _remove_old(self, name: str, keep: int) -> list[str]:
        """Delete the oldest automatic backups of this name beyond ``keep``."""
        pattern = re.compile(
            rf"{re.escape(name)}_\d{{4}}-\d{{2}}-\d{{2}}-\d{{6}}{AUTO}{re.escape(SUFFIX)}"
        )
        backups = sorted(p.name for p in self.mount_dir.iterdir() if pattern.fullmatch(p.name))
        removed = []
        for old in backups[: max(len(backups) - keep, 0)]:
            try:
                (self.mount_dir / old).unlink()
            except OSError as exc:
                logger.warning("Could not delete the old backup %s: %s", old, exc)
            else:
                removed.append(old)
        return removed

    def _mounter(
        self, args: dict[str, Any], *, once: bool = False
    ) -> tuple[str, Callable[[], None], str]:
        """The checked share, how to mount it and what to say if it is not writable.

        With ``once`` an NFS server gets one try; otherwise ``mount.nfs`` keeps trying for two
        minutes.
        """
        if checks.protocol(args.get("protocol", "nfs")) == "nfs":
            share = checks.share(args.get("share"))
            options = mount_options(checks.mount_options(args.get("options", "")))
            timeout = MOUNT_TIMEOUT_S
            if once:
                options += ",retry=0"
                timeout = CHECK_MOUNT_TIMEOUT_S
            return share, lambda: self._mount_nfs(share, options, timeout), NFS_DENIED
        share = checks.smb_share(args.get("share"))
        wanted = checks.smb_options(args.get("options", ""))
        user = checks.smb_user(args.get("user"))
        password = checks.smb_password(args.get("password", ""))

        def mount() -> None:
            smb.mount_share(
                share,
                self.mount_dir,
                user,
                password,
                wanted,
                mount=self.smb_mount,
                find=self.smb_resolve,
            )

        return share, mount, SMB_DENIED

    def _try_out(self, target: Path, denied: str) -> None:
        """Write a small file and remove it again."""
        try:
            # one left over from a check that was cut off is used again
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
            fd = os.open(target, flags, FILE_MODE)
        except PermissionError:
            raise HelperError(denied) from None
        except OSError as exc:
            raise _write_error(exc) from None
        try:
            os.write(fd, TEST_TEXT)
            os.fsync(fd)
        except OSError as exc:
            with contextlib.suppress(OSError):
                target.unlink()
            raise _write_error(exc) from None
        finally:
            os.close(fd)
        try:
            target.unlink()
        except OSError as exc:
            logger.warning("Could not delete the test file %s: %s", target.name, exc)
            raise HelperError(KEPT_FILE) from None

    def check(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        """Whether a backup with these settings would arrive; the reason if not."""
        share, mount, denied = self._mounter(args, once=True)
        name = checks.backup_name(args.get("name"))
        logger.info("Checking %s", share)
        with self._mounted(mount):
            self._try_out(self.mount_dir / f".{name}.test", denied)
        return Outcome({"share": share})

    def store(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        share, mount, denied = self._mounter(args)
        name = checks.backup_name(args.get("name"))
        keep = checks.keep(args.get("keep"))
        size = checks.size(args.get("size"))
        auto = args.get("auto", False)
        if not isinstance(auto, bool):
            raise InvalidRequestError("„auto“ ist ja oder nein.")
        if len(fds) != 1:
            raise InvalidRequestError("Das Backup fehlt (eine geöffnete Datei).")
        final = name + time.strftime("_%Y-%m-%d-%H%M%S", self.now()) + AUTO * auto + SUFFIX
        logger.info("Storing backup %s on %s", final, share)
        with self._mounted(mount):
            part = self.mount_dir / f".{final}.part"
            try:
                written = self._copy(fds[0], part, denied)
                if written != size:
                    raise HelperError(
                        f"Das Backup kam nicht vollständig an ({written} von {size} Bytes)."
                    )
                part.rename(self.mount_dir / final)
            except BaseException:
                with contextlib.suppress(OSError):
                    part.unlink()
                raise
            removed = self._remove_old(name, keep) if auto else []
        logger.info("Backup %s stored, %d bytes, %d old ones deleted", final, size, len(removed))
        return Outcome({"file": final, "bytes": size, "removed": removed})
