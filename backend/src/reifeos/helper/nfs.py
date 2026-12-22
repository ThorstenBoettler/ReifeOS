# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Datei usr/local/bin/pi-ager_backup.sh.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""Store a backup on an NFS share (step 3.5).

The service packs the backup (:mod:`reifeos.backup`) and hands it over as an open file
descriptor with its size. The helper mounts the share in its own mount namespace (nobody
else sees it), writes the file under a temporary name, renames it once all bytes are
there, deletes the oldest backups of the same
name beyond the number to keep and unmounts the share again.

As in Pi-Ager: the share is ``host:/path`` with NFS version 3 unless the options say
otherwise, the file is called ``<name>_<YYYY-MM-DD-HHMMSS>``, the oldest beyond
``keep`` are deleted. Differences: a data backup instead of a copy of the whole SD card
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
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from reifeos.helper import checks
from reifeos.helper.base import MissingProgramError, Outcome, Runner, run_program
from reifeos.helper.protocol import HelperError, InvalidRequestError

logger = logging.getLogger(__name__)

MOUNT_DIR: Final = Path("/run/reifeos-helper/nfs")
SUFFIX: Final = ".tar.gz"
CHUNK: Final = 1024 * 1024
MOUNT_TIMEOUT_S: Final = 60.0
FILE_MODE: Final = 0o640
ALWAYS: Final = ("nosuid", "nodev", "noexec")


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
        return "Das NAS antwortet nicht."
    if "helper program" in lowered or "wrong fs type" in lowered:
        return "Auf dem Pi fehlt NFS (Paket nfs-common)."
    return "Die NFS-Freigabe ließ sich nicht einhängen: " + text


class BackupStore:
    """The backup action of the helper."""

    def __init__(
        self,
        run: Runner = run_program,
        *,
        mount_dir: Path = MOUNT_DIR,
        now: Callable[[], time.struct_time] = time.localtime,
    ) -> None:
        self.run = run
        self.mount_dir = mount_dir
        self.now = now

    def _mount(self, share: str, options: str) -> None:
        self.mount_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.path.ismount(self.mount_dir):
            self._unmount()
        # -n: the mount lives only in the helper's own mount namespace (systemd
        # PrivateMounts=yes), so it does not belong in /run/mount/utab
        args = ["mount", "-n", "-t", "nfs", "-o", options, share, str(self.mount_dir)]
        try:
            done = self.run(args, MOUNT_TIMEOUT_S)
        except MissingProgramError:
            raise HelperError("mount fehlt auf diesem System.") from None
        if not done.ok:
            raise HelperError(_mount_reason(done.reason()))

    def _unmount(self) -> None:
        done = self.run(["umount", "-n", str(self.mount_dir)], MOUNT_TIMEOUT_S)
        if not done.ok:
            logger.warning("umount failed (%s), unmounting lazily", done.reason())
            self.run(["umount", "-n", "-l", str(self.mount_dir)], MOUNT_TIMEOUT_S)

    def _copy(self, source: int, target: Path) -> int:
        try:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
        except PermissionError:
            raise HelperError(
                "Auf der Freigabe darf der Pi nicht schreiben. Das NAS sieht ihn meist als "
                "Benutzer nobody (root squash): Die Freigabe muss für ihn beschreibbar sein."
            ) from None
        except FileExistsError:
            raise HelperError(f"{target.name} gibt es auf der Freigabe schon.") from None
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
            if exc.errno == errno.ENOSPC:
                raise HelperError("Auf der Freigabe ist kein Platz mehr.") from None
            raise HelperError(f"Schreiben auf die Freigabe ging nicht: {exc.strerror}") from None
        finally:
            os.close(fd)
        return written

    def _remove_old(self, name: str, keep: int) -> list[str]:
        pattern = re.compile(re.escape(name) + r"_\d{4}-\d{2}-\d{2}-\d{6}" + re.escape(SUFFIX))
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

    def store(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        share = checks.share(args.get("share"))
        options = mount_options(checks.mount_options(args.get("options", "")))
        name = checks.backup_name(args.get("name"))
        keep = checks.keep(args.get("keep"))
        size = checks.size(args.get("size"))
        if len(fds) != 1:
            raise InvalidRequestError("Das Backup fehlt (eine geöffnete Datei).")
        final = name + time.strftime("_%Y-%m-%d-%H%M%S", self.now()) + SUFFIX
        logger.info("Storing backup %s on %s (%s)", final, share, options)
        self._mount(share, options)
        try:
            part = self.mount_dir / f".{final}.part"
            try:
                written = self._copy(fds[0], part)
                if written != size:
                    raise HelperError(
                        f"Das Backup kam nicht vollständig an ({written} von {size} Bytes)."
                    )
                part.rename(self.mount_dir / final)
            except BaseException:
                with contextlib.suppress(OSError):
                    part.unlink()
                raise
            removed = self._remove_old(name, keep)
        finally:
            self._unmount()
        logger.info("Backup %s stored, %d bytes, %d old ones deleted", final, size, len(removed))
        return Outcome({"file": final, "bytes": size, "removed": removed})
