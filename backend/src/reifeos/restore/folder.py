# SPDX-License-Identifier: GPL-3.0-only
"""Where a backup lies on its way back, below the data folder of the service."""

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from reifeos.config import CREDENTIALS_FILENAME, DATABASE_FILENAME

DIRNAME: Final = "restore"
MANIFEST_NAME: Final = "manifest.json"
CONFIG_NAME: Final = "reifeos.toml"
DATABASE_FILES: Final = ("", "-wal", "-shm")
"""What SQLite adds to the name of a database for the files beside it."""


@dataclass(frozen=True, slots=True)
class RestoreFolder:
    data_dir: Path

    @property
    def root(self) -> Path:
        return self.data_dir / DIRNAME

    @property
    def incoming(self) -> Path:
        """The backup file as it arrives."""
        return self.root / "incoming.tar.gz"

    @property
    def ready(self) -> Path:
        """The unpacked, checked files that can be put in place."""
        return self.root / "ready"

    @property
    def before(self) -> Path:
        """The database and the access data that the last backup replaced. They stay, so a
        person can go back by hand (``reifeos restore undo``)."""
        return self.root / "before"

    @property
    def database(self) -> Path:
        return self.data_dir / DATABASE_FILENAME

    @property
    def credentials(self) -> Path:
        return self.data_dir / CREDENTIALS_FILENAME
