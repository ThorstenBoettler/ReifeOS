# SPDX-License-Identifier: GPL-3.0-only
"""The web server of the API, as one more task of the core.

uvicorn runs inside the service's event loop. The service opens the port itself, so a
port that is taken is not the end of the service (uvicorn would exit the process): it
is reported once as the event ``api_unavailable`` and tried again every
:data:`RETRY_S` seconds, while measuring and controlling go on. Signals stay with the
service; when it stops, the server finishes the requests it has (at most
:data:`SHUTDOWN_S`) and closes.
"""

import asyncio
import contextlib
import logging
import socket
from collections.abc import Iterator

import uvicorn
from fastapi import FastAPI

from reifeos.config import ApiSettings
from reifeos.core.events import EventLog

logger = logging.getLogger(__name__)

RETRY_S = 30.0
SHUTDOWN_S = 5
WS_MAX_SIZE = 4096
"""Bytes a browser may send in one WebSocket message; it has nothing to send."""
WS_PING_S = 20.0
"""A WebSocket whose browser does not answer a ping within this is closed."""
LOCAL_PROXIES = ("127.0.0.1", "::1")
"""Always trusted with ``X-Forwarded-*``, as uvicorn does by default."""


def listen_socket(host: str, port: int) -> socket.socket:
    """A listening TCP socket; ``OSError`` if the address cannot be used."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    dualstack = family == socket.AF_INET6 and host == "::" and socket.has_dualstack_ipv6()
    return socket.create_server((host, port), family=family, dualstack_ipv6=dualstack)


class _Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        # the service handles SIGTERM and SIGINT and stops this task
        yield


class ApiServer:
    def __init__(
        self,
        app: FastAPI,
        settings: ApiSettings,
        events: EventLog | None = None,
        *,
        retry_s: float = RETRY_S,
    ) -> None:
        self.app = app
        self.settings = settings
        self.events = events
        self.retry_s = retry_s
        self.port: int | None = None
        """The port while the server listens (the chosen one with ``port = 0``)."""
        self.listening = asyncio.Event()
        """Set while the server listens."""
        # "Started server process" and the like; problems still get through
        logging.getLogger("uvicorn.error").setLevel(logging.WARNING)

    def uvicorn_config(self) -> uvicorn.Config:
        return uvicorn.Config(
            self.app,
            lifespan="off",
            log_config=None,
            access_log=False,
            server_header=False,
            http="h11",
            ws="wsproto",  # small and pure Python, on top of h11 like the HTTP side
            ws_max_size=WS_MAX_SIZE,
            ws_per_message_deflate=False,  # would cost 300 kB per browser, the LAN is fast
            ws_ping_interval=WS_PING_S,
            ws_ping_timeout=WS_PING_S,
            timeout_graceful_shutdown=SHUTDOWN_S,
            # the Pi itself and the configured reverse proxies (HTTPS in front of the service)
            forwarded_allow_ips=[*LOCAL_PROXIES, *self.settings.trusted_proxies],
        )

    async def run(self) -> None:
        """Serve until cancelled (a task of the core)."""
        sock = await self._listen()
        server = _Server(self.uvicorn_config())
        serving = asyncio.ensure_future(server.serve(sockets=[sock]))
        self.listening.set()
        try:
            await asyncio.shield(serving)
        except asyncio.CancelledError:
            server.should_exit = True
            with contextlib.suppress(Exception):
                await serving
            raise
        finally:
            self.listening.clear()
            self.port = None
            sock.close()

    async def _listen(self) -> socket.socket:
        host, port = self.settings.host, self.settings.port
        reported = False
        while True:
            try:
                sock = listen_socket(host, port)
            except OSError as exc:
                if not reported:
                    reported = True
                    message = (
                        f"Die API kann {host}:{port} nicht öffnen ({exc.strerror or exc}), "
                        f"neuer Versuch alle {self.retry_s:.0f} s"
                    )
                    if self.events is not None:
                        await self.events.emit("api_unavailable", "warning", message)
                    else:
                        logger.warning("%s", message)
                await asyncio.sleep(self.retry_s)
                continue
            self.port = sock.getsockname()[1]
            shown = host
            if host in {"0.0.0.0", "::"}:  # every address: name the Pi as the Mac sees it
                name = socket.gethostname()
                shown = name if "." in name else f"{name}.local"
            if reported:
                logger.warning("The API listens now on port %d", self.port)
            logger.info(
                "API on port %d, documentation: http://%s:%d/api/docs", self.port, shown, self.port
            )
            return sock
