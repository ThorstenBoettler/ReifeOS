# SPDX-License-Identifier: GPL-3.0-only
"""The system helper: what the service may not do itself (step 3.5).

The service runs as the user ``reifeos`` without any way to more rights
(``NoNewPrivileges=yes``, no sudo entry). Changing the WLAN, the hotspot, the clock,
restarting the Pi and mounting the NFS share for the backup need root, so a second,
small service does them: ``reifeos-helper``, started by systemd when the service
connects to its socket and ended again after a minute without a request.

The helper only knows a fixed list of actions (:mod:`reifeos.helper.server`) and checks
every argument itself (:mod:`reifeos.helper.checks`): it trusts the service no more than
it has to. It runs no shell and gets no paths: a file to store, like the backup, comes
as an open file descriptor over the socket, so the helper can only read what the service
could read anyway. Only members of the group ``reifeos`` can connect.

The helper uses nothing but the standard library, so it starts fast and small.
"""
