# SPDX-License-Identifier: GPL-3.0-only
"""Minimal sd_notify(3) client for ``Type=notify`` services and the systemd watchdog,
and the request to shut the system down.

The protocol is a single datagram on the unix socket named in ``NOTIFY_SOCKET``; a few
lines of code replace a dependency on python-systemd. Outside systemd every call is a
no-op, so the service runs the same on a development PC.
"""

import logging
import os
import socket
from pathlib import Path
from typing import Final

logger = logging.getLogger(__name__)


def notify(state: str, environ: dict[str, str] | None = None) -> bool:
    """Send ``state`` (e.g. ``"READY=1"``) to systemd.

    Returns ``True`` if the message was sent, ``False`` when not running under systemd
    or when sending failed. Failures are logged, never raised: losing a notification
    must not take the service down. Sending never waits: if the receiver does not pick
    up its messages, this one is dropped instead of blocking the event loop.
    """
    address = (os.environ if environ is None else environ).get("NOTIFY_SOCKET")
    if not address:
        return False
    if address.startswith("@"):  # abstract namespace socket
        address = "\0" + address[1:]
    try:
        # Python sockets are close-on-exec anyway (PEP 446); SOCK_CLOEXEC would only
        # break the development run on macOS, which lacks the flag.
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.connect(address)
            sock.send(state.encode())
    except OSError as exc:
        logger.warning("sd_notify(%s) failed: %s", state, exc)
        return False
    return True


def watchdog_interval(environ: dict[str, str] | None = None) -> float | None:
    """Seconds between watchdog pings, or ``None`` if the watchdog is off.

    systemd passes the timeout in ``WATCHDOG_USEC``; pinging at half of it is the
    recommended margin. ``WATCHDOG_PID`` limits the watchdog to one process.
    """
    env = os.environ if environ is None else environ
    try:
        usec = int(env.get("WATCHDOG_USEC", ""))
    except ValueError:
        return None
    pid = env.get("WATCHDOG_PID")
    if usec <= 0 or (pid is not None and pid != str(os.getpid())):
        return None
    return usec / 1_000_000 / 2


POWEROFF_REQUEST: Final = Path("/run/reifeos/poweroff")
"""Watched by ``reifeos-poweroff.path``, which then runs ``systemctl poweroff`` as root.
``/run/reifeos`` is the service's ``RuntimeDirectory``, gone after every reboot."""


def request_poweroff(path: Path = POWEROFF_REQUEST) -> None:
    """Ask systemd to shut the Raspberry Pi down (step 2.7: low UPS battery)."""
    try:
        path.write_text("ReifeOS: USV-Akku schwach\n", encoding="utf-8")
    except OSError as exc:
        logger.error("Could not request the shutdown (%s): %s", path, exc)
    else:
        logger.warning("Shutdown requested (%s)", path)
