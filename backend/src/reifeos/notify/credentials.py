# SPDX-License-Identifier: GPL-3.0-only
"""The access data file: servers, tokens and passwords of the channels (step 3.4).

Pi-Ager keeps them in its database, in plain text, so every copy of the database (a
backup, a support request) carries them. ReifeOS keeps them out of the database, in
``credentials.json`` next to it, readable only by the service's user (mode 0600). A copy
of the database holds no access data, and the Pi-Ager import never takes any over.

The file is written whole and atomically: first a new file beside it, then renamed over
the old one, so a power cut leaves the old or the new data, never half of it.
"""

import contextlib
import json
import logging
import os
import stat
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from reifeos.notify.channels import Channels

logger = logging.getLogger(__name__)

MODE: Final = 0o600
FORMAT: Final = 1
"""Version of the file layout, in the file as ``format``."""


class CredentialsError(Exception):
    """The file cannot be read or written; the message says why, in German."""


class CredentialStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Channels:
        """The stored channels; none if there is no file yet.

        A file others may read is made private first (and that is logged): it may have
        been copied in by hand.
        """
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        except FileNotFoundError:
            return Channels()
        except OSError as exc:
            raise CredentialsError(f"{self.path} lässt sich nicht öffnen: {exc}") from None
        with os.fdopen(fd, "rb") as file:
            mode = stat.S_IMODE(os.fstat(file.fileno()).st_mode)
            if mode & 0o077:
                logger.warning(
                    "%s could be read by others (mode %o), now only by the service",
                    self.path,
                    mode,
                )
                os.fchmod(file.fileno(), MODE)
            raw = file.read()
        try:
            content = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise CredentialsError(f"{self.path} ist kein gültiges JSON: {exc}") from None
        if not isinstance(content, dict) or content.get("format") != FORMAT:
            raise CredentialsError(f"{self.path}: unbekanntes Format, erwartet format {FORMAT}")
        try:
            return Channels.model_validate(content.get("channels") or {})
        except ValidationError as exc:
            raise CredentialsError(f"{self.path}: {_problems(exc)}") from None

    def save(self, channels: Channels) -> None:
        """Replace the file with ``channels``; blocks, so call it in a thread."""
        content = {
            "format": FORMAT,
            "channels": channels.model_dump(mode="json", exclude_none=True),
        }
        data = (json.dumps(content, indent=2, ensure_ascii=False) + "\n").encode()
        new = self.path.with_name(f".{self.path.name}.new")
        try:
            new.unlink(missing_ok=True)
            fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, MODE)
            with os.fdopen(fd, "wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            new.replace(self.path)
            _sync_directory(self.path.parent)
        except OSError as exc:
            with contextlib.suppress(OSError):
                new.unlink(missing_ok=True)
            raise CredentialsError(f"{self.path} lässt sich nicht schreiben: {exc}") from None


def _sync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _problems(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in exc.errors()
    )
