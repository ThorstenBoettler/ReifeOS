# SPDX-License-Identifier: GPL-3.0-only
"""Command line entry point (``reifeos``)."""

import argparse
from collections.abc import Sequence

from reifeos import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reifeos",
        description="ReifeOS: Steuerung für Reifeschränke auf dem Raspberry Pi.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
