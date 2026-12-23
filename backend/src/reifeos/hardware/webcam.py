# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien var/sudowebscript.sh (savewebcampicture) und var/www/modules/save_webcam_picture.php.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""The USB webcam of the cabinet (step 3.6).

Pi-Ager's web page takes a picture with ``fswebcam --fps 30 -r 640x480 -S 20`` through
sudo, keeps it as the only file in ``/var/www/images/webcam/`` and shows it. Here
:class:`V4l2Camera` takes it with :mod:`reifeos.hardware.v4l2` in a worker thread and
hands it over directly; nothing is stored on the card. Requests that come while a
picture is being taken get that same picture, so several browsers do not queue up at
the camera. The timelapse, which turns the light on first, asks for a fresh one.
"""

import asyncio
import logging
from collections.abc import Callable

from reifeos.hardware.v4l2 import take_picture

logger = logging.getLogger(__name__)

type Taker = Callable[[str | None, int, int], tuple[str, bytes]]
"""Takes a picture from a device (``None``: find one); returns the device and the JPEG."""


class V4l2Camera:
    """A USB webcam through V4L2 (:class:`reifeos.hardware.Camera`)."""

    def __init__(
        self,
        device: str | None = None,
        width: int = 640,
        height: int = 480,
        *,
        take: Taker = take_picture,
    ) -> None:
        self.device = device
        self.width = width
        self.height = height
        self._take = take
        self._found: str | None = None
        self._pending: asyncio.Task[bytes] | None = None

    async def snapshot(self, *, fresh: bool = False) -> bytes:
        """A current picture as JPEG; raises :class:`reifeos.hardware.CameraError`.

        With ``fresh`` not the one that is being taken already, but the next.
        """
        if fresh and self._pending is not None:
            await asyncio.wait({self._pending})
        task = self._pending
        if task is None or task.done():
            task = self._pending = asyncio.create_task(asyncio.to_thread(self._picture))
            task.add_done_callback(_retrieve)
        return await asyncio.shield(task)

    def _picture(self) -> bytes:
        device, picture = self._take(self.device, self.width, self.height)
        if device != self._found:
            self._found = device
            logger.info("Webcam on %s", device)
        return picture


def _retrieve(task: "asyncio.Task[bytes]") -> None:
    """Every caller may have gone away: the failure need not be reported again."""
    if not task.cancelled():
        task.exception()
