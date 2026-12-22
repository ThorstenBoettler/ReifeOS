# SPDX-License-Identifier: GPL-3.0-only
"""Small stand-ins for a mail server, a web API and an MQTT broker (tests of step 3.4).

Each listens on 127.0.0.1 on a free port and records what it gets. They speak just
enough of their protocol for Python's ``smtplib``, ``urllib`` and paho-mqtt.
"""

import asyncio
import base64
import json
import socketserver
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# --- HTTP ----------------------------------------------------------------------------------


@dataclass
class HttpRequest:
    method: str
    path: str
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)


type Responder = Callable[[HttpRequest], tuple[int, Any]]


class FakeHttp:
    """Answers every request with ``responder(request)``: status and a JSON value."""

    def __init__(self, responder: Responder) -> None:
        self.responder = responder
        self.requests: list[HttpRequest] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                request = HttpRequest(
                    self.command,
                    self.path,
                    {name.lower(): value for name, value in self.headers.items()},
                    self.rfile.read(length),
                )
                fake.requests.append(request)
                status, answer = fake.responder(request)
                raw = json.dumps(answer).encode() if answer is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = _answer  # noqa: N815 - names http.server asks for

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self._thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)

    def __enter__(self) -> "FakeHttp":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(5)


# --- SMTP ----------------------------------------------------------------------------------


@dataclass
class Mail:
    sender: str
    recipients: list[str]
    data: str


@dataclass
class SmtpState:
    user: str = ""
    password: str = ""
    refuse: set[str] = field(default_factory=set)
    """Recipients the server does not take."""
    logins: list[tuple[str, str]] = field(default_factory=list)
    mails: list[Mail] = field(default_factory=list)


class _SmtpHandler(socketserver.StreamRequestHandler):
    server: "_SmtpServer"

    def _send(self, line: str) -> None:
        self.wfile.write(line.encode() + b"\r\n")

    def handle(self) -> None:
        state = self.server.state
        sender, recipients = "", list[str]()
        self._send("220 fake.test ESMTP")
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            line = raw.decode(errors="replace").rstrip("\r\n")
            verb = line.split(" ", 1)[0].upper()
            if verb == "EHLO":
                self.wfile.write(b"250-fake.test\r\n250-AUTH PLAIN\r\n250 8BITMIME\r\n")
            elif verb == "AUTH":
                _, _, encoded = line.split(" ", 2)
                _, user, password = base64.b64decode(encoded).decode().split("\0")
                state.logins.append((user, password))
                if (user, password) == (state.user, state.password):
                    self._send("235 ok")
                else:
                    self._send("535 5.7.8 Authentication credentials invalid")
            elif verb == "MAIL":
                sender, recipients = line.split(":", 1)[1].strip("<> "), []
                self._send("250 ok")
            elif verb == "RCPT":
                recipient = line.split(":", 1)[1].strip("<> ")
                if recipient in state.refuse:
                    self._send("550 5.1.1 no such user")
                else:
                    recipients.append(recipient)
                    self._send("250 ok")
            elif verb == "DATA":
                self._send("354 go ahead")
                lines = []
                while (data := self.rfile.readline()) not in (b".\r\n", b""):
                    lines.append(data.decode())
                state.mails.append(Mail(sender, recipients, "".join(lines)))
                self._send("250 queued")
            elif verb == "QUIT":
                self._send("221 bye")
                return
            else:
                self._send("250 ok")


class _SmtpServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    state: SmtpState


class FakeSmtp:
    def __init__(self, state: SmtpState | None = None) -> None:
        self.server = _SmtpServer(("127.0.0.1", 0), _SmtpHandler)
        self.server.state = state or SmtpState()
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)

    @property
    def state(self) -> SmtpState:
        return self.server.state

    def __enter__(self) -> "FakeSmtp":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(5)


# --- MQTT ----------------------------------------------------------------------------------


@dataclass
class Published:
    topic: str
    payload: str
    qos: int
    retain: bool


@dataclass
class Connected:
    client_id: str
    username: str | None
    password: str | None
    will: tuple[str, str] | None


def _string(data: bytes, at: int) -> tuple[bytes, int]:
    length = int.from_bytes(data[at : at + 2])
    return data[at + 2 : at + 2 + length], at + 2 + length


class FakeBroker:
    """MQTT 3.1.1 for one or more clients: connect, publish (QoS 0 and 1), ping."""

    def __init__(self, users: dict[str, str] | None = None) -> None:
        self.users = users
        """``None``: anyone may connect; else user name -> password."""
        self.connected: list[Connected] = []
        self.published: list[Published] = []
        self._server: asyncio.Server | None = None
        self._writers: set[asyncio.StreamWriter] = set()
        self.port = 0

    async def start(self, port: int = 0) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        assert self._server is not None
        self._server.close()
        for writer in list(self._writers):
            writer.close()
        await self._server.wait_closed()

    def payloads(self, topic: str) -> list[str]:
        return [message.payload for message in self.published if message.topic == topic]

    def topics(self) -> Iterator[str]:
        return (message.topic for message in self.published)

    async def wait_for(self, check: Callable[[], bool], within_s: float = 5.0) -> None:
        async with asyncio.timeout(within_s):
            while not check():  # noqa: ASYNC110 - polling what the broker received
                await asyncio.sleep(0.01)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._writers.add(writer)
        try:
            while True:
                header = (await reader.readexactly(1))[0]
                length, shift = 0, 0
                while True:
                    byte = (await reader.readexactly(1))[0]
                    length += (byte & 0x7F) << shift
                    shift += 7
                    if not byte & 0x80:
                        break
                body = await reader.readexactly(length)
                kind = header >> 4
                if kind == 1:
                    if not self._connect(body, writer):
                        break
                elif kind == 3:
                    self._publish(header, body, writer)
                elif kind == 12:
                    writer.write(b"\xd0\x00")
                elif kind == 14:
                    break
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self._writers.discard(writer)
            writer.close()

    def _connect(self, body: bytes, writer: asyncio.StreamWriter) -> bool:
        _, at = _string(body, 0)
        flags = body[at + 1]
        at += 4  # level, flags, keep alive
        client_id, at = _string(body, at)
        will = None
        if flags & 0x04:
            topic, at = _string(body, at)
            message, at = _string(body, at)
            will = (topic.decode(), message.decode())
        username = password = None
        if flags & 0x80:
            raw, at = _string(body, at)
            username = raw.decode()
        if flags & 0x40:
            raw, at = _string(body, at)
            password = raw.decode()
        self.connected.append(Connected(client_id.decode(), username, password, will))
        allowed = self.users is None or (
            username is not None and self.users.get(username) == password
        )
        writer.write(b"\x20\x02\x00" + (b"\x00" if allowed else b"\x04"))
        return allowed

    def _publish(self, header: int, body: bytes, writer: asyncio.StreamWriter) -> None:
        qos, retain = (header >> 1) & 3, bool(header & 1)
        topic, at = _string(body, 0)
        if qos:
            packet_id, at = body[at : at + 2], at + 2
            writer.write(b"\x40\x02" + packet_id)
        self.published.append(Published(topic.decode(), body[at:].decode(), qos, retain))
