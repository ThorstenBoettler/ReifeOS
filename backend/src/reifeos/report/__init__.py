# SPDX-License-Identifier: GPL-3.0-only
"""The report of a curing run as a PDF file ("Reifeprotokoll").

:mod:`.data` gathers what happened from the database, :mod:`.layout` puts it on pages,
:mod:`.pdf` writes the file.
"""

from reifeos.report.data import Report, collect
from reifeos.report.layout import render

__all__ = ["Report", "collect", "render"]
