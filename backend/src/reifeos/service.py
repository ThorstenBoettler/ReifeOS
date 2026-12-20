# SPDX-License-Identifier: GPL-3.0-only
"""The long-running ReifeOS service (``reifeos run``)."""

import asyncio
import contextlib
import logging
import signal

from reifeos import __version__, systemd
from reifeos.config import Settings

logger = logging.getLogger(__name__)


async def _watchdog(interval: float) -> None:
    """Ping the systemd watchdog from the event loop.

    If the loop ever blocks, the pings stop and systemd restarts the service.
    """
    while True:
        systemd.notify("WATCHDOG=1")
        await asyncio.sleep(interval)


async def run(settings: Settings, stop: asyncio.Event | None = None) -> None:
    """Run until SIGTERM/SIGINT arrives or ``stop`` is set."""
    stop = stop or asyncio.Event()
    logger.info(
        "ReifeOS %s starting (hardware: %s, data: %s)",
        __version__,
        settings.hardware.backend,
        settings.data_dir,
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    watchdog: asyncio.Task[None] | None = None
    interval = systemd.watchdog_interval()
    if interval is not None:
        logger.debug("systemd watchdog active, ping every %.1f s", interval)
        watchdog = asyncio.create_task(_watchdog(interval), name="watchdog")

    try:
        systemd.notify("READY=1\nSTATUS=Läuft")
        logger.info("ReifeOS ready")
        await stop.wait()
        logger.info("Stop requested, shutting down")
        systemd.notify("STOPPING=1")
    finally:
        if watchdog is not None:
            watchdog.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watchdog
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(sig)
    logger.info("ReifeOS stopped")
