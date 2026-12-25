# SPDX-License-Identifier: GPL-3.0-only
"""Putting back a data backup in the browser (0.17.0), the way back of :mod:`reifeos.backup`.

A backup comes from the share on the NAS or as a file from the browser. It replaces the
database, the access data and, if the person wants it, the configuration with the parts in
the cabinet. That happens in two halves:

* While the control keeps running, the service brings the backup into its data folder,
  unpacks it (:mod:`.archive`), checks it and brings its database up to date
  (:mod:`.staged`). The browser shows what is in it, and only then asks.
* A job of its own (:mod:`.job`), started by the system helper as root, stops the service,
  puts the backup in place (:mod:`.swap`, as the user of the service), starts the service and
  watches it. If anything goes wrong, everything comes back as it was before.

So the control stands still for about a minute, however big the backup is, and a broken or
foreign file is refused before anything stops.

:class:`reifeos.restore.service.Restore` is the service's side for the API.
"""
