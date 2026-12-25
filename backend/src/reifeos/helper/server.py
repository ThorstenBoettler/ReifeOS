# SPDX-License-Identifier: GPL-3.0-only
"""The system helper itself: socket, actions, start (``reifeos-helper``, step 3.5).

systemd listens on :data:`~reifeos.helper.protocol.SOCKET_PATH` (``reifeos-helper.socket``,
only root and the group ``reifeos`` may connect) and starts the helper with the first
connection; after :data:`IDLE_S` without a request the helper ends again, so it costs no
memory most of the time.

Each connection gets a thread: reading the status works while a backup is copied. Only
one change runs at a time (:data:`CHANGES`); a second one waits briefly and is refused
if the first one takes longer. The helper only answers the user ``reifeos`` and root,
checked with the credentials of the connection, besides the rights of the socket.
"""

import argparse
import contextlib
import logging
import os
import pwd
import socket
import struct
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from reifeos import __version__
from reifeos.helper.backup import BackupStore
from reifeos.helper.base import Outcome
from reifeos.helper.hardware import HardwareConfig
from reifeos.helper.journal import Journal
from reifeos.helper.network import Network
from reifeos.helper.protocol import (
    MAX_FDS,
    MAX_MESSAGE,
    SOCKET_PATH,
    HelperError,
    Kind,
    decode,
    encode,
)
from reifeos.helper.restore import Restorer
from reifeos.helper.timedate import Clock
from reifeos.helper.update import Updater
from reifeos.logsetup import setup_logging, use_language

logger = logging.getLogger("reifeos.helper")

IDLE_S: Final = 60.0
REQUEST_TIMEOUT_S: Final = 10.0
"""A client has this long to send its request."""
CHANGE_WAIT_S: Final = 5.0
"""A change waits this long for the one before."""
SERVICE_USER: Final = "reifeos"
SYSTEMD_FIRST_FD: Final = 3

Handler = Callable[[dict[str, Any], list[int]], Outcome]


@dataclass(frozen=True, slots=True)
class Action:
    handler: Handler
    changes: bool
    """Changes the system: one at a time."""
    takes_files: bool = False


def actions(
    network: Network,
    clock: Clock,
    backup: BackupStore,
    hardware: HardwareConfig,
    journal: Journal,
    updater: Updater,
    restorer: Restorer,
) -> dict[str, Action]:
    return {
        "ping": Action(lambda args, fds: Outcome({"version": __version__}), changes=False),
        "network.status": Action(network.status, changes=False),
        "wifi.scan": Action(network.scan, changes=False),
        "wifi.connect": Action(network.connect, changes=True),
        "wifi.forget": Action(network.forget, changes=True),
        "hotspot.configure": Action(network.configure_hotspot, changes=True),
        "hotspot.start": Action(network.start_hotspot, changes=True),
        "hotspot.stop": Action(network.stop_hotspot, changes=True),
        "hotspot.fallback": Action(network.fallback_hotspot, changes=True),
        "wifi.retry": Action(network.retry_wifi, changes=True),
        "time.status": Action(clock.status, changes=False),
        "time.set": Action(clock.set_time, changes=True),
        "time.zone": Action(clock.set_zone, changes=True),
        "system.reboot": Action(clock.reboot, changes=True),
        "system.poweroff": Action(clock.poweroff, changes=True),
        "backup.check": Action(backup.check, changes=True),
        "backup.store": Action(backup.store, changes=True, takes_files=True),
        # both mount the share, and only one can be mounted at a time
        "backup.list": Action(backup.files, changes=True),
        "backup.fetch": Action(backup.fetch, changes=True, takes_files=True),
        "hardware.status": Action(hardware.status, changes=False),
        "hardware.configure": Action(hardware.configure, changes=True),
        "log.read": Action(journal.read, changes=False),
        "update.start": Action(updater.start, changes=True),
        "restore.start": Action(restorer.start, changes=True),
    }


def peer_uid(conn: socket.socket) -> int | None:
    """The user id of the other end; ``None`` where the system cannot tell (not Linux)."""
    option = getattr(socket, "SO_PEERCRED", None)
    if option is None:
        return None
    pid_uid_gid = conn.getsockopt(socket.SOL_SOCKET, option, struct.calcsize("3i"))
    return int(struct.unpack("3i", pid_uid_gid)[1])


def _close_all(fds: Iterable[int]) -> None:
    for fd in fds:
        with contextlib.suppress(OSError):
            os.close(fd)


class Helper:
    def __init__(
        self,
        table: dict[str, Action],
        *,
        allowed_uids: frozenset[int] | None,
        idle_s: float = IDLE_S,
        request_timeout_s: float = REQUEST_TIMEOUT_S,
        change_wait_s: float = CHANGE_WAIT_S,
        poll_s: float = 0.5,
    ) -> None:
        self.table = table
        self.poll_s = poll_s
        self.allowed_uids = allowed_uids
        self.idle_s = idle_s
        self.request_timeout_s = request_timeout_s
        self.change_wait_s = change_wait_s
        self._changes = threading.Lock()
        self._changing = ""
        self._busy = 0
        self._busy_lock = threading.Lock()
        self._stopped = threading.Event()
        self._ready_logged = False

    def stop(self) -> None:
        """End :meth:`serve` soon, without waiting for :attr:`idle_s`."""
        self._stopped.set()

    def wait_idle(self, timeout_s: float = 10.0) -> bool:
        """Wait until no request runs, including what runs after an answer (for tests)."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            with self._busy_lock:
                if self._busy == 0:
                    return True
            time.sleep(0.01)
        return False

    # --- serving --------------------------------------------------------------------

    def serve(self, listener: socket.socket) -> None:
        """Answer requests until none came for :attr:`idle_s` and none is running."""
        listener.settimeout(min(self.idle_s, self.poll_s))
        last = time.monotonic()
        while not self._stopped.is_set():
            try:
                conn, _ = listener.accept()
            except TimeoutError:
                with self._busy_lock:
                    busy = self._busy
                if busy:
                    last = time.monotonic()
                elif time.monotonic() - last >= self.idle_s:
                    logger.debug("Idle, ending")
                    return
                continue
            last = time.monotonic()
            with self._busy_lock:
                self._busy += 1
            threading.Thread(target=self._connection, args=(conn,), daemon=True).start()

    def _connection(self, conn: socket.socket) -> None:
        try:
            with conn:
                after = self.handle(conn)
            if after is not None:
                self._after(after)
        except Exception:
            logger.exception("Request failed")
        finally:
            with self._busy_lock:
                self._busy -= 1

    def _after(self, after: Callable[[], None]) -> None:
        try:
            after()
        except Exception:
            logger.exception("Finishing an action failed")

    # --- one request ----------------------------------------------------------------

    def handle(self, conn: socket.socket) -> Callable[[], None] | None:
        """Read, check, run and answer one request; returns what runs after the answer."""
        conn.settimeout(self.request_timeout_s)
        fds: list[int] = []
        try:
            try:
                request, fds = self._read(conn)
            except (OSError, ValueError) as exc:
                logger.warning("Unreadable request: %s", exc)
                self._answer(conn, {"ok": False, "kind": Kind.INVALID, "error": "Unlesbar."})
                return None
            uid = peer_uid(conn)
            if self.allowed_uids is not None and uid not in self.allowed_uids:
                logger.warning("Refused a request from user id %s", uid)
                refused = "Der Systemhelfer nimmt nur Anfragen des ReifeOS-Dienstes an."
                self._answer(conn, {"ok": False, "kind": Kind.INVALID, "error": refused})
                return None
            self._follow_language(request)
            outcome, keep_lock = self._run(request, fds)
        finally:
            _close_all(fds)
        if isinstance(outcome, HelperError):
            self._answer(conn, {"ok": False, "kind": outcome.kind, "error": str(outcome)})
            return None
        self._answer(conn, {"ok": True, "result": outcome.result})
        after = outcome.after
        if not keep_lock:
            return after
        if after is None:
            self._release()
            return None

        def finish() -> None:
            try:
                after()
            finally:
                self._release()

        return finish

    def _follow_language(self, request: dict[str, Any]) -> None:
        """Write the log in the language of the service: it sends its own with each request,
        its settings are nothing the helper may read."""
        wanted = request.get("language")
        if wanted == "de" or wanted == "en":
            use_language(wanted)
        if not self._ready_logged:  # systemd starts the helper for the first request
            self._ready_logged = True
            logger.info("ReifeOS system helper %s ready", __version__)

    def _read(self, conn: socket.socket) -> tuple[dict[str, Any], list[int]]:
        data, fds, flags, _ = socket.recv_fds(conn, MAX_MESSAGE, MAX_FDS)
        if flags & getattr(socket, "MSG_CTRUNC", 0):
            _close_all(fds)
            raise ValueError("too many file descriptors")
        try:
            while data and not data.endswith(b"\n"):
                more = conn.recv(MAX_MESSAGE - len(data))
                if not more or len(data) + len(more) >= MAX_MESSAGE:
                    raise ValueError("request incomplete or too long")
                data += more
            return decode(data), list(fds)
        except BaseException:
            _close_all(fds)
            raise

    def _run(self, request: dict[str, Any], fds: list[int]) -> tuple[Outcome | HelperError, bool]:
        """The outcome and whether the change lock is held now (released after ``after``)."""
        name = request.get("action")
        args = request.get("args", {})
        action = self.table.get(name) if isinstance(name, str) else None
        if action is None or not isinstance(name, str):
            return HelperError(f"Unbekannte Aktion {name!r}.", Kind.UNKNOWN), False
        if not isinstance(args, dict):
            return HelperError("Die Argumente fehlen.", Kind.INVALID), False
        if fds and not action.takes_files:
            return HelperError("Diese Aktion nimmt keine Datei.", Kind.INVALID), False
        if action.changes and not self._changes.acquire(timeout=self.change_wait_s):
            return HelperError(
                f"Der Systemhelfer ist noch mit „{self._changing}“ beschäftigt.", Kind.CONFLICT
            ), False
        if action.changes:
            self._changing = name
        logger.info("Action %s", name)
        try:
            outcome = action.handler(args, fds)
        except HelperError as exc:
            logger.warning("Action %s refused: %s", name, exc)
            if action.changes:
                self._release()
            return exc, False
        except Exception as exc:
            logger.exception("Action %s failed", name)
            if action.changes:
                self._release()
            return HelperError(f"Interner Fehler im Systemhelfer: {exc}"), False
        return outcome, action.changes

    def _release(self) -> None:
        self._changing = ""
        self._changes.release()

    def _answer(self, conn: socket.socket, message: dict[str, Any]) -> None:
        try:
            data = encode(message)
        except (TypeError, ValueError) as exc:
            logger.error("Answer not sendable: %s", exc)
            data = encode({"ok": False, "kind": Kind.FAILED, "error": "Antwort zu lang."})
        try:
            conn.sendall(data)
        except OSError as exc:
            logger.warning("Could not answer: %s", exc)


# --- start ------------------------------------------------------------------------


def systemd_socket() -> socket.socket | None:
    """The socket systemd passes (socket activation), if it passes one."""
    if os.environ.get("LISTEN_PID") != str(os.getpid()):
        return None
    if int(os.environ.get("LISTEN_FDS", "0")) < 1:
        return None
    for name in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"):
        os.environ.pop(name, None)
    return socket.socket(fileno=SYSTEMD_FIRST_FD)


def _allowed(user: str) -> frozenset[int]:
    try:
        return frozenset({0, pwd.getpwnam(user).pw_uid})
    except KeyError:
        logger.warning("There is no user %s, only root may use the helper", user)
        return frozenset({0})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reifeos-helper",
        description=(
            "ReifeOS-Systemhelfer: WLAN, Hotspot, Uhr, Neustart, Backup, verbaute Komponenten, "
            "Protokoll, Update, Backup einspielen (läuft als root)."
        ),
    )
    parser.add_argument(
        "--socket", help=f"auf diesem Socket lauschen statt dem von systemd ({SOCKET_PATH})"
    )
    parser.add_argument("--user", default=SERVICE_USER, help="wer den Helfer benutzen darf")
    parser.add_argument("--idle", type=float, default=IDLE_S, help="Ende nach so vielen Sekunden")
    parser.add_argument("--debug", action="store_true", help="ausführlich protokollieren")
    args = parser.parse_args(argv)
    setup_logging("DEBUG" if args.debug else "INFO")
    listener = systemd_socket()
    if listener is None:
        if args.socket is None:
            parser.error("ohne systemd-Socket ist --socket nötig")
        path = Path(args.socket)
        path.unlink(missing_ok=True)
        # listening before the socket gets its name: whoever finds the file can connect
        # (between bind and listen a client is refused)
        unnamed = path.with_name(f".{path.name}.{os.getpid()}")
        unnamed.unlink(missing_ok=True)
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(unnamed))
        listener.listen(8)
        unnamed.replace(path)
    table = actions(
        Network(),
        Clock(),
        BackupStore(),
        HardwareConfig(),
        Journal(),
        Updater(),
        Restorer(),
    )
    helper = Helper(table, allowed_uids=_allowed(args.user), idle_s=args.idle)
    try:
        with listener:
            helper.serve(listener)
    finally:
        if args.socket is not None:
            Path(args.socket).unlink(missing_ok=True)
    return 0
