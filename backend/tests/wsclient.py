# SPDX-License-Identifier: GPL-3.0-only
"""A small WebSocket client for the tests, on wsproto like the server (step 3.3)."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any

from wsproto import ConnectionType, WSConnection
from wsproto.events import (
    AcceptConnection,
    CloseConnection,
    Event,
    Message,
    Ping,
    RejectConnection,
    Request,
)


class RejectedError(Exception):
    """The server answered the handshake with HTTP ``status``."""

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status


@dataclass(frozen=True)
class Closed:
    code: int
    reason: str


class LiveClient:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer
        self.ws = WSConnection(ConnectionType.CLIENT)
        self.closed: Closed | None = None
        self._events: list[Event] = []
        self._text = ""

    async def _next_event(self) -> Event | None:
        while not self._events:
            data = await self.reader.read(65536)
            self.ws.receive_data(data or None)
            self._events.extend(self.ws.events())
            if not data and not self._events:
                return None
        return self._events.pop(0)

    async def handshake(self, host: str, path: str, headers: Mapping[str, str]) -> None:
        extra = [(name.encode(), value.encode()) for name, value in headers.items()]
        self.writer.write(self.ws.send(Request(host=host, target=path, extra_headers=extra)))
        event = await self._next_event()
        if isinstance(event, RejectConnection):
            raise RejectedError(event.status_code)
        assert isinstance(event, AcceptConnection), event

    async def receive(self) -> dict[str, Any] | Closed:
        """The next message as JSON, or how the server closed the connection."""
        while True:
            event = await self._next_event()
            if event is None:
                self.closed = Closed(1006, "")
                return self.closed
            if isinstance(event, Ping):
                self.writer.write(self.ws.send(event.response()))
            elif isinstance(event, CloseConnection):
                self.closed = Closed(event.code, event.reason or "")
                with contextlib.suppress(Exception):
                    self.writer.write(self.ws.send(event.response()))
                return self.closed
            elif isinstance(event, Message):
                self._text += str(event.data)
                if event.message_finished:
                    text, self._text = self._text, ""
                    message: dict[str, Any] = json.loads(text)
                    return message

    async def message(self, kind: str, within_s: float = 5.0) -> dict[str, Any]:
        """The data of the next message of ``kind``, skipping the others."""
        async with asyncio.timeout(within_s):
            while True:
                received = await self.receive()
                assert not isinstance(received, Closed), received
                if received["type"] == kind:
                    data: dict[str, Any] = received["data"]
                    return data

    async def close_reason(self, within_s: float = 5.0) -> Closed:
        """Read until the server closes the connection."""
        async with asyncio.timeout(within_s):
            while True:
                received = await self.receive()
                if isinstance(received, Closed):
                    return received

    def send_text(self, text: str) -> None:
        self.writer.write(self.ws.send(Message(data=text)))

    async def close(self) -> None:
        if self.closed is None:
            with contextlib.suppress(Exception):
                self.writer.write(self.ws.send(CloseConnection(code=1000)))
        self.writer.close()
        with contextlib.suppress(Exception):
            await self.writer.wait_closed()


@contextlib.asynccontextmanager
async def connect(
    port: int,
    cookie: str | None = None,
    *,
    origin: str | None = "same",
    path: str = "/api/live",
    host: str = "127.0.0.1",
) -> AsyncIterator[LiveClient]:
    """A WebSocket to the server on ``port``, as a browser opens it (``Origin``)."""
    reader, writer = await asyncio.open_connection(host, port)
    client = LiveClient(reader, writer)
    netloc = f"{host}:{port}"
    headers: dict[str, str] = {}
    if origin is not None:
        headers["origin"] = f"http://{netloc}" if origin == "same" else origin
    if cookie is not None:
        headers["cookie"] = cookie
    try:
        await client.handshake(netloc, path, headers)
        yield client
    finally:
        await client.close()
