# SPDX-License-Identifier: GPL-3.0-only
"""More languages than German and English, each uploaded as a file (0.21.0).

- :mod:`.catalog`: every text there is to translate, of the interface and of the service.
- :mod:`.file`: the file people translate, written and checked.
- :mod:`.service`: the languages of this Pi, stored in the database (so a backup has them).

The interface gets its texts from :mod:`reifeos.api.languages`; how the service writes in
an uploaded language is in :mod:`reifeos.translate`. For people: ``docs/sprachdatei.md``.
"""
