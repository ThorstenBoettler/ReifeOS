# SPDX-License-Identifier: GPL-3.0-only
"""Messages straight to the browser, on the phone or the computer (Web Push, RFC 8030).

Pi-Ager has nothing like it. A browser that shall get messages asks the push service of
its maker for an address and gives that to ReifeOS (the page "Benachrichtigungen"). A
message goes to that address, encrypted for this one browser, and the push service hands
it over, also when the browser or the app is closed. No account is needed; Apple, Google
and Mozilla see that a message goes out and when, not what it says.

The content is JSON in the form of "declarative web push": Safari (iOS 18.4, macOS 15.5)
shows it by itself, everywhere else the service worker does (``frontend/public/sw.js``).

What an address needs is in the access data file (:class:`~reifeos.notify.channels.
WebPushChannel`). The encryption runs in a process of its own
(:mod:`reifeos.notify.webpush_crypto`), which keeps its library out of the service.
"""

import asyncio
import base64
import contextlib
import json
import logging
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import urlsplit

from reifeos.notify.channels import PushDevice, WebPushChannel
from reifeos.notify.routing import Message
from reifeos.notify.send import SendError, request, shorten

logger = logging.getLogger(__name__)

TTL_S: Final = 24 * 3600
"""How long the push service keeps a message for a device that is off."""
TEXT_LIMIT: Final = 600
"""Characters of the text at most: the whole message has to fit into 4096 bytes, and the
devices show only the first few lines anyway."""
CRYPTO_TIMEOUT_S: Final = 30.0
CRYPTO_MODULE: Final = "reifeos.notify.webpush_crypto"
PAGE: Final = "/events"
"""What a click on a message opens."""


@dataclass(slots=True)
class PushResult:
    """What became of one message, by the ids of the devices."""

    delivered: set[str] = field(default_factory=set)
    gone: set[str] = field(default_factory=set)
    """The browser no longer wants messages (switched off, app removed): never again."""
    problems: dict[str, str] = field(default_factory=dict)
    """The others with the reason, in German."""


async def _crypto(job: dict[str, Any]) -> Any:
    """Let the other process do ``job``; :class:`SendError` if it cannot."""
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-m",
            CRYPTO_MODULE,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:  # e.g. no memory left for it
        raise SendError(f"Die Verschlüsselung für Browser-Push startet nicht: {exc}") from None
    try:
        async with asyncio.timeout(CRYPTO_TIMEOUT_S):
            out, errors = await process.communicate(json.dumps(job).encode())
    except TimeoutError:
        raise SendError("Die Verschlüsselung für Browser-Push hat zu lange gedauert") from None
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if process.returncode != 0:
        # the last line names the error, the lines above only where; none has a key in it
        reason = errors.decode(errors="replace").strip().rpartition("\n")[2]
        logger.error("%s failed (exit %s): %s", CRYPTO_MODULE, process.returncode, reason)
        raise SendError("Die Verschlüsselung für Browser-Push ist gescheitert, siehe Protokoll")
    return json.loads(out)


async def new_channel() -> WebPushChannel:
    """A new key pair, still without a browser."""
    return WebPushChannel(**await _crypto({"task": "keys"}))


def payload(message: Message, device: PushDevice) -> str:
    """The message as the browser gets it; the app's name is on every one anyway, so the
    title is only what happened. ``tag``: a second delivery replaces the first."""
    content = {
        "web_push": 8030,
        "notification": {
            "title": message.title,
            "lang": message.language,
            "body": f"{shorten(message.body, TEXT_LIMIT)} · {message.host}",
            "tag": message.key,
            "navigate": device.origin + PAGE,
        },
    }
    return json.dumps(content, ensure_ascii=False)


def _audience(endpoint: str) -> str:
    parts = urlsplit(endpoint)
    return f"{parts.scheme}://{parts.netloc}"


async def push(
    config: WebPushChannel,
    message: Message,
    devices: Sequence[PushDevice],
    now: float | None = None,
) -> PushResult:
    """Send ``message`` to ``devices``, to all at the same time."""
    result = PushResult()
    if not devices:
        return result
    sealed = await _crypto(
        {
            "task": "seal",
            "private_key": config.private_key,
            "now": time.time() if now is None else now,
            "messages": [
                {
                    "audience": _audience(device.endpoint),
                    # the push services want a real address here, Apple turns others away
                    "subject": device.origin if device.origin.startswith("https:") else None,
                    "p256dh": device.p256dh,
                    "auth": device.auth,
                    "payload": payload(message, device),
                }
                for device in devices
            ],
        }
    )
    urgency = "normal" if message.severity == "info" else "high"

    async def one(device: PushDevice, item: dict[str, str]) -> None:
        try:
            if await asyncio.to_thread(_post, device, item, urgency):
                result.delivered.add(device.id)
            else:
                result.gone.add(device.id)
        except SendError as exc:
            result.problems[device.id] = str(exc)
        except Exception as exc:  # one odd answer must not take the others with it
            logger.exception("Browser push to %s failed", device.service)
            result.problems[device.id] = f"unerwarteter Fehler ({type(exc).__name__})"

    await asyncio.gather(*map(one, devices, sealed))
    return result


def _post(device: PushDevice, item: dict[str, str], urgency: str) -> bool:
    """Whether the push service took it; ``False``: it no longer knows this browser."""
    if "error" in item:
        raise SendError(f"Verschlüsseln geht nicht ({item['error']}), bitte neu einschalten")
    body = item["body"]
    status, answer = request(
        device.endpoint,
        data=base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)),
        headers={
            "Authorization": item["authorization"],
            "Content-Type": "application/octet-stream",
            "Content-Encoding": "aes128gcm",
            "TTL": str(TTL_S),
            "Urgency": urgency,
        },
        what=device.service,
    )
    if 200 <= status < 300:
        return True
    if status in (404, 410):
        return False
    reason = None
    if isinstance(answer, dict):  # Apple: reason, Mozilla: message
        reason = answer.get("reason") or answer.get("message")
    text = f"{device.service} meldet {status}: {reason or 'unbekannter Fehler'}"
    if status in (401, 403):
        text += " (stimmt die Uhrzeit des Pi?)"
    raise SendError(text)
