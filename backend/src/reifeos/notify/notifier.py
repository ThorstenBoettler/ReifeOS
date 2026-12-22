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
from collections.abc import Callable, Mapping, Sequence
from typing import Final

from reifeos.control.monitoring_settings import NotificationSettings
from reifeos.core.events import EventLog
from reifeos.db._common import JsonValue
from reifeos.db.history import Severity
from reifeos.notify.channels import (
    CHANNEL_NAMES,
    Channel,
    ChannelConfig,
    Channels,
    MessageChannel,
    MqttChannel,
)
from reifeos.notify.credentials import CredentialStore
from reifeos.notify.mqtt import MqttPublisher, probe
from reifeos.notify.routing import Message, message_for, probe_message
from reifeos.notify.send import SENDERS, Sender, SendError

logger = logging.getLogger(__name__)

RETRY_DELAYS_S: Final = (30.0, 300.0)
"""Waits before the second and the third attempt."""
QUEUE_SIZE: Final = 20
"""Messages waiting per channel at most; more are dropped (and logged)."""
FAILED_KIND: Final = "notification_failed"
CHANGED_KIND: Final = "notifications_changed"


class NotConfiguredError(Exception):
    """The channel has no access data; the message says so, in German."""


class Notifier:
    def __init__(
        self,
        store: CredentialStore,
        channels: Channels,
        routing: NotificationSettings,
        *,
        events: EventLog | None = None,
        host: str | None = None,
        values: Callable[[], Mapping[str, str]] | None = None,
        senders: Mapping[MessageChannel, Sender] = SENDERS,
        probe_mqtt: Callable[[MqttChannel, str, Message], None] = probe,
        retry_delays_s: Sequence[float] = RETRY_DELAYS_S,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.store = store
        self.channels = channels
        self.routing = routing
        self.events = events
        """Where ``notification_failed`` goes; set once the event log exists."""
        self.host = host or socket.gethostname()
        self._values = values
        self._senders = senders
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
        built: Message | None = None
        for channel in self.routing.channels_for(kind):
            if self.channels.get(Channel(channel)) is None:
                continue
            built = built or message_for(kind, severity, message, self.host, now)
            try:
                self._queues[channel].put_nowait(built)
            except asyncio.QueueFull:
                logger.warning("Too many messages waiting for %s, %s dropped", channel, kind)
        mqtt = self._mqtt
        if mqtt is not None:
            mqtt.event(kind, severity, message, data, now)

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
        for attempt in range(attempts):
            if attempt:
                await asyncio.sleep(self._retry_delays_s[attempt - 1])
            config = self.channels.get(Channel(channel))
            if config is None:
                logger.info("%s is no longer set up, %s not sent", channel, message.kind)
                return
            try:
                await self._senders[channel](config, message)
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
                f"{name}: „{message.title}“ nicht zugestellt, {attempts} Versuche: {reason}",
                {"channel": str(channel), "kind": message.kind, "reason": reason},
            )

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
        message = probe_message(self.host, self._clock())
        try:
            if isinstance(config, MqttChannel):
                await asyncio.to_thread(self._probe_mqtt, config, self.host, message)
            else:
                await self._senders[MessageChannel(channel)](config, message)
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
            new = self.channels.with_channel(channel, config)
            await asyncio.to_thread(self.store.save, new)
            self.channels = new
            if channel is Channel.MQTT:
                self._mqtt_changed.set()
        name = CHANNEL_NAMES[channel]
        if config is None:
            text = f"{name} entfernt" if before is not None else ""
        else:
            text = f"{name} geändert" if before is not None else f"{name} eingerichtet"
        if text and self.events is not None:
            where = " (im Browser)" if source == "api" else ""
            await self.events.emit(
                CHANGED_KIND, "info", f"{text}{where}.", {"channel": str(channel)}
            )
        return config
