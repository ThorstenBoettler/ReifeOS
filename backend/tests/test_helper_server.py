# SPDX-License-Identifier: GPL-3.0-only
"""The socket of the system helper and the service's client for it (step 3.5)."""

import os
import pwd
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from reifeos import __version__
from reifeos.helper import server
from reifeos.helper.base import Outcome
from reifeos.helper.client import HelperClient, HelperUnavailableError
from reifeos.helper.protocol import HelperError, InvalidRequestError, Kind
from reifeos.helper.server import Action, Helper, main, systemd_socket
from reifeos.logsetup import use_language

Start = Callable[..., HelperClient]


@pytest.fixture
def start(socket_dir: Path) -> Iterator[Start]:
    threads: list[threading.Thread] = []

    def start(table: dict[str, Action], **options: Any) -> HelperClient:
        path = socket_dir / f"helper{len(threads)}.sock"
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(path))
        listener.listen(8)
        options.setdefault("allowed_uids", None)
        options.setdefault("idle_s", 0.3)
        options.setdefault("change_wait_s", 0.2)
        options.setdefault("poll_s", 0.02)
        helper = Helper(table, **options)

        def serve() -> None:
            with listener:
                helper.serve(listener)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        threads.append(thread)
        return HelperClient(str(path), timeout_s=5.0)

    yield start
    for thread in threads:
        thread.join(timeout=10)
        assert not thread.is_alive()


def _echo(args: dict[str, Any], fds: list[int]) -> Outcome:
    return Outcome({"args": args})


def _fail(args: dict[str, Any], fds: list[int]) -> Outcome:
    raise HelperError("Geht nicht.", Kind.CONFLICT)


def _invalid(args: dict[str, Any], fds: list[int]) -> Outcome:
    raise InvalidRequestError("Falsch.")


def _crash(args: dict[str, Any], fds: list[int]) -> Outcome:
    raise RuntimeError("kaputt")


def _read_file(args: dict[str, Any], fds: list[int]) -> Outcome:
    with os.fdopen(os.dup(fds[0]), "rb") as file:
        return Outcome(file.read().decode())


TABLE = {
    "ping": Action(lambda args, fds: Outcome({"version": __version__}), changes=False),
    "echo": Action(_echo, changes=False),
    "fail": Action(_fail, changes=True),
    "invalid": Action(_invalid, changes=False),
    "crash": Action(_crash, changes=True),
    "read": Action(_read_file, changes=True, takes_files=True),
}


async def test_ping(start: Start) -> None:
    client = start(TABLE)
    assert await client.call("ping") == {"version": __version__}
    assert await client.call("echo", {"a": [1, "ä"]}) == {"args": {"a": [1, "ä"]}}


def test_refusals_keep_their_kind(start: Start) -> None:
    client = start(TABLE)
    for action, kind, text in [
        ("nope", Kind.UNKNOWN, "Unbekannte Aktion 'nope'."),
        ("fail", Kind.CONFLICT, "Geht nicht."),
        ("invalid", Kind.INVALID, "Falsch."),
        ("crash", Kind.FAILED, "Interner Fehler im Systemhelfer: kaputt"),
    ]:
        with pytest.raises(HelperError) as error:
            client.call_blocking(action, {}, [], 5.0)
        assert error.value.kind is kind
        assert str(error.value) == text
    # a failed change does not block the next one
    with pytest.raises(HelperError, match="Geht nicht"):
        client.call_blocking("fail", {}, [], 5.0)


def test_a_file_goes_over_as_descriptor(start: Start, tmp_path: Path) -> None:
    client = start(TABLE)
    path = tmp_path / "backup"
    path.write_text("Inhalt", encoding="utf-8")
    fd = os.open(path, os.O_RDONLY)
    assert client.call_blocking("read", {}, [fd], 5.0) == "Inhalt"
    with pytest.raises(OSError):  # the client closed its copy
        os.fstat(fd)
    fd = os.open(path, os.O_RDONLY)
    with pytest.raises(HelperError, match="nimmt keine Datei") as error:
        client.call_blocking("echo", {}, [fd], 5.0)
    assert error.value.kind is Kind.INVALID


def test_one_change_at_a_time_and_after_the_answer(start: Start) -> None:
    release = threading.Event()
    finished = threading.Event()

    def slow(args: dict[str, Any], fds: list[int]) -> Outcome:
        def after() -> None:
            release.wait(10)
            finished.set()

        return Outcome("switching", after)

    client = start(TABLE | {"slow": Action(slow, changes=True)})
    assert client.call_blocking("slow", {}, [], 5.0) == "switching"
    assert not finished.is_set()  # the answer came first
    with pytest.raises(HelperError, match="noch mit „slow“ beschäftigt") as error:
        client.call_blocking("fail", {}, [], 5.0)
    assert error.value.kind is Kind.CONFLICT
    assert client.call_blocking("ping", {}, [], 5.0)  # reading still works
    release.set()
    assert finished.wait(5)
    with pytest.raises(HelperError, match="Geht nicht"):
        client.call_blocking("fail", {}, [], 5.0)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="SO_PEERCRED is Linux only")
def test_only_allowed_users(start: Start) -> None:
    client = start(TABLE, allowed_uids=frozenset({os.getuid() + 1}))
    with pytest.raises(HelperError, match="nur Anfragen des ReifeOS-Dienstes"):
        client.call_blocking("ping", {}, [], 5.0)
    allowed = start(TABLE, allowed_uids=frozenset({os.getuid()}))
    assert allowed.call_blocking("ping", {}, [], 5.0)


def test_the_log_is_in_the_language_of_the_service(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Service and helper are two processes: the service sends its language along."""
    client = start(TABLE)
    seen: list[str] = []
    monkeypatch.setattr(server, "use_language", seen.append)
    client.call_blocking("ping", {}, [], 5.0)
    use_language("en")
    client.call_blocking("ping", {}, [], 5.0)
    monkeypatch.setattr("reifeos.helper.client.language", lambda: "fr")
    client.call_blocking("ping", {}, [], 5.0)
    assert seen == ["de", "en"]


def test_garbage_is_refused(start: Start) -> None:
    client = start(TABLE)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect(client.path)
        sock.sendall(b"[1, 2]\n")
        assert b'"kind":"invalid"' in sock.recv(1000)


def test_without_helper(socket_dir: Path) -> None:
    client = HelperClient(str(socket_dir / "missing.sock"))
    with pytest.raises(HelperUnavailableError, match="läuft nicht"):
        client.call_blocking("ping", {}, [], 1.0)


def test_no_systemd_socket_without_systemd(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LISTEN_PID", raising=False)
    assert systemd_socket() is None
    monkeypatch.setenv("LISTEN_PID", str(os.getpid() + 1))
    monkeypatch.setenv("LISTEN_FDS", "1")
    assert systemd_socket() is None


def test_command_line(socket_dir: Path) -> None:
    """``reifeos-helper --socket``: serves until idle, then removes its socket."""
    path = socket_dir / "main.sock"
    user = pwd.getpwuid(os.getuid()).pw_name
    codes: list[int] = []
    argv = ["--socket", str(path), "--user", user, "--idle", "0.5"]
    thread = threading.Thread(target=lambda: codes.append(main(argv)))
    thread.start()
    for _ in range(250):
        if path.exists():
            break
        time.sleep(0.02)
    client = HelperClient(str(path))
    assert client.call_blocking("ping", {}, [], 5.0) == {"version": __version__}
    thread.join(10)
    assert codes == [0]
    assert not path.exists()
