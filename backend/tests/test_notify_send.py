# SPDX-License-Identifier: GPL-3.0-only
"""Sending one message: e-mail, Pushover, Telegram, WhatsApp through OpenWA (step 3.4).

Against small stand-ins on this computer (:mod:`fakeservers`); the services' addresses
are swapped for theirs.
"""

import socket
from email import message_from_string
from email.header import decode_header, make_header

import pytest

from fakeservers import FakeHttp, FakeSmtp, HttpRequest, SmtpState
from reifeos.notify import send
from reifeos.notify.channels import (
    EmailChannel,
    MessageChannel,
    OpenWaChannel,
    PushoverChannel,
    TelegramChannel,
)
from reifeos.notify.routing import message_for
from reifeos.notify.send import SENDERS, SendError

MESSAGE = message_for("power_failed", "alarm", "Die Stromversorgung ist ausgefallen.", "schrank")
INFO = message_for("program_finished", "info", "Salami fertig.", "schrank")


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setenv("NO_PROXY", "*")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


# --- e-mail --------------------------------------------------------------------------------


def mail_config(port: int, **changes: object) -> EmailChannel:
    values: dict[str, object] = {
        "host": "127.0.0.1",
        "port": port,
        "security": "none",
        "username": "schrank@example.org",
        "password": "geheim",
        "recipients": ["koch@example.org", "frau@example.org"],
    }
    return EmailChannel.model_validate(values | changes)


async def test_mail_to_every_recipient_with_login() -> None:
    with FakeSmtp(SmtpState(user="schrank@example.org", password="geheim")) as smtp:
        await SENDERS[MessageChannel.EMAIL](mail_config(smtp.port), MESSAGE)
    assert smtp.state.logins == [("schrank@example.org", "geheim")]
    assert [mail.recipients for mail in smtp.state.mails] == [
        ["koch@example.org"],
        ["frau@example.org"],
    ]  # one mail each, as in Pi-Ager
    mail = message_from_string(smtp.state.mails[0].data)
    assert str(make_header(decode_header(mail["Subject"]))) == MESSAGE.subject
    assert mail["From"] == "schrank@example.org"
    assert mail["To"] == "koch@example.org"
    body = mail.get_payload(decode=True)
    assert isinstance(body, bytes)
    assert body.decode().splitlines() == MESSAGE.body.splitlines()


async def test_mail_without_login_from_its_own_sender() -> None:
    with FakeSmtp() as smtp:
        config = mail_config(smtp.port, username="", password="", sender="reifeos@example.org")
        await SENDERS[MessageChannel.EMAIL](config, INFO)
    assert smtp.state.logins == []
    assert smtp.state.mails[0].sender == "reifeos@example.org"


async def test_mail_errors_are_named() -> None:
    with FakeSmtp(SmtpState(user="schrank@example.org", password="anders")) as smtp:
        with pytest.raises(SendError, match="lehnt die Anmeldung ab") as error:
            await SENDERS[MessageChannel.EMAIL](mail_config(smtp.port), MESSAGE)
        assert "geheim" not in str(error.value)
    state = SmtpState(user="schrank@example.org", password="geheim", refuse={"frau@example.org"})
    refused = "nimmt die Empfänger nicht an: frau@example\\.org"
    with FakeSmtp(state) as smtp, pytest.raises(SendError, match=refused):
        await SENDERS[MessageChannel.EMAIL](mail_config(smtp.port), MESSAGE)
    with pytest.raises(SendError, match="Mailserver nicht erreichbar"):
        await SENDERS[MessageChannel.EMAIL](mail_config(free_port()), MESSAGE)


async def test_ssl_on_a_port_without_it_is_explained() -> None:
    """Port 587 with "security": "ssl": the server answers in plain text (seen at the Pi)."""
    with FakeSmtp() as smtp:
        config = mail_config(smtp.port, security="ssl")
        with pytest.raises(SendError, match=f"spricht auf Port {smtp.port} kein SSL") as error:
            await SENDERS[MessageChannel.EMAIL](config, MESSAGE)
    assert "Port 587 mit STARTTLS" in str(error.value)


async def test_port_465_without_ssl_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    def silent(*args: object, **kwargs: object) -> None:
        raise TimeoutError

    monkeypatch.setattr("smtplib.SMTP.connect", silent)
    config = mail_config(465, security="starttls")
    with pytest.raises(SendError, match=r"antwortet nicht binnen 30 s\. Port 465 braucht SSL"):
        await SENDERS[MessageChannel.EMAIL](config, MESSAGE)


# --- Pushover ------------------------------------------------------------------------------


def pushover_answer(request: HttpRequest) -> tuple[int, object]:
    if "token=gut" in request.body.decode():
        return 200, {"status": 1, "request": "abc"}
    return 400, {"token": "invalid", "errors": ["application token is invalid"], "status": 0}


async def test_pushover(monkeypatch: pytest.MonkeyPatch) -> None:
    config = PushoverChannel(user_key="u" * 30, api_token="gut")
    with FakeHttp(pushover_answer) as api:
        monkeypatch.setattr(send, "PUSHOVER_URL", f"{api.url}/1/messages.json")
        await SENDERS[MessageChannel.PUSHOVER](config, MESSAGE)
        await SENDERS[MessageChannel.PUSHOVER](config, INFO)
        with pytest.raises(SendError, match="Pushover meldet 400: application token is invalid"):
            await SENDERS[MessageChannel.PUSHOVER](
                config.model_copy(update={"api_token": "x"}), INFO
            )
    from urllib.parse import parse_qs

    alarm, info = (parse_qs(request.body.decode()) for request in api.requests[:2])
    assert api.requests[0].path == "/1/messages.json"
    assert alarm["user"] == ["u" * 30]
    assert alarm["title"] == [MESSAGE.subject]
    assert alarm["message"] == [MESSAGE.body]
    assert alarm["priority"] == ["1"]  # an alarm stands out
    assert info["priority"] == ["0"]


# --- Telegram ------------------------------------------------------------------------------


async def test_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(request: HttpRequest) -> tuple[int, object]:
        if request.path.startswith("/bot123:gut/"):
            return 200, {"ok": True, "result": {"message_id": 1}}
        if request.path.startswith("/bot123:fremd/"):
            return 400, {"ok": False, "description": "Bad Request: chat not found"}
        return 404, {"ok": False, "description": "Not Found"}

    config = TelegramChannel(bot_token="123:gut", chat_id="-1001234")
    with FakeHttp(answer) as api:
        monkeypatch.setattr(send, "TELEGRAM_URL", api.url)
        await SENDERS[MessageChannel.TELEGRAM](config, MESSAGE)
        with pytest.raises(SendError, match="Telegram meldet 400: Bad Request: chat not found"):
            await SENDERS[MessageChannel.TELEGRAM](
                config.model_copy(update={"bot_token": "123:fremd"}), INFO
            )
        with pytest.raises(SendError, match="Bot-Token unbekannt") as error:
            await SENDERS[MessageChannel.TELEGRAM](
                config.model_copy(update={"bot_token": "123:alt"}), INFO
            )
        assert "123:alt" not in str(error.value)  # the token is in the address, not in errors
    request = api.requests[0]
    assert request.path == "/bot123:gut/sendMessage"
    assert request.json() == {
        "chat_id": "-1001234",
        "text": MESSAGE.full_text,
        "disable_web_page_preview": True,
    }


async def test_unreachable_service_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(send, "TELEGRAM_URL", f"http://127.0.0.1:{free_port()}")
    with pytest.raises(SendError, match="Telegram nicht erreichbar"):
        await SENDERS[MessageChannel.TELEGRAM](TelegramChannel(bot_token="1:x", chat_id="1"), INFO)


# --- WhatsApp (OpenWA) ---------------------------------------------------------------------


def openwa_config(url: str, **changes: object) -> OpenWaChannel:
    values: dict[str, object] = {
        "url": url,
        "api_key": "wa-key",
        "session": "sess-1",
        "chat_id": "+49 151 123-45678",
    }
    return OpenWaChannel.model_validate(values | changes)


def openwa_answer(request: HttpRequest) -> tuple[int, object]:
    if request.headers.get("x-api-key") != "wa-key":
        return 401, {"statusCode": 401, "message": "Invalid API key", "error": "Unauthorized"}
    if request.method == "GET" and request.path == "/api/sessions?name=Reifeschrank":
        return 200, [{"id": "sess-1", "name": "Reifeschrank", "status": "ready"}]
    if request.method == "GET":
        return 200, []
    if request.path == "/api/sessions/sess-1/messages/send-text":
        return 201, {"messageId": "true_49151@c.us_ABC", "timestamp": 1}
    if request.path == "/api/sessions/sess-2/messages/send-text":
        return 400, {"statusCode": 400, "message": ["Session is not active"], "error": "Bad"}
    return 404, {"statusCode": 404, "message": "Session not found", "error": "Not Found"}


async def test_openwa_like_the_iobroker_adapter() -> None:
    with FakeHttp(openwa_answer) as api:
        await SENDERS[MessageChannel.OPENWA](openwa_config(api.url), MESSAGE)
    [request] = api.requests
    assert request.method == "POST"
    assert request.path == "/api/sessions/sess-1/messages/send-text"
    assert request.headers["x-api-key"] == "wa-key"
    assert request.headers["idempotency-key"] == MESSAGE.key
    assert request.json() == {"chatId": "4915112345678@c.us", "text": MESSAGE.full_text}


async def test_openwa_session_by_its_name() -> None:
    with FakeHttp(openwa_answer) as api:
        await SENDERS[MessageChannel.OPENWA](openwa_config(api.url, session="Reifeschrank"), INFO)
    assert [r.path for r in api.requests] == [
        "/api/sessions/Reifeschrank/messages/send-text",
        "/api/sessions?name=Reifeschrank",
        "/api/sessions/sess-1/messages/send-text",
    ]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"api_key": "falsch"}, "lehnt den API-Key ab"),
        ({"session": "sess-2"}, "OpenWA meldet 400: Session is not active"),
        ({"session": "gibt-es-nicht"}, "OpenWA meldet 404: Session not found"),
    ],
)
async def test_openwa_errors(changes: dict[str, object], message: str) -> None:
    with FakeHttp(openwa_answer) as api, pytest.raises(SendError, match=message) as error:
        await SENDERS[MessageChannel.OPENWA](openwa_config(api.url, **changes), INFO)
    assert "wa-key" not in str(error.value)
