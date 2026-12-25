# SPDX-License-Identifier: GPL-3.0-only
"""Unpacking a backup file, which may be anything a person picked.

Only the files :mod:`reifeos.backup` packs are taken, by their exact names and only if they
are ordinary files; everything else in the archive is passed over. Nothing in it can choose a
path. The archive is read once from front to back, in pieces, so a big database does not end
up in memory.

macOS unpacks a ``.tar.gz`` from the browser by itself, so a bare ``.tar`` works as well.
"""

import contextlib
import gzip
import logging
import os
import shutil
import tarfile
import zlib
from io import BufferedReader
from pathlib import Path
from typing import IO, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from reifeos.backup import FORMAT, megabytes
from reifeos.config import CREDENTIALS_FILENAME, DATABASE_FILENAME
from reifeos.restore.folder import CONFIG_NAME, MANIFEST_NAME

logger = logging.getLogger(__name__)

GZIP_MAGIC: Final = b"\x1f\x8b"
CHUNK: Final = 1024 * 1024
SPARE_BYTES: Final = 64 * 1024 * 1024
"""Stays free on the SD card, for the control that goes on writing."""
SMALL_MAX: Final = 1024 * 1024
"""No file but the database is anywhere near this big."""
SMALL_FILES: Final = frozenset({MANIFEST_NAME, CONFIG_NAME, CREDENTIALS_FILENAME})

NO_BACKUP: Final = "Das ist kein Backup von ReifeOS."
DAMAGED: Final = "Die Backup-Datei ist beschädigt oder unvollständig."


class RestoreError(Exception):
    """A backup cannot be put back; the message says why, in German."""


class NoSpaceError(RestoreError):
    """The SD card is too full."""


class Manifest(BaseModel):
    """``manifest.json``, as :meth:`reifeos.backup.Backup._pack` writes it."""

    model_config = ConfigDict(frozen=True)

    format: int
    version: str = Field(alias="reifeos")
    """The ReifeOS version that made it."""
    schema_version: int = Field(alias="schema")
    """The version of its database."""
    host: str
    created_at: int
    """Unix seconds."""


def read_manifest(path: Path) -> Manifest:
    try:
        manifest = Manifest.model_validate_json(path.read_bytes())
    except ValidationError:
        raise RestoreError(NO_BACKUP) from None
    if manifest.format != FORMAT:
        raise RestoreError(
            f"Dieses Backup hat ein Format, das diese Version nicht kennt ({manifest.format})."
        )
    return manifest


def need_space(folder: Path, size: int) -> None:
    free = shutil.disk_usage(folder).free
    if free < size + SPARE_BYTES:
        raise NoSpaceError(
            f"Auf der SD-Karte ist zu wenig Platz für dieses Backup ({megabytes(free)} frei, "
            f"{megabytes(size + SPARE_BYTES)} nötig)."
        )


def unpack(archive: Path, target: Path) -> Manifest:
    """Unpack the files of a backup into ``target``, an empty folder."""
    found: set[str] = set()
    try:
        with archive.open("rb") as raw:
            zipped = raw.read(len(GZIP_MAGIC)) == GZIP_MAGIC
            raw.seek(0)
            # not tarfile's own gzip: that one does not compare the checksum at the end
            stream = gzip.GzipFile(fileobj=raw) if zipped else raw
            with contextlib.closing(stream):
                _unpack(stream, target, found)
                while stream.read(CHUNK):
                    pass
    except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile) as exc:
        logger.warning("Not a readable backup: %s", exc)
        raise RestoreError(DAMAGED if found else NO_BACKUP) from None
    if not {MANIFEST_NAME, DATABASE_FILENAME} <= found:
        raise RestoreError(NO_BACKUP)
    return read_manifest(target / MANIFEST_NAME)


def _unpack(stream: gzip.GzipFile | BufferedReader, target: Path, found: set[str]) -> None:
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            name = member.name.removeprefix("./")
            if name != DATABASE_FILENAME and name not in SMALL_FILES:
                logger.info("Passing over %r in the backup", member.name[:100])
                continue
            if not member.isreg() or name in found:
                raise RestoreError(NO_BACKUP)
            if name in SMALL_FILES and member.size > SMALL_MAX:
                raise RestoreError(NO_BACKUP)
            need_space(target, member.size)
            source = archive.extractfile(member)
            assert source is not None  # an ordinary file
            found.add(name)
            _copy(source, target / name)


def _copy(source: IO[bytes], target: Path) -> None:
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as out:
        shutil.copyfileobj(source, out, CHUNK)
        out.flush()
        os.fsync(out.fileno())
