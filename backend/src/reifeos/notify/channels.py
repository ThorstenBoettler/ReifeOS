# SPDX-License-Identifier: GPL-3.0-only
"""The ways ReifeOS reports to people and other systems, and their access data (step 3.4).

Pi-Ager keeps them in the tables ``config_email_server``, ``config_email_recipient``,
``config_pushover``, ``config_telegram`` and ``config_mqtt`` of its database, in plain text
(only the mail password is encrypted, with a key on the same SD card). Here they live in a
file of their own that only the service can read (:mod:`reifeos.notify.credentials`), so a
copy of the database holds no access data. OpenWA (WhatsApp through a self-hosted
gateway) is new in ReifeOS.

Browser push is new too: messages straight to the browsers that asked for them, without an
account anywhere (:mod:`reifeos.notify.webpush`).

Fields marked as secret are never shown again: the API answers :data:`MASK` for them.
"""

import base64
import binascii
import hashlib
import re
from enum import StrEnum
from typing import Annotated, ClassVar, Final, Literal, Self
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

MASK: Final = "***"
"""Stands for a stored secret in what the API shows; sent back, it keeps the secret."""


class Channel(StrEnum):
    EMAIL = "email"
    PUSHOVER = "pushover"
    TELEGRAM = "telegram"
    OPENWA = "openwa"
    WEBPUSH = "webpush"
    MQTT = "mqtt"


class MessageChannel(StrEnum):
    """The channels that carry messages for people; MQTT carries every event anyway."""

    EMAIL = "email"
    PUSHOVER = "pushover"
    TELEGRAM = "telegram"
    OPENWA = "openwa"
    WEBPUSH = "webpush"


CHANNEL_NAMES: Final = {
    Channel.EMAIL: "E-Mail",
    Channel.PUSHOVER: "Pushover",
    Channel.TELEGRAM: "Telegram",
    Channel.OPENWA: "WhatsApp (OpenWA)",
    Channel.WEBPUSH: "Browser-Push",
    Channel.MQTT: "MQTT",
}

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Secret = Annotated[str, StringConstraints(max_length=500)]
Host = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)]
Port = Annotated[int, Field(ge=1, le=65535)]

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_HOST = re.compile(r"^[A-Za-z0-9.:\-\[\]]+$")


def _check_host(host: str) -> str:
    if not _HOST.match(host):
        raise ValueError("nur der Name oder die Adresse des Servers, ohne http:// und Pfad")
    return host


def _check_email(address: str) -> str:
    if not _EMAIL.match(address):
        raise ValueError(f"„{address}“ ist keine E-Mail-Adresse")
    return address


class ChannelConfig(BaseModel):
    """The access data of one channel."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    SECRETS: ClassVar[tuple[str, ...]] = ()
    """The fields that hold secrets."""

    def masked(self) -> dict[str, object]:
        """As the API shows it: each stored secret as :data:`MASK`."""
        shown = self.model_dump(mode="json")
        for name in self.SECRETS:
            if shown.get(name):
                shown[name] = MASK
        return shown

    def keeping(self, stored: "ChannelConfig | None") -> Self:
        """This one with each secret sent as :data:`MASK` taken from ``stored``."""
        if not isinstance(stored, type(self)):
            missing = [name for name in self.SECRETS if getattr(self, name) == MASK]
            if missing:
                raise ValueError(f"{', '.join(missing)}: kein gespeicherter Wert vorhanden")
            return self
        kept = {name: getattr(stored, name) for name in self.SECRETS if getattr(self, name) == MASK}
        return self.model_copy(update=kept)


class EmailChannel(ChannelConfig):
    """An SMTP server and who gets the mail (Pi-Ager: one mail per recipient)."""

    SECRETS: ClassVar[tuple[str, ...]] = ("password",)

    host: Host
    port: Port = 587
    security: Literal["ssl", "starttls", "none"] | None = None
    """``ssl`` (port 465), ``starttls`` (port 587) or ``none``; without it, by the port
    as in Pi-Ager: 465 ssl, 587 starttls, anything else none."""
    username: Text = ""
    """Login at the server; without it, no login."""
    password: Secret = ""
    sender: Text = ""
    """The address the mail comes from; without it the user name, as in Pi-Ager."""
    recipients: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)]] = (
        Field(min_length=1, max_length=10)
    )

    @field_validator("host")
    @classmethod
    def _host(cls, host: str) -> str:
        return _check_host(host)

    @field_validator("recipients")
    @classmethod
    def _check_recipients(cls, recipients: list[str]) -> list[str]:
        return [_check_email(address) for address in recipients]

    @model_validator(mode="after")
    def _check_sender(self) -> Self:
        if not _EMAIL.match(self.from_address):
            raise ValueError("sender oder username muss eine E-Mail-Adresse sein")
        return self

    @property
    def from_address(self) -> str:
        return self.sender or self.username

    @property
    def tls(self) -> Literal["ssl", "starttls", "none"]:
        if self.security is not None:
            return self.security
        return {465: "ssl", 587: "starttls"}.get(self.port, "none")  # type: ignore[return-value]


class PushoverChannel(ChannelConfig):
    SECRETS: ClassVar[tuple[str, ...]] = ("api_token",)

    user_key: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9]{30}$")]
    """The user (or group) key from pushover.net, 30 letters and digits."""
    api_token: Secret
    """The token of an application registered at pushover.net."""


class TelegramChannel(ChannelConfig):
    SECRETS: ClassVar[tuple[str, ...]] = ("bot_token",)

    bot_token: Secret
    """From @BotFather, like ``123456:ABC-DEF...``."""
    chat_id: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^-?\d{1,20}$|^@\w{4,}$")
    ]
    """The chat that gets the messages: a number (a group: negative) or ``@channelname``."""


class OpenWaChannel(ChannelConfig):
    """WhatsApp through a self-hosted OpenWA gateway (github.com/rmyndharis/OpenWA).

    The same three values as in the ioBroker adapter for OpenWA: the address of the
    gateway, its API key and the session; the recipient is written like there too.
    """

    SECRETS: ClassVar[tuple[str, ...]] = ("api_key",)

    url: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^https?://[^\s/]+(/\S*)?$")
    ]
    """Where the gateway answers, e.g. ``http://192.168.1.100:2785``."""
    api_key: Secret
    session: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    """The session (the WhatsApp account that sends), by its id or its name."""
    chat_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    """Who gets the messages: a phone number with country code (``+49 151 123-45678``), a
    group id (``123456789-1620000000``, with ``group``) or a whole chat id with ``@``."""
    group: bool = False
    """``chat_id`` is a group."""

    @field_validator("url")
    @classmethod
    def _strip_slash(cls, url: str) -> str:
        return url.rstrip("/")

    @property
    def chat(self) -> str:
        """The chat id OpenWA expects, as the ioBroker adapter builds it."""
        return openwa_chat_id(self.chat_id, group=self.group)

    @model_validator(mode="after")
    def _check_chat(self) -> Self:
        openwa_chat_id(self.chat_id, group=self.group)
        return self


def openwa_chat_id(raw: str, *, group: bool = False) -> str:
    """``491511234567@c.us`` from ``+49 151 123-45678``, ``...@g.us`` for a group; an id
    with ``@`` (``...@c.us``, ``...@lid``) stays as it is. Like the ioBroker adapter."""
    text = raw.strip()
    if "@" in text:
        chat = re.sub(r"\s+", "", text)
        if not re.fullmatch(r"[^@]+@[^@]+", chat):
            raise ValueError(f"„{raw}“ ist keine Chat-ID wie 491511234567@c.us")
        return chat
    if group:
        group_id = re.sub(r"\s+", "", text)
        if not re.fullmatch(r"[0-9-]+", group_id):
            raise ValueError(f"„{raw}“ ist keine Gruppen-ID wie 123456789-1620000000")
        return f"{group_id}@g.us"
    number = re.sub(r"[\s\-/().]", "", text)
    if number.startswith("+"):
        number = number[1:]
    elif number.startswith("00"):
        number = number[2:]
    if not re.fullmatch(r"\d+", number):
        raise ValueError(f"„{raw}“ ist keine Telefonnummer")
    if number.startswith("0"):
        raise ValueError(f"Die Telefonnummer „{raw}“ braucht die Ländervorwahl, etwa 4915112345678")
    if not 7 <= len(number) <= 15:
        raise ValueError(f"„{raw}“ ist zu kurz oder zu lang für eine Telefonnummer")
    return f"{number}@c.us"


# --- browser push ----------------------------------------------------------------------------

MAX_DEVICES: Final = 20
PUSH_SERVICES: Final = {
    "push.apple.com": "Apple",
    "googleapis.com": "Google",
    "mozilla.com": "Mozilla",
    "windows.com": "Microsoft",
}
"""Who passes the messages on to the browser, by the end of the endpoint's host."""


def _key_bytes(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        return b""


PushDeviceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
]
"""What the list calls a browser, like ``iPhone (App)``."""
Origin = Annotated[
    str, StringConstraints(max_length=300, pattern=r"^https?://[A-Za-z0-9.:\-\[\]]+$")
]
"""Where a browser has ReifeOS (``https://reifeos.example.org``): a click on a message
opens it, and the push service gets it as the sender's contact."""


class PushSubscription(BaseModel):
    """What a browser got from its push service when it asked for messages."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    endpoint: Annotated[str, StringConstraints(max_length=2000, pattern=r"^https://[^\s/]+/\S+$")]
    """Where the messages for this browser go, at the push service of its maker. Whoever
    knows it can bother the browser, so it is a secret."""
    p256dh: Annotated[str, StringConstraints(max_length=200)]
    """The browser's public key: only this browser can read the messages."""
    auth: Annotated[str, StringConstraints(max_length=100)]
    """A secret between the browser and ReifeOS, part of the encryption."""

    @field_validator("p256dh")
    @classmethod
    def _check_p256dh(cls, key: str) -> str:
        raw = _key_bytes(key)
        if len(raw) != 65 or raw[0] != 4:
            raise ValueError("kein öffentlicher P-256-Schlüssel")
        return key

    @field_validator("auth")
    @classmethod
    def _check_auth(cls, auth: str) -> str:
        if len(_key_bytes(auth)) != 16:
            raise ValueError("kein Geheimnis mit 16 Bytes")
        return auth

    @property
    def id(self) -> str:
        """Names the subscription without giving it away; the browser computes the same."""
        return hashlib.sha256(self.endpoint.encode()).hexdigest()[:16]

    @property
    def service(self) -> str:
        """Who passes the messages on: ``Apple``, ``Google`` ..."""
        host = urlsplit(self.endpoint).hostname or ""
        for end, name in PUSH_SERVICES.items():
            if host == end or host.endswith(f".{end}"):
                return name
        return host


class PushDevice(PushSubscription):
    """One browser that gets messages."""

    name: PushDeviceName
    origin: Origin
    added: float = 0.0
    """When it was switched on (Unix time)."""


class WebPushChannel(ChannelConfig):
    """Messages straight to browsers (Web Push, RFC 8030): the key pair that says who
    sends (VAPID) and the browsers that asked for messages."""

    private_key: Secret
    public_key: Annotated[str, StringConstraints(max_length=200)]
    devices: Annotated[list[PushDevice], Field(max_length=MAX_DEVICES)] = []

    def masked(self) -> dict[str, object]:
        """Only the list of the browsers, without what is needed to send to them."""
        return {
            "devices": [
                {
                    "id": device.id,
                    "name": device.name,
                    "service": device.service,
                    "added": device.added,
                }
                for device in self.devices
            ]
        }

    def device(self, device_id: str) -> PushDevice | None:
        return next((device for device in self.devices if device.id == device_id), None)


class MqttChannel(ChannelConfig):
    """A broker that gets the values and the events (Pi-Ager: ``pi_ager_cl_mqtt.py``)."""

    SECRETS: ClassVar[tuple[str, ...]] = ("password",)

    host: Host
    port: Port = 1883
    tls: bool = False
    username: Text = ""
    password: Secret = ""
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    """Start of every topic; without it the host name of the Pi, as in Pi-Ager:
    ``<topic>/status/temperature_avg``."""
    interval_s: Annotated[float, Field(ge=1, le=3600)] = 10.0
    """How often the values go out (Pi-Ager: every 5 s)."""

    @field_validator("host")
    @classmethod
    def _host(cls, host: str) -> str:
        return _check_host(host)

    @field_validator("topic")
    @classmethod
    def _check_topic(cls, topic: str) -> str:
        if any(char in topic for char in "#+\x00"):
            raise ValueError("ohne # und +")
        return topic.strip("/")


CHANNEL_MODELS: Final[dict[Channel, type[ChannelConfig]]] = {
    Channel.EMAIL: EmailChannel,
    Channel.PUSHOVER: PushoverChannel,
    Channel.TELEGRAM: TelegramChannel,
    Channel.OPENWA: OpenWaChannel,
    Channel.WEBPUSH: WebPushChannel,
    Channel.MQTT: MqttChannel,
}


class Channels(BaseModel):
    """Everything in the access data file; a channel that is ``None`` is not set up."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    email: EmailChannel | None = None
    pushover: PushoverChannel | None = None
    telegram: TelegramChannel | None = None
    openwa: OpenWaChannel | None = None
    webpush: WebPushChannel | None = None
    mqtt: MqttChannel | None = None

    def get(self, channel: Channel) -> ChannelConfig | None:
        """The channel if it is set up; browser push is, once a browser is on the list."""
        found: ChannelConfig | None = getattr(self, channel.value)
        if isinstance(found, WebPushChannel) and not found.devices:
            return None
        return found

    def with_channel(self, channel: Channel, config: ChannelConfig | None) -> "Channels":
        return self.model_copy(update={channel.value: config})

    def configured(self) -> list[Channel]:
        return [channel for channel in Channel if self.get(channel) is not None]
