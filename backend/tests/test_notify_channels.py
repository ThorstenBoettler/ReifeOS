# SPDX-License-Identifier: GPL-3.0-only
"""Access data of the channels: checks, secrets as "***" (step 3.4)."""

import pytest
from pydantic import ValidationError

from reifeos.notify.channels import (
    MASK,
    Channel,
    Channels,
    EmailChannel,
    MqttChannel,
    OpenWaChannel,
    PushoverChannel,
    TelegramChannel,
    openwa_chat_id,
)

EMAIL = EmailChannel(
    host="smtp.example.org",
    username="schrank@example.org",
    password="geheim",
    recipients=["koch@example.org"],
)


@pytest.mark.parametrize(
    ("port", "security", "tls"),
    [(465, None, "ssl"), (587, None, "starttls"), (25, None, "none"), (2525, "ssl", "ssl")],
)
def test_mail_encryption_follows_the_port_as_in_pi_ager(
    port: int, security: str | None, tls: str
) -> None:
    config = EMAIL.model_copy(update={"port": port, "security": security})
    assert config.tls == tls


def test_mail_needs_a_sender_address() -> None:
    assert EMAIL.from_address == "schrank@example.org"  # the user name, as in Pi-Ager
    with_sender = EmailChannel(
        host="mail.local", sender="reifeos@example.org", recipients=["a@example.org"]
    )
    assert with_sender.from_address == "reifeos@example.org"
    with pytest.raises(ValidationError, match="sender oder username"):
        EmailChannel(host="mail.local", username="schrank", recipients=["a@example.org"])
    with pytest.raises(ValidationError, match="keine E-Mail-Adresse"):
        EmailChannel(host="mail.local", sender="x@example.org", recipients=["kaputt"])
    with pytest.raises(ValidationError, match="ohne http"):
        EmailChannel(host="smtp://mail.local", sender="x@example.org", recipients=["a@b.de"])


def test_secrets_are_shown_as_mask_and_kept_when_sent_back() -> None:
    shown = EMAIL.masked()
    assert shown["password"] == MASK
    assert shown["username"] == "schrank@example.org"
    sent_back = EmailChannel.model_validate(shown | {"recipients": ["neu@example.org"]})
    kept = sent_back.keeping(EMAIL)
    assert kept.password == "geheim"
    assert kept.recipients == ["neu@example.org"]
    changed = EmailChannel.model_validate(shown | {"password": "anders"}).keeping(EMAIL)
    assert changed.password == "anders"
    no_password = EmailChannel(host="mail.local", sender="a@b.de", recipients=["c@d.de"])
    assert no_password.masked()["password"] == ""  # nothing stored, nothing to hide


def test_mask_without_a_stored_secret_is_refused() -> None:
    config = PushoverChannel(user_key="u" * 30, api_token=MASK)
    with pytest.raises(ValueError, match="api_token: kein gespeicherter Wert"):
        config.keeping(None)
    with pytest.raises(ValueError, match="api_token"):
        config.keeping(TelegramChannel(bot_token="1:x", chat_id="42"))  # another channel


def test_pushover_and_telegram_values_are_checked() -> None:
    with pytest.raises(ValidationError, match="user_key"):
        PushoverChannel(user_key="zu-kurz", api_token="t")
    assert TelegramChannel(bot_token="1:x", chat_id="-100123").chat_id == "-100123"
    assert TelegramChannel(bot_token="1:x", chat_id="@reifekanal").chat_id == "@reifekanal"
    with pytest.raises(ValidationError, match="chat_id"):
        TelegramChannel(bot_token="1:x", chat_id="Thorsten")


@pytest.mark.parametrize(
    ("entered", "group", "chat"),
    [
        ("4915112345678", False, "4915112345678@c.us"),
        ("+49 151 123-45678", False, "4915112345678@c.us"),
        ("0049 (151) 123/456.78", False, "4915112345678@c.us"),
        ("123456789-1620000000", True, "123456789-1620000000@g.us"),
        ("4915112345678@c.us", False, "4915112345678@c.us"),
        ("1234567890 @lid", False, "1234567890@lid"),
    ],
)
def test_whatsapp_recipient_like_the_iobroker_adapter(entered: str, group: bool, chat: str) -> None:
    assert openwa_chat_id(entered, group=group) == chat


@pytest.mark.parametrize(
    ("entered", "group", "message"),
    [
        ("0151 12345678", False, "Ländervorwahl"),
        ("Thorsten", False, "keine Telefonnummer"),
        ("49151", False, "zu kurz"),
        ("Grillfreunde", True, "keine Gruppen-ID"),
        ("a@b@c", False, "keine Chat-ID"),
    ],
)
def test_whatsapp_recipient_errors(entered: str, group: bool, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        openwa_chat_id(entered, group=group)


def test_openwa_channel() -> None:
    config = OpenWaChannel(
        url="http://192.168.1.100:2785/",
        api_key="key",
        session="ReifeOS Bot",
        chat_id="+49 151 123-45678",
    )
    assert config.url == "http://192.168.1.100:2785"
    assert config.chat == "4915112345678@c.us"
    assert config.masked()["api_key"] == MASK
    with pytest.raises(ValidationError, match="Ländervorwahl"):
        OpenWaChannel(url="http://wa:2785", api_key="k", session="s", chat_id="0151 1234567")
    with pytest.raises(ValidationError, match="url"):
        OpenWaChannel(url="wa:2785", api_key="k", session="s", chat_id="4915112345678")


def test_mqtt_topic() -> None:
    config = MqttChannel(host="192.168.1.5", topic="/keller/schrank/")
    assert config.topic == "keller/schrank"
    assert (config.port, config.tls, config.interval_s) == (1883, False, 10.0)
    with pytest.raises(ValidationError, match="ohne # und"):
        MqttChannel(host="broker", topic="schrank/#")


def test_channels() -> None:
    channels = Channels()
    assert channels.configured() == []
    channels = channels.with_channel(Channel.EMAIL, EMAIL)
    assert channels.get(Channel.EMAIL) == EMAIL
    assert channels.configured() == [Channel.EMAIL]
    assert channels.with_channel(Channel.EMAIL, None).configured() == []
