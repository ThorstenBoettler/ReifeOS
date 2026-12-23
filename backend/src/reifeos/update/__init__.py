# SPDX-License-Identifier: GPL-3.0-only
"""Updates without a new SD card (step 5.2).

A new version comes as a GitHub release of the public repository, with an update file
(:mod:`.bundle`): the ReifeOS package, its exact dependencies and the files of
``deploy/``. The service looks once a day whether there is a newer one (:mod:`.watch`).
The update itself (:mod:`.job`) runs as root in a unit of its own, started by the system
helper, with the code of the version that runs now: it installs the new version beside
the old one, tries the database on a copy, saves the database, switches, and checks that
the new version runs. If anything goes wrong, the old version runs on.
"""
