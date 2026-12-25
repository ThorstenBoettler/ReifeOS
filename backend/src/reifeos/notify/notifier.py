# SPDX-License-Identifier: GPL-3.0-only
"""Reporting events to people and to the MQTT broker, in the running service (step 3.4).

The notifier listens to every event (:class:`~reifeos.core.events.EventLog`). An event
chosen for a channel (:class:`~reifeos.notify.routing.NotificationSettings`) becomes a
message in that channel's queue; each channel sends on its own, so a slow mail server
holds up neither the core nor the other channels. A message that does not get through
is tried again after 30 s and after 5 minutes; then the event ``notification_failed``
says so (in the journal, the event list and the browser). The broker gets every event
and the values every few seconds (:mod:`reifeos.notify.mqtt`).

Pi-Ager sends from the control loop and waits for each server; a failure there is only
logged, once.
"""

import asyncio
import logging
import socket
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Final

from reifeos.control.monitoring_settings import NotificationSettings
from reifeos.core.events import EventLog
from reifeos.db._common import JsonValue
from reifeos.db.history import Severity
from reifeos.notify import webpush
from reifeos.notify.channels import (
    CHANNEL_NAMES,
    MAX_DEVICES,
    Channel,
    ChannelConfig,
    Channels,
    MessageChannel,
    MqttChannel,
    PushDevice,
    PushSubscription,
    WebPushChannel,
)
from reifeos.notify.credentials import CredentialsError, CredentialStore
from reifeos.notify.mqtt import MqttPublisher, probe
from reifeos.notify.routing import Message, message_for, probe_message, title_of
from reifeos.notify.send import SENDERS, Sender, SendError
from reifeos.translate import Language, event_text

logger = logging.getLogger(__name__)

RETRY_DELAYS_S: Final = (30.0, 300.0)
"""Waits before the second and the third attempt."""
QUEUE_SIZE: Final = 20
"""Messages waiting per channel at most; more are dropped (and logged)."""
FAILED_KIND: Final = "notification_failed"
CHANGED_KIND: Final = "notifications_changed"
DEVICE_GONE_KIND: Final = "push_device_gone"

type Pusher = Callable[
    [WebPushChannel, Message, Sequence[PushDevice]], Awaitable[webpush.PushResult]
]


class NotConfiguredError(Exception):
    """The channel has no access data; the message says so, in German."""


class Notifier:
    def __init__(
        self,
        store: CredentialStore,
        channels: Channels,
        routing: NotificationSettings,
        *,
        language: Language = "de",
        events: EventLog | None = None,
        host: str | None = None,
        values: Callable[[], Mapping[str, str]] | None = None,
        senders: Mapping[MessageChannel, Sender] = SENDERS,
        push: Pusher = webpush.push,
        probe_mqtt: Callable[[MqttChannel, str, Message], None] = probe,
        retry_delays_s: Sequence[float] = RETRY_DELAYS_S,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.store = store
        self.channels = channels
        self.routing = routing
        self.language: Language = language
        """The system language, the same on every channel."""
        self.events = events
        """Where ``notification_failed`` goes; set once the event log exists."""
        self.host = host or socket.gethostname()
        self._values = values
        self._senders = senders
        self._push = push
        self._probe_mqtt = probe_mqtt
        self._retry_delays_s = tuple(retry_delays_s)
        self._clock = clock
        self._queues: dict[MessageChannel, asyncio.Queue[Message]] = {
            channel: asyncio.Queue(QUEUE_SIZE) for channel in MessageChannel
        }
        self._lock = asyncio.Lock()
        self._mqtt: MqttPublisher | None = None
        self._mqtt_changed = asyncio.Event()

    @property
    def mqtt_connected(self) -> bool | None:
        """``None`` without a broker set up."""
        if self.channels.mqtt is None:
            return None
        return self._mqtt is not None and self._mqtt.connected

    # --- events ------------------------------------------------------------------------

    def notify(
        self,
        kind: str,
        severity: Severity,
        message: str,
        data: Mapping[str, JsonValue] | None,
    ) -> None:
        """Queue the event for its channels and send it to the broker (a listener)."""
        now = self._clock()
        language = self.language
        built: Message | None = None
        for channel in self.routing.channels_for(kind):
            if self.channels.get(Channel(channel)) is None:
                continue
            built = built or message_for(kind, severity, message, self.host, now, language)
            try:
                self._queues[channel].put_nowait(built)
            except asyncio.QueueFull:
                logger.warning("Too many messages waiting for %s, %s dropped", channel, kind)
        mqtt = self._mqtt
        if mqtt is not None:
            text = event_text(kind, message) if language == "en" else message
            mqtt.event(kind, severity, text, data, now)

    async def run(self) -> None:
        """Send what the queues hold and keep the broker connected (a task of the core)."""
        async with asyncio.TaskGroup() as group:
            for channel in MessageChannel:
                group.create_task(self._work(channel), name=f"notify-{channel}")
            group.create_task(self._run_mqtt(), name="mqtt")

    async def _work(self, channel: MessageChannel) -> None:
        queue = self._queues[channel]
        while True:
            message = await queue.get()
            await self._deliver(channel, message)

    async def _deliver(self, channel: MessageChannel, message: Message) -> None:
        attempts = len(self._retry_delays_s) + 1
        reason = ""
        reached: set[str] = set()
        for attempt in range(attempts):
            if attempt:
                await asyncio.sleep(self._retry_delays_s[attempt - 1])
            config = self.channels.get(Channel(channel))
            if config is None:
                logger.info("%s is no longer set up, %s not sent", channel, message.kind)
                return
            try:
                await self._send(channel, config, message, reached)
            except SendError as exc:
                reason = str(exc)
            except Exception as exc:
                logger.exception("Sending %s on %s failed", message.kind, channel)
                reason = f"unerwarteter Fehler ({type(exc).__name__})"
            else:
                logger.info("Message %s sent on %s", message.kind, channel)
                return
            logger.warning(
                "Message %s not sent on %s (attempt %d of %d): %s",
                message.kind,
                channel,
                attempt + 1,
                attempts,
                reason,
            )
        if self.events is not None:
            name = CHANNEL_NAMES[Channel(channel)]
            await self.events.emit(
                FAILED_KIND,
                "warning",
                f"{name}: „{title_of(message.kind)}“ nicht zugestellt, {attempts} Versuche: "
                f"{reason}",
                {"channel": str(channel), "kind": message.kind, "reason": reason},
            )

    async def _send(
        self, channel: MessageChannel, config: ChannelConfig, message: Message, reached: set[str]
    ) -> None:
        """One attempt. ``reached`` keeps which browsers have the message already, so the
        next attempt leaves them alone."""
        if not isinstance(config, WebPushChannel):
            await self._senders[channel](config, message)
            return
        waiting = [device for device in config.devices if device.id not in reached]
        result = await self._push(config, message, waiting)
        reached |= result.delivered
        problems = [
            f"„{device.name}“: {result.problems[device.id]}"
            for device in waiting
            if device.id in result.problems
        ]
        gone = [device for device in waiting if device.id in result.gone]
        if gone:
            await self._forget(gone)
        if gone and not reached and not problems:
            names = ", ".join(f"„{device.name}“" for device in gone)
            problems = [f"{names}: abgemeldet und aus der Liste entfernt"]
        if problems:
            raise SendError("; ".join(problems))

    async def _run_mqtt(self) -> None:
        while True:
            self._mqtt_changed.clear()
            config = self.channels.mqtt
            if config is None:
                await self._mqtt_changed.wait()
                continue
            publisher = MqttPublisher(config, self.host, self._values)
            async with asyncio.TaskGroup() as group:
                task = group.create_task(publisher.run(), name="mqtt-publisher")
                self._mqtt = publisher
                try:
                    await self._mqtt_changed.wait()
                finally:
                    self._mqtt = None
                    task.cancel()

    # --- API -----------------------------------------------------------------------------

    async def test(self, channel: Channel) -> None:
        """Send a test message now, without retries; :class:`SendError` says why not."""
        config = self.channels.get(channel)
        if config is None:
            raise NotConfiguredError(f"{CHANNEL_NAMES[channel]} ist nicht eingerichtet.")
        message = probe_message(channel, self.host, self._clock(), self.language)
        try:
            if isinstance(config, MqttChannel):
                await asyncio.to_thread(self._probe_mqtt, config, self.host, message)
            else:
                await self._send(MessageChannel(channel), config, message, set())
        except SendError as exc:
            logger.warning("Test message not sent on %s: %s", channel, exc)
            raise
        logger.info("Test message sent on %s", channel)

    async def configure(
        self, channel: Channel, config: ChannelConfig | None, source: str = "api"
    ) -> ChannelConfig | None:
        """Store the access data of ``channel`` (``None``: remove them) and use them.

        A secret sent as :data:`~reifeos.notify.channels.MASK` keeps the stored one
        (:class:`ValueError` if there is none). Blocks only on the file, in a thread.
        """
        async with self._lock:
            before = self.channels.get(channel)
            if config is not None:
                config = config.keeping(before)
            await self._store(channel, config)
            if channel is Channel.MQTT:
                self._mqtt_changed.set()
        name = CHANNEL_NAMES[channel]
        if config is None:
            text = f"{name} entfernt" if before is not None else ""
        else:
            text = f"{name} geändert" if before is not None else f"{name} eingerichtet"
        if text:
            where = " (im Browser)" if source == "api" else ""
            await self._changed(channel, f"{text}{where}.")
        return config

    async def _store(self, channel: Channel, config: ChannelConfig | None) -> None:
        """Write the file and use it; only with ``_lock``."""
        new = self.channels.with_channel(channel, config)
        await asyncio.to_thread(self.store.save, new)
        self.channels = new

    async def _changed(self, channel: Channel, text: str) -> None:
        if self.events is not None:
            await self.events.emit(CHANGED_KIND, "info", text, {"channel": str(channel)})

    # --- the browsers that get messages (browser push) ------------------------------------

    async def push_key(self) -> str:
        """The public key a browser needs to ask for messages; the pair is made the first
        time. :class:`SendError` if that fails."""
        async with self._lock:
            config = self.channels.webpush
            if config is None:
                config = await webpush.new_channel()
                await self._store(Channel.WEBPUSH, config)
        return config.public_key

    async def add_device(self, device: PushDevice) -> PushDevice:
        """Put a browser on the list, or change its name if it is there already.
        :class:`ValueError` if the list is full or there is no key yet."""
        device = device.model_copy(update={"added": self._clock()})
        async with self._lock:
            config = self.channels.webpush
            if config is None:
                raise ValueError("Es gibt noch keinen Schlüssel für Browser-Push.")
            others = [other for other in config.devices if other.id != device.id]
            if len(others) >= MAX_DEVICES:
                raise ValueError(f"Mehr als {MAX_DEVICES} Geräte gehen nicht.")
            new = len(others) == len(config.devices)
            await self._store_devices(config, [*others, device])
        if new:
            await self._changed(Channel.WEBPUSH, f"Browser-Push: „{device.name}“ eingeschaltet.")
        return device

    async def renew_device(
        self, device_id: str, subscription: PushSubscription
    ) -> PushDevice | None:
        """The browser has a new subscription in place of ``device_id``; ``None`` if that
        one is not on the list (any more), then the new one is not wanted either."""
        async with self._lock:
            config = self.channels.webpush
            old = config.device(device_id) if config is not None else None
            if config is None or old is None:
                return None
            fresh = old.model_copy(update=subscription.model_dump())
            others = [d for d in config.devices if d.id not in (device_id, fresh.id)]
            await self._store_devices(config, [*others, fresh])
        logger.info("Browser push: %s has a new subscription", fresh.name)
        return fresh

    async def remove_device(self, device_id: str) -> bool:
        """Take a browser off the list; ``False`` if it is not on it."""
        async with self._lock:
            config = self.channels.webpush
            device = config.device(device_id) if config is not None else None
            if config is None or device is None:
                return False
            await self._store_devices(config, [d for d in config.devices if d.id != device_id])
        await self._changed(Channel.WEBPUSH, f"Browser-Push: „{device.name}“ ausgeschaltet.")
        return True

    async def _store_devices(self, config: WebPushChannel, devices: list[PushDevice]) -> None:
        await self._store(Channel.WEBPUSH, config.model_copy(update={"devices": devices}))

    async def _forget(self, gone: Sequence[PushDevice]) -> None:
        """Take the browsers off the list that no longer want messages, and say so: whoever
        waits for an alarm there should know."""
        ids = {device.id for device in gone}
        try:
            async with self._lock:
                config = self.channels.webpush
                if config is not None:
                    left = [device for device in config.devices if device.id not in ids]
                    await self._store_devices(config, left)
        except CredentialsError as exc:
            logger.warning("Browsers that are gone stay on the list: %s", exc)
            return
        for device in gone:
            logger.info("Browser push: %s no longer takes messages, removed", device.name)
            if self.events is not None:
                await self.events.emit(
                    DEVICE_GONE_KIND,
                    "warning",
                    f"Browser-Push: „{device.name}“ nimmt keine Nachrichten mehr an und ist aus "
                    "der Liste entfernt. Bei Bedarf dort neu einschalten.",
                    {"device": device.name},
                )
