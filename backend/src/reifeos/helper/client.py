# SPDX-License-Identifier: GPL-3.0-only
"""The service's side of the system helper (step 3.5)."""

import asyncio
import contextlib
import os
import socket
from collections.abc import Sequence
from typing import Any, Final

from reifeos.helper.protocol import (
    MAX_MESSAGE,
    SOCKET_PATH,
    HelperError,
    Kind,
    decode,
    encode,
)
from reifeos.logsetup import language

TIMEOUT_S: Final = 90.0
"""Most actions take a few seconds; a WLAN scan up to about 20 s."""


class HelperUnavailableError(HelperError):
    """The helper is not installed, not running or not allowed for this user."""


class HelperClient:
    def __init__(self, path: str = SOCKET_PATH, timeout_s: float = TIMEOUT_S) -> None:
        self.path = path
        self.timeout_s = timeout_s

    async def call(
        self,
        action: str,
        args: dict[str, Any] | None = None,
        *,
        fds: Sequence[int] = (),
        timeout_s: float | None = None,
    ) -> Any:
        """Run ``action`` in the helper and return its result.

        Raises :class:`HelperError` (with :attr:`~HelperError.kind`) if the helper refuses
        or fails, :class:`HelperUnavailableError` if it cannot be reached. The file
        descriptors in ``fds`` go to the helper and are closed here once sent.
        """
        return await asyncio.to_thread(
            self.call_blocking, action, args or {}, list(fds), timeout_s or self.timeout_s
        )

    def call_blocking(
        self, action: str, args: dict[str, Any], fds: list[int], timeout_s: float
    ) -> Any:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout_s)
                self._connect(sock)
                self._send(
                    sock, encode({"action": action, "args": args, "language": language()}), fds
                )
                fds = []
                return self._result(self._receive(sock, timeout_s))
        finally:
            for fd in fds:
                with contextlib.suppress(OSError):
                    os.close(fd)

    def _connect(self, sock: socket.socket) -> None:
        try:
            sock.connect(self.path)
        except (FileNotFoundError, ConnectionRefusedError):
            raise HelperUnavailableError(
                "Der Systemhelfer läuft nicht (reifeos-helper.socket ist nicht eingerichtet)."
            ) from None
        except PermissionError:
            raise HelperUnavailableError(
                "Der Dienst darf den Systemhelfer nicht benutzen (Gruppe reifeos?)."
            ) from None

    def _send(self, sock: socket.socket, data: bytes, fds: list[int]) -> None:
        try:
            if fds:
                sent = socket.send_fds(sock, [data], fds)
                for fd in fds:
                    os.close(fd)
                fds.clear()
                if sent < len(data):
                    sock.sendall(data[sent:])
            else:
                sock.sendall(data)
        except OSError as exc:
            raise HelperUnavailableError(f"Der Systemhelfer nimmt nichts an: {exc}") from None

    def _receive(self, sock: socket.socket, timeout_s: float) -> bytes:
        data = b""
        try:
            while not data.endswith(b"\n"):
                more = sock.recv(MAX_MESSAGE)
                if not more:
                    break
                data += more
                if len(data) > MAX_MESSAGE:
                    raise HelperError("Die Antwort des Systemhelfers ist zu lang.")
        except TimeoutError:
            raise HelperError(
                f"Der Systemhelfer hat binnen {timeout_s:.0f} s nicht geantwortet."
            ) from None
        except OSError as exc:
            raise HelperError(f"Die Verbindung zum Systemhelfer brach ab: {exc}") from None
        if not data:
            raise HelperError("Der Systemhelfer hat die Anfrage abgelehnt.")
        return data

    def _result(self, data: bytes) -> Any:
        try:
            message = decode(data)
        except ValueError:
            raise HelperError("Die Antwort des Systemhelfers ist unlesbar.") from None
        if message.get("ok") is True:
            return message.get("result")
        try:
            kind = Kind(str(message.get("kind")))
        except ValueError:
            kind = Kind.FAILED
        raise HelperError(str(message.get("error") or "Unbekannter Fehler."), kind)
