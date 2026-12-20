# SPDX-License-Identifier: GPL-3.0-only
"""ReifeOS: Steuerung für Reifeschränke auf dem Raspberry Pi."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("reifeos")
except PackageNotFoundError:  # pragma: no cover - only when run from a bare checkout
    __version__ = "0+unknown"

__all__ = ["__version__"]
