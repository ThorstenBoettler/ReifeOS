# SPDX-License-Identifier: GPL-3.0-only
"""The notifier in the service: queues per channel, retries, test, changes (step 3.4)."""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from fakebrowser import FakeBrowser
from fakeservers import FakeBroker
from reifeos.control.monitoring_settings import EventKind, NotificationSettings
from reifeos.core.events import EventLog
from reifeos.db import Database, history
from reifeos.notify.channels import (
    MASK,
    MAX_DEVICES,
    Channel,
    Channels,
    EmailChannel,
    MessageChannel,
    MqttChannel,
    PushDevice,
    PushoverChannel,
    PushSubscription,
    TelegramChannel,
    WebPushChannel,
)
from reifeos.notify.credentials import CredentialsError, CredentialStore
from reifeos.notify.notifier import CHANGED_KIND, QUEUE_SIZE, NotConfiguredError, Notifier
from reifeos.notify.routing import Message
from reifeos.notify.send import SendError
from reifeos.notify.webpush import PushResult

EMAIL = EmailChannel(
    host="mail.local", username="a@example.org", password="geheim", recipients=["b@example.org"]
)
PUSHOVER = PushoverChannel(user_key="u" * 30, api_token="token")
ROUTING = NotificationSettings(
    events={
        EventKind.POWER_FAILED: [MessageChannel.EMAIL, MessageChannel.PUSHOVER],
        EventKind.SWITCH_CLOSED: [MessageChannel.TELEGRAM],  # not set up
        EventKind.SENSOR_FAILED: [MessageChannel.EMAIL],
    }
)


class FakeSender:
    def __init__(self, failures: int = 0, error: Exception | None = None) -> None:
        self.failures = failures
        self.error = error or SendError("Server weg")
        self.calls = 0
        self.sent: list[tuple[Any, Message]] = []

    async def __call__(self, config: Any, message: Message) -> None:
        self.calls += 1
        if self.failures:
            self.failures -= 1
            raise self.error
        self.sent.append((config, message))


class FakePush:
    """Stands for :func:`reifeos.notify.webpush.push`: per name of a device what becomes of
    each attempt, ``ok`` once the list is used up."""

    def __init__(self, **outcomes: list[str]) -> None:
        self.outcomes = outcomes
        self.attempts: list[list[str]] = []

    async def __call__(
        self, config: WebPushChannel, message: Message, devices: Sequence[PushDevice]
    ) -> PushResult:
        self.attempts.append([device.name for device in devices])
        result = PushResult()
        for device in devices:
            planned = self.outcomes.get(device.name)
            outcome = planned.pop(0) if planned else "ok"
            if outcome == "ok":
                result.delivered.add(device.id)
            elif outcome == "gone":
                result.gone.add(device.id)
            else:
                result.problems[device.id] = outcome
        return result


async def until(check: Callable[[], bool], within_s: float = 5.0) -> None:
    async with asyncio.timeout(within_s):
        while not check():  # noqa: ASYNC110 - polling state of the code under test
            await asyncio.sleep(0.01)


@contextlib.asynccontextmanager
async def running(notifier: Notifier) -> AsyncIterator[Notifier]:
    task = asyncio.create_task(notifier.run())
    try:
        yield notifier
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


class Setup:
    def __init__(self, db: Database, tmp_path: Path, **senders: FakeSender) -> None:
        self.senders = {
            channel: senders.get(channel.value, FakeSender()) for channel in MessageChannel
        }
        self.push = FakePush()
        self.events = EventLog(db)
        self.db = db
        self.store = CredentialStore(tmp_path / "credentials.json")
        self.probed: list[tuple[MqttChannel, str, Message]] = []
        channels = Channels(email=EMAIL, pushover=PUSHOVER)
        self.notifier = Notifier(
            self.store,
            channels,
            ROUTING,
            events=self.events,
            host="schrank",
            senders=self.senders,
            push=lambda config, message, devices: self.push(config, message, devices),
            probe_mqtt=lambda config, host, message: self.probed.append((config, host, message)),
            retry_delays_s=(0.0, 0.0),
        )
        self.events.add_listener(self.notifier.notify)

    async def stored_events(self, kind: str) -> list[history.Event]:
        events = await self.db.read(lambda c: history.events(c, limit=100))
        return [event for event in reversed(events) if event.kind == kind]


@pytest.fixture
def setup(db: Database, tmp_path: Path) -> Setup:
    return Setup(db, tmp_path)


async def test_an_event_goes_to_its_channels_that_are_set_up(setup: Setup) -> None:
    email, pushover = setup.senders[MessageChannel.EMAIL], setup.senders[MessageChannel.PUSHOVER]
    async with running(setup.notifier):
        await setup.events.emit("power_failed", "alarm", "Strom weg")
        await setup.events.emit("switch_closed", "info")  # Telegram is not set up
        await setup.events.emit("settings_changed", "info")  # not chosen
        await until(lambda: len(email.sent) == 1 and len(pushover.sent) == 1)
    config, message = email.sent[0]
    assert config == EMAIL
    assert (message.kind, message.severity, message.text) == ("power_failed", "alarm", "Strom weg")
    assert message.subject == "ReifeOS schrank: Stromausfall"
    assert pushover.sent[0] == (PUSHOVER, message)
    assert setup.senders[MessageChannel.TELEGRAM].calls == 0


async def test_a_message_is_tried_again(setup: Setup) -> None:
    email = setup.senders[MessageChannel.EMAIL] = FakeSender(failures=2)
    async with running(setup.notifier):
        await setup.events.emit("sensor_failed", "alarm", "Klimasensor")
        await until(lambda: len(email.sent) == 1)
    assert email.calls == 3
    assert await setup.stored_events("notification_failed") == []


async def test_after_three_attempts_an_event_says_so(
    setup: Setup, caplog: pytest.LogCaptureFixture
) -> None:
    email = setup.senders[MessageChannel.EMAIL] = FakeSender(failures=3)
    async with running(setup.notifier):
        await setup.events.emit("sensor_failed", "alarm", "Klimasensor")
        await until(lambda: bool(caplog.records) and email.calls == 3)
        await until(lambda: "notification_failed" in caplog.text)
    [event] = await setup.stored_events("notification_failed")
    assert event.severity == "warning"
    assert event.message == (
        "E-Mail: „Sensor ausgefallen“ nicht zugestellt, 3 Versuche: Server weg"
    )
    assert event.data == {"channel": "email", "kind": "sensor_failed", "reason": "Server weg"}
    assert email.sent == []


async def test_an_unexpected_error_counts_as_failed(setup: Setup) -> None:
    email = setup.senders[MessageChannel.EMAIL] = FakeSender(3, RuntimeError("kaputt"))
    async with running(setup.notifier):
        await setup.events.emit("sensor_failed", "alarm")
        await until(lambda: email.calls == 3)
        await until(lambda: setup.notifier._queues[MessageChannel.EMAIL].empty())
    await asyncio.sleep(0.05)
    [event] = await setup.stored_events("notification_failed")
    assert "unerwarteter Fehler (RuntimeError)" in event.message


async def test_too_many_waiting_messages_are_dropped(
    setup: Setup, caplog: pytest.LogCaptureFixture
) -> None:
    for _ in range(QUEUE_SIZE + 3):
        setup.notifier.notify("sensor_failed", "alarm", "", None)
    assert setup.notifier._queues[MessageChannel.EMAIL].qsize() == QUEUE_SIZE
    assert caplog.text.count("Too many messages waiting for email") == 3


async def test_routing_changes_take_effect_at_once(setup: Setup) -> None:
    pushover = setup.senders[MessageChannel.PUSHOVER]
    setup.notifier.routing = NotificationSettings(
        events={EventKind.PROGRAM_FINISHED: [MessageChannel.PUSHOVER]}
    )
    async with running(setup.notifier):
        await setup.events.emit("power_failed", "alarm")
        await setup.events.emit("program_finished", "info", "Salami fertig.")
        await until(lambda: len(pushover.sent) == 1)
    assert pushover.sent[0][1].kind == "program_finished"
    assert setup.senders[MessageChannel.EMAIL].calls == 0


async def test_messages_in_english(setup: Setup) -> None:
    """The language is a setting; what the service stores stays German."""
    setup.notifier.routing = setup.notifier.routing.model_copy(update={"language": "en"})
    email = setup.senders[MessageChannel.EMAIL]
    setup.senders[MessageChannel.PUSHOVER].failures = 5
    text = "Die Stromversorgung ist ausgefallen."
    async with running(setup.notifier):
        await setup.events.emit("power_failed", "alarm", text)
        await until(lambda: len(email.sent) == 1)
        await until(lambda: setup.senders[MessageChannel.PUSHOVER].calls == 3)
    await setup.notifier.test(Channel.EMAIL)
    assert [message.title for _, message in email.sent] == ["Power failure", "Test message"]
    assert email.sent[0][1].text == "The power supply has failed."
    assert {message.language for _, message in email.sent} == {"en"}
    [stored] = await setup.stored_events("power_failed")
    assert stored.message == text
    [failed] = await setup.stored_events("notification_failed")
    assert failed.message.startswith("Pushover: „Stromausfall“ nicht zugestellt, 3 Versuche: ")


async def test_test_message(setup: Setup, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="reifeos.notify.notifier")
    email = setup.senders[MessageChannel.EMAIL]
    await setup.notifier.test(Channel.EMAIL)
    [(config, message)] = email.sent
    assert config == EMAIL
    assert message.subject == "ReifeOS schrank: Testnachricht"
    with pytest.raises(NotConfiguredError, match="Telegram ist nicht eingerichtet"):
        await setup.notifier.test(Channel.TELEGRAM)
    setup.senders[MessageChannel.PUSHOVER].failures = 5
    with pytest.raises(SendError, match="Server weg"):
        await setup.notifier.test(Channel.PUSHOVER)
    assert setup.senders[MessageChannel.PUSHOVER].calls == 1  # no retry
    assert "Test message sent on email" in caplog.text
    assert "Test message not sent on pushover: Server weg" in caplog.text  # in the journal
    with pytest.raises(NotConfiguredError, match="MQTT"):
        await setup.notifier.test(Channel.MQTT)
    mqtt = MqttChannel(host="broker.local")
    await setup.notifier.configure(Channel.MQTT, mqtt)
    await setup.notifier.test(Channel.MQTT)
    assert [(c, h) for c, h, _ in setup.probed] == [(mqtt, "schrank")]


async def test_configure_stores_keeps_secrets_and_reports(setup: Setup) -> None:
    telegram = TelegramChannel(bot_token="1:geheim", chat_id="42")
    stored = await setup.notifier.configure(Channel.TELEGRAM, telegram)
    assert stored == telegram
    content = json.loads(setup.store.path.read_text())
    assert content["channels"]["telegram"]["bot_token"] == "1:geheim"
    assert setup.notifier.channels.telegram == telegram

    sent_back = TelegramChannel(bot_token=MASK, chat_id="43")
    stored = await setup.notifier.configure(Channel.TELEGRAM, sent_back)
    assert stored == TelegramChannel(bot_token="1:geheim", chat_id="43")
    assert setup.store.load().telegram == stored

    with pytest.raises(ValueError, match="kein gespeicherter Wert"):
        await setup.notifier.configure(
            Channel.OPENWA, PushoverChannel(user_key="u" * 30, api_token=MASK)
        )
    await setup.notifier.configure(Channel.TELEGRAM, None)
    await setup.notifier.configure(Channel.TELEGRAM, None)  # nothing to remove, no event
    assert setup.store.load().telegram is None
    events = await setup.stored_events("notifications_changed")
    assert [e.message for e in events] == [
        "Telegram eingerichtet (im Browser).",
        "Telegram geändert (im Browser).",
        "Telegram entfernt (im Browser).",
    ]
    assert all(e.data == {"channel": "telegram"} for e in events)
    assert not any("geheim" in json.dumps(e.data) + e.message for e in events)


# --- browser push ------------------------------------------------------------------------


async def with_browsers(setup: Setup, *names: str) -> list[PushDevice]:
    """The browsers ``names`` on the list, with a power failure going to all of them."""
    setup.notifier.routing = NotificationSettings(
        events={EventKind.POWER_FAILED: [MessageChannel.WEBPUSH]}
    )
    await setup.notifier.push_key()
    return [await setup.notifier.add_device(FakeBrowser(name).device(f"/{name}")) for name in names]


async def test_browsers_come_and_go(setup: Setup) -> None:
    notifier = setup.notifier
    with pytest.raises(ValueError, match="keinen Schlüssel"):
        await notifier.add_device(FakeBrowser("iPhone").device())
    key = await notifier.push_key()
    assert await notifier.push_key() == key  # made once
    with pytest.raises(NotConfiguredError, match="Browser-Push ist nicht eingerichtet"):
        await notifier.test(Channel.WEBPUSH)  # a key alone is not set up

    phone = await notifier.add_device(FakeBrowser("iPhone").device("/1"))
    laptop = await notifier.add_device(FakeBrowser("Mac").device("/2"))
    assert phone.added > 0
    again = phone.model_copy(update={"name": "Telefon"})
    await notifier.add_device(again)  # the same subscription: only the new name
    stored = setup.store.load().webpush
    assert stored is not None and stored == notifier.channels.webpush
    assert [device.name for device in stored.devices] == ["Mac", "Telefon"]

    assert await notifier.remove_device(laptop.id)
    assert not await notifier.remove_device(laptop.id)
    assert notifier.channels.configured() == [Channel.EMAIL, Channel.PUSHOVER, Channel.WEBPUSH]
    await notifier.configure(Channel.WEBPUSH, None)
    assert setup.store.load().webpush is None
    events = await setup.stored_events("notifications_changed")
    assert [e.message for e in events] == [
        "Browser-Push: „iPhone“ eingeschaltet.",
        "Browser-Push: „Mac“ eingeschaltet.",
        "Browser-Push: „Mac“ ausgeschaltet.",
        "Browser-Push entfernt (im Browser).",
    ]


async def test_a_browser_changes_its_subscription(setup: Setup) -> None:
    [phone] = await with_browsers(setup, "iPhone")
    new = PushSubscription.model_validate(FakeBrowser("neu").subscription("/neu"))
    renewed = await setup.notifier.renew_device(phone.id, new)
    assert renewed is not None and renewed.id == new.id
    assert (renewed.name, renewed.origin, renewed.auth) == ("iPhone", phone.origin, new.auth)
    # switched off here: the browser must not come back by itself
    assert await setup.notifier.renew_device(phone.id, new) is None
    channel = setup.store.load().webpush
    assert channel is not None and channel.devices == [renewed]


async def test_the_list_of_browsers_has_an_end(setup: Setup) -> None:
    names = [str(n) for n in range(MAX_DEVICES)]
    await with_browsers(setup, *names)
    with pytest.raises(ValueError, match="Mehr als 20 Geräte"):
        await setup.notifier.add_device(FakeBrowser("zu viel").device("/zuviel"))
    await setup.notifier.add_device(FakeBrowser("3").device("/3"))  # already on it


async def test_a_browser_gets_a_message_once(setup: Setup) -> None:
    await with_browsers(setup, "iPhone", "Mac")
    setup.push = push = FakePush(Mac=["Apple meldet 503", "Apple meldet 503"])
    async with running(setup.notifier):
        await setup.events.emit("power_failed", "alarm", "Strom weg")
        await until(lambda: len(push.attempts) == 3)
        await until(lambda: setup.notifier._queues[MessageChannel.WEBPUSH].empty())
    assert push.attempts == [["iPhone", "Mac"], ["Mac"], ["Mac"]]
    assert await setup.stored_events("notification_failed") == []


async def test_after_three_attempts_the_event_names_the_browser(setup: Setup) -> None:
    await with_browsers(setup, "iPhone", "Mac")
    setup.push = push = FakePush(Mac=["Apple meldet 503"] * 3)
    async with running(setup.notifier):
        await setup.events.emit("power_failed", "alarm", "Strom weg")
        await until(lambda: len(push.attempts) == 3)
        await asyncio.sleep(0.05)
    [event] = await setup.stored_events("notification_failed")
    assert event.message == (
        "Browser-Push: „Stromausfall“ nicht zugestellt, 3 Versuche: „Mac“: Apple meldet 503"
    )


async def test_a_browser_that_is_gone_leaves_the_list(setup: Setup) -> None:
    await with_browsers(setup, "iPhone", "Mac")
    setup.push = push = FakePush(iPhone=["gone"])
    async with running(setup.notifier):
        await setup.events.emit("power_failed", "alarm", "Strom weg")
        await until(lambda: len(push.attempts) == 1)
        await asyncio.sleep(0.05)
    assert push.attempts == [["iPhone", "Mac"]]  # the others have it: no second attempt
    channel = setup.store.load().webpush
    assert channel is not None and [device.name for device in channel.devices] == ["Mac"]
    [event] = await setup.stored_events("push_device_gone")
    assert event.severity == "warning" and "„iPhone“ nimmt keine Nachrichten" in event.message

    setup.push = FakePush(Mac=["gone"])
    with pytest.raises(SendError, match="„Mac“: abgemeldet und aus der Liste entfernt"):
        await setup.notifier.test(Channel.WEBPUSH)
    with pytest.raises(NotConfiguredError):
        await setup.notifier.test(Channel.WEBPUSH)


async def test_a_browser_that_is_gone_stays_if_the_file_cannot_be_written(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    await with_browsers(setup, "iPhone", "Mac")
    setup.push = FakePush(iPhone=["gone"])

    def full(channels: Channels) -> None:
        raise CredentialsError("Karte voll")

    monkeypatch.setattr(setup.store, "save", full)
    await setup.notifier.test(Channel.WEBPUSH)  # the Mac has it
    assert "Karte voll" in caplog.text
    channel = setup.notifier.channels.webpush
    assert channel is not None and len(channel.devices) == 2


# --- MQTT ----------------------------------------------------------------------------------


def events_on(fake: FakeBroker, topic: str) -> list[str]:
    """The events the broker got on ``topic``, without the notifier's own
    ``notifications_changed``: whether that one reaches a new connection depends on how
    fast paho's client is ready, so it may or may not be there."""
    return [kind for kind in fake.payloads(topic) if kind != CHANGED_KIND]


async def test_mqtt_follows_its_access_data(setup: Setup) -> None:
    fake = FakeBroker()
    await fake.start()
    notifier = setup.notifier
    try:
        async with running(notifier):
            assert notifier.mqtt_connected is None
            mqtt = MqttChannel(host="127.0.0.1", port=fake.port)
            await notifier.configure(Channel.MQTT, mqtt)
            await until(lambda: notifier.mqtt_connected is True)
            await setup.events.emit("power_failed", "alarm", "Strom weg")
            await fake.wait_for(lambda: events_on(fake, "schrank/status/event") == ["power_failed"])

            notifier.routing = notifier.routing.model_copy(update={"language": "en"})
            await setup.events.emit("service_stopped", "info", "ReifeOS beendet.")
            await fake.wait_for(
                lambda: any("ReifeOS stopped." in text for text in fake.payloads("schrank/event"))
            )

            await notifier.configure(Channel.MQTT, mqtt.model_copy(update={"topic": "reife"}))
            await fake.wait_for(lambda: bool(fake.payloads("reife/status/online")))
            await until(lambda: notifier.mqtt_connected is True)
            await setup.events.emit("switch_opened", "info")
            await fake.wait_for(lambda: events_on(fake, "reife/status/event") == ["switch_opened"])

            await notifier.configure(Channel.MQTT, None)
            assert notifier.mqtt_connected is None
            await fake.wait_for(lambda: fake.payloads("reife/status/online")[-1:] == ["0"])
    finally:
        await fake.stop()
    assert [c.client_id for c in fake.connected] == ["reifeos-schrank", "reifeos-schrank"]


def test_without_an_event_log_a_failure_is_only_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def scenario() -> None:
        sender = FakeSender(failures=3)
        notifier = Notifier(
            CredentialStore(tmp_path / "c.json"),
            Channels(email=EMAIL),
            ROUTING,
            senders=dict.fromkeys(MessageChannel, sender),
            retry_delays_s=(0.0, 0.0),
        )
        async with running(notifier):
            notifier.notify("sensor_failed", "alarm", "", None)
            await until(lambda: sender.calls == 3)
            await asyncio.sleep(0.02)

    with caplog.at_level(logging.WARNING):
        asyncio.run(scenario())
    assert "attempt 3 of 3" in caplog.text
