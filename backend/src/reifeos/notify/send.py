# SPDX-License-Identifier: GPL-3.0-only
"""Sending one message on one channel: e-mail, Pushover, Telegram, WhatsApp (step 3.4).
Browser push has its own module, :mod:`reifeos.notify.webpush`.

Origin: the mail part follows Pi-Ager's ``messenger/pi_ager_cl_send_email.py``
(Tronje-the-Falconer/Pi-Ager, commit 9caf293, GPL-3.0): SSL on port 465, STARTTLS on
587, one mail per recipient, the user name as sender. Pushover and Telegram use their
public HTTP APIs directly (Pi-Ager: the ``pushover`` module and ``requests``), so no
extra package is needed. OpenWA is sent as the ioBroker adapter for OpenWA does it
(``lib/send.js``): ``POST /api/sessions/{session}/messages/send-text`` with ``x-api-key``.

Every sender blocks (sockets), so it runs in a thread, and raises :class:`SendError`
with a German reason that never contains a secret. The mail and HTTP modules are loaded
only when a message goes out: a cabinet without channels does not carry them.
"""

import asyncio
import json
import logging
import ssl
import urllib.parse
from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Any, Final

from reifeos import __version__
from reifeos.notify.channels import (
    EmailChannel,
    MessageChannel,
    OpenWaChannel,
    PushoverChannel,
    TelegramChannel,
)
from reifeos.notify.routing import Message

if TYPE_CHECKING:
    import smtplib

logger = logging.getLogger(__name__)

TIMEOUT_S: Final = 30.0
"""How long one attempt may take, per connection (the ioBroker adapter: 30 s)."""
PUSHOVER_URL = "https://api.pushover.net/1/messages.json"
TELEGRAM_URL = "https://api.telegram.org"
MAX_ANSWER: Final = 64 * 1024
"""Bytes of an HTTP answer read at most."""
CHAT_LIMIT: Final = 4096
"""Characters Telegram and WhatsApp (OpenWA) take in one message."""


class SendError(Exception):
    """The message did not get through; the text says why, in German."""


# --- HTTP ----------------------------------------------------------------------------------


def request(
    url: str,
    *,
    method: str = "POST",
    data: bytes | None = None,
    json_body: Mapping[str, Any] | None = None,
    form: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
    what: str,
) -> tuple[int, Any]:
    """Status and the JSON of the answer (``None`` if it is none). ``what`` names the
    service in errors; ``url`` never appears in them (Telegram has its token in it)."""
    import urllib.error  # only needed once a message goes out
    import urllib.request

    all_headers = {"User-Agent": f"ReifeOS/{__version__}", "Accept": "application/json"}
    if json_body is not None:
        data = json.dumps(json_body).encode()
        all_headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        all_headers["Content-Type"] = "application/x-www-form-urlencoded"
    all_headers.update(headers or {})
    prepared = urllib.request.Request(url, data=data, headers=all_headers, method=method)
    try:
        with urllib.request.urlopen(prepared, timeout=TIMEOUT_S) as response:
            status, raw = response.status, response.read(MAX_ANSWER)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(MAX_ANSWER)
        exc.close()
    except urllib.error.URLError as exc:
        raise SendError(f"{what} nicht erreichbar: {_reason(exc.reason)}") from None
    except TimeoutError:
        raise SendError(f"{what} antwortet nicht binnen {TIMEOUT_S:.0f} s") from None
    except OSError as exc:
        raise SendError(f"{what} nicht erreichbar: {_reason(exc)}") from None
    try:
        answer = json.loads(raw) if raw.strip() else None
    except (json.JSONDecodeError, UnicodeDecodeError):
        answer = None
    return status, answer


def _reason(reason: object) -> str:
    if isinstance(reason, TimeoutError):
        return f"keine Antwort binnen {TIMEOUT_S:.0f} s"
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"Zertifikat nicht gültig ({reason.verify_message})"
    if isinstance(reason, OSError) and reason.strerror:
        return reason.strerror
    return str(reason) or type(reason).__name__


def _text(value: object) -> str:
    """An error text from an answer: a string, or a list of them."""
    if isinstance(value, list):
        return "; ".join(str(item) for item in value)
    return str(value)


def shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --- e-mail --------------------------------------------------------------------------------


def _send_email(config: EmailChannel, message: Message) -> None:
    import smtplib  # only needed once a mail goes out
    from email.message import EmailMessage
    from email.utils import formatdate, make_msgid

    context = ssl.create_default_context()
    try:
        smtp: smtplib.SMTP
        if config.tls == "ssl":
            smtp = smtplib.SMTP_SSL(config.host, config.port, timeout=TIMEOUT_S, context=context)
        else:
            smtp = smtplib.SMTP(config.host, config.port, timeout=TIMEOUT_S)
        with smtp:
            smtp.ehlo()
            if config.tls == "starttls":
                smtp.starttls(context=context)
                smtp.ehlo()
            if config.username:
                smtp.login(config.username, config.password)
            for recipient in config.recipients:
                mail = EmailMessage()
                mail["Subject"] = message.subject
                mail["From"] = config.from_address
                mail["To"] = recipient
                mail["Date"] = formatdate(message.time, localtime=True)
                mail["Message-ID"] = make_msgid("reifeos")
                mail.set_content(message.body)
                smtp.send_message(mail)
    except smtplib.SMTPAuthenticationError:
        raise SendError(
            "Der Mailserver lehnt die Anmeldung ab: Benutzername oder Passwort stimmen nicht"
        ) from None
    except smtplib.SMTPNotSupportedError as exc:
        raise SendError(f"Der Mailserver kann das nicht: {_smtp_text(exc)}") from None
    except smtplib.SMTPRecipientsRefused as exc:
        refused = ", ".join(exc.recipients)
        raise SendError(f"Der Mailserver nimmt die Empfänger nicht an: {refused}") from None
    except smtplib.SMTPSenderRefused as exc:
        raise SendError(f"Der Mailserver nimmt den Absender nicht an: {exc.sender}") from None
    except smtplib.SMTPResponseException as exc:
        raise SendError(f"Der Mailserver meldet {exc.smtp_code}: {_smtp_text(exc)}") from None
    except smtplib.SMTPException as exc:
        raise SendError(f"Fehler beim Mailserver: {exc}") from None
    except ssl.SSLError as exc:
        text = f"Verschlüsselung zum Mailserver gescheitert: {_reason(exc)}"
        if config.tls == "ssl" and exc.reason == "WRONG_VERSION_NUMBER":
            text = f"Der Mailserver spricht auf Port {config.port} kein SSL. {_MAIL_PORTS}"
        raise SendError(text) from None
    except TimeoutError:
        text = f"Der Mailserver antwortet nicht binnen {TIMEOUT_S:.0f} s"
        if config.tls != "ssl" and config.port == 465:
            text += f". Port 465 braucht SSL. {_MAIL_PORTS}"
        raise SendError(text) from None
    except OSError as exc:
        raise SendError(f"Mailserver nicht erreichbar: {_reason(exc)}") from None


_MAIL_PORTS: Final = (
    'Meist passt Port 465 mit SSL oder Port 587 mit STARTTLS ("security" weglassen, dann '
    "richtet es sich nach dem Port)."
)


def _smtp_text(exc: "smtplib.SMTPException") -> str:
    error = getattr(exc, "smtp_error", None)
    if isinstance(error, bytes):
        return error.decode(errors="replace")
    return str(error or exc)


# --- Pushover --------------------------------------------------------------------------------


def _send_pushover(config: PushoverChannel, message: Message) -> None:
    status, answer = request(
        PUSHOVER_URL,
        form={
            "token": config.api_token,
            "user": config.user_key,
            "title": shorten(message.subject, 250),
            "message": shorten(message.body, 1024),
            "priority": "1" if message.severity == "alarm" else "0",
            "timestamp": str(int(message.time)),
        },
        what="Pushover",
    )
    if status == 200 and isinstance(answer, dict) and answer.get("status") == 1:
        return
    errors = answer.get("errors") if isinstance(answer, dict) else None
    raise SendError(
        f"Pushover meldet {status}: {_text(errors) if errors else 'unbekannter Fehler'}"
    )


# --- Telegram --------------------------------------------------------------------------------


def _send_telegram(config: TelegramChannel, message: Message) -> None:
    status, answer = request(
        f"{TELEGRAM_URL}/bot{config.bot_token}/sendMessage",
        json_body={
            "chat_id": config.chat_id,
            "text": shorten(message.full_text, CHAT_LIMIT),
            "disable_web_page_preview": True,
        },
        what="Telegram",
    )
    if status == 200 and isinstance(answer, dict) and answer.get("ok") is True:
        return
    description = answer.get("description") if isinstance(answer, dict) else None
    if status == 404:
        description = "Bot-Token unbekannt"
    raise SendError(f"Telegram meldet {status}: {description or 'unbekannter Fehler'}")


# --- WhatsApp (OpenWA) -----------------------------------------------------------------------


def _openwa_error(status: int, answer: Any) -> str:
    detail = answer.get("message") if isinstance(answer, dict) else None
    if status == 401:
        return "OpenWA lehnt den API-Key ab (401)"
    return f"OpenWA meldet {status}: {_text(detail) if detail else 'unbekannter Fehler'}"


def _openwa_session_id(config: OpenWaChannel) -> str | None:
    """The id of the session named ``config.session``, if there is exactly one."""
    query = urllib.parse.urlencode({"name": config.session})
    status, answer = request(
        f"{config.url}/api/sessions?{query}",
        method="GET",
        headers={"x-api-key": config.api_key},
        what="OpenWA",
    )
    if status == 200 and isinstance(answer, list) and len(answer) == 1:
        found = answer[0]
        session_id = found.get("id") if isinstance(found, dict) else None
        if isinstance(session_id, str):
            return session_id
    return None


def _send_openwa(config: OpenWaChannel, message: Message) -> None:
    body = {"chatId": config.chat, "text": shorten(message.full_text, CHAT_LIMIT)}
    headers = {"x-api-key": config.api_key, "Idempotency-Key": message.key}

    def send(session: str) -> tuple[int, Any]:
        quoted = urllib.parse.quote(session, safe="")
        return request(
            f"{config.url}/api/sessions/{quoted}/messages/send-text",
            json_body=body,
            headers=headers,
            what="OpenWA",
        )

    status, answer = send(config.session)
    if status in (400, 404):
        # maybe the session's name instead of its id, as the adapter allows
        session_id = _openwa_session_id(config)
        if session_id is not None and session_id != config.session:
            status, answer = send(session_id)
    if 200 <= status < 300:
        return
    raise SendError(_openwa_error(status, answer))


type Sender = Callable[[Any, Message], Awaitable[None]]


def _in_thread(send: Callable[[Any, Message], None]) -> Sender:
    async def run(config: Any, message: Message) -> None:
        await asyncio.to_thread(send, config, message)

    return run


SENDERS: Final[dict[MessageChannel, Sender]] = {
    MessageChannel.EMAIL: _in_thread(_send_email),
    MessageChannel.PUSHOVER: _in_thread(_send_pushover),
    MessageChannel.TELEGRAM: _in_thread(_send_telegram),
    MessageChannel.OPENWA: _in_thread(_send_openwa),
}
