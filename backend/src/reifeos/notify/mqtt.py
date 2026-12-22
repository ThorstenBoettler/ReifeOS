# SPDX-License-Identifier: GPL-3.0-only
"""Values and events to an MQTT broker (step 3.4).

Origin: ``pi_ager_cl_mqtt.py`` of Pi-Ager (Tronje-the-Falconer/Pi-Ager, commit 9caf293,
GPL-3.0). The topics are the same, so what listens to Pi-Ager (ioBroker, Home
Assistant, Node-RED) keeps working: ``<prefix>/status/<value>`` with Pi-Ager's names,
the prefix being the host name of the Pi unless one is set, and ``<prefix>/status/event``
with the kind of every event. Pi-Ager connects anew for every round; here the connection
stays open and paho-mqtt reconnects by itself, in its own thread.

New in ReifeOS: ``<prefix>/event`` carries each event as JSON (kind, severity, German
text, data, time), and ``<prefix>/status/online`` says ``1`` while the service is
connected and ``0`` otherwise (kept by the broker, sent by it as last will).

paho-mqtt is loaded only when a broker is set up.
"""

import asyncio
import contextlib
import json
import logging
import ssl
import threading
import uuid
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Final

from reifeos.db._common import JsonValue
from reifeos.db.history import Severity
from reifeos.notify.channels import MqttChannel
from reifeos.notify.routing import Message
from reifeos.notify.send import SendError

if TYPE_CHECKING:
    import paho.mqtt.client as mqtt

    from reifeos.cabinet import Cabinet

logger = logging.getLogger(__name__)

KEEPALIVE_S: Final = 60
MAX_QUEUED: Final = 100
"""Events held while the broker is away, at most."""
ONLINE: Final = "status/online"
PROBE_WAIT_S: Final = 10.0
"""How long the test waits for the broker to answer, per step."""


def mqtt_values(cabinet: "Cabinet") -> dict[str, str]:
    """The values Pi-Ager sends, by its names (``current_values``), as text."""
    status = cabinet.core.status
    shown = cabinet.display_values()
    values = {"status_piager": "1" if status.running else "0"}
    if shown.temperature is not None and shown.humidity is not None:
        values["temperature_avg"] = str(shown.temperature)
        values["humidity_avg"] = str(shown.humidity)
        values["humidity_abs_avg"] = str(shown.humidity_abs)
    if shown.temperature_external is not None and shown.humidity_external is not None:
        values["sensor_extern_temperature"] = str(round(shown.temperature_external, 1))
        values["sensor_extern_humidity"] = str(round(shown.humidity_external, 1))
        values["sensor_extern_humidity_abs"] = str(shown.humidity_abs_external)
    for number, value in enumerate(status.meat, start=1):
        if value is not None:
            values[f"temperature_meat{number}"] = str(round(value, 1))
    relays = {str(relay): on for relay, on in status.relays.items()}
    for name, relay in PIAGER_RELAYS.items():
        values[name] = "1" if relays.get(relay) else "0"
    for number, weight in enumerate(status.weights, start=1):
        if weight is not None:
            values[f"scale{number}"] = str(round(weight))
    inputs = status.inputs
    if inputs is not None:
        values["pi_switch_state"] = "on" if inputs.switch_closed else "off"
        values["power_monitor_state"] = "powerfail" if inputs.power_failed else "powergood"
        values["UPS_battery_state"] = "low" if inputs.battery_low else "ok"
    return values


PIAGER_RELAYS: Final = {
    "status_heater": "heating",
    "status_cooling_compressor": "cooling",
    "status_humidifier": "humidifier",
    "status_exhaust_air": "exhaust_fan",
    "status_circulating_air": "circulation_fan",
    "status_uv": "uv",
    "status_light": "light",
    "status_dehumidifier": "dehumidifier",
}
"""Pi-Ager's topic per relay."""


def _new_client(config: MqttChannel, client_id: str) -> "mqtt.Client":
    import paho.mqtt.client as mqtt  # only with a broker set up
    from paho.mqtt.enums import CallbackAPIVersion

    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)
    if config.username:
        client.username_pw_set(config.username, config.password or None)
    if config.tls:
        client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
    client.max_queued_messages_set(MAX_QUEUED)
    client.reconnect_delay_set(1, 120)
    return client


def _refusal(reason: Any) -> str:
    name = str(reason)
    known = {
        "Bad user name or password": "Benutzername oder Passwort falsch",
        "Not authorized": "nicht berechtigt",
        "Server unavailable": "Broker nicht bereit",
        "Client identifier not valid": "Client-ID abgelehnt",
    }
    return known.get(name, name)


class MqttPublisher:
    """Keeps the connection to the broker and sends values and events."""

    def __init__(
        self,
        config: MqttChannel,
        host: str,
        values: Callable[[], Mapping[str, str]] | None = None,
    ) -> None:
        self.config = config
        self.prefix = config.topic or host
        self._values = values
        self._client_id = f"reifeos-{host}"
        self._client: mqtt.Client | None = None
        self._connected = threading.Event()
        self._problem: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake = asyncio.Event()
        """Set (from paho's thread) once connected: the values go out at once."""

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    async def run(self) -> None:
        """Connect and send the values every ``interval_s`` until cancelled."""
        config = self.config
        client = await asyncio.to_thread(_new_client, config, self._client_id)
        client.will_set(f"{self.prefix}/{ONLINE}", "0", qos=1, retain=True)
        client.on_connect = self._on_connect
        client.on_connect_fail = self._on_connect_fail
        client.on_disconnect = self._on_disconnect
        self._loop = asyncio.get_running_loop()
        client.connect_async(config.host, config.port, keepalive=KEEPALIVE_S)
        client.loop_start()
        self._client = client
        logger.info(
            "MQTT: connecting to %s:%d, topics %s/...", config.host, config.port, self.prefix
        )
        try:
            while True:
                self._wake.clear()
                if self.connected and self._values is not None:
                    self._publish_values(client, self._values())
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(config.interval_s):
                        await self._wake.wait()
        finally:
            self._client = None
            self._loop = None
            if self.connected:
                client.publish(f"{self.prefix}/{ONLINE}", "0", qos=0, retain=True)
            client.disconnect()
            await asyncio.to_thread(client.loop_stop)
            self._connected.clear()

    def _publish_values(self, client: "mqtt.Client", values: Mapping[str, str]) -> None:
        for name, value in values.items():
            client.publish(f"{self.prefix}/status/{name}", value, qos=0)

    def event(
        self,
        kind: str,
        severity: Severity,
        message: str,
        data: Mapping[str, JsonValue] | None,
        ts: float,
    ) -> None:
        """Send one event; held by paho while the broker is away (QoS 1)."""
        client = self._client
        if client is None:
            return
        details = {
            "kind": kind,
            "severity": severity,
            "message": message,
            "data": dict(data or {}),
            "time": ts,
        }
        client.publish(f"{self.prefix}/status/event", kind, qos=1)
        client.publish(f"{self.prefix}/event", json.dumps(details, ensure_ascii=False), qos=1)

    # paho calls these from its thread

    def _on_connect(
        self, client: "mqtt.Client", userdata: Any, flags: Any, reason: Any, properties: Any
    ) -> None:
        if reason.is_failure:
            self._report(f"der Broker lehnt ab: {_refusal(reason)}")
            return
        self._connected.set()
        client.publish(f"{self.prefix}/{ONLINE}", "1", qos=1, retain=True)
        loop = self._loop
        if loop is not None:
            with contextlib.suppress(RuntimeError):  # the loop is closing
                loop.call_soon_threadsafe(self._wake.set)
        if self._problem is not None:
            logger.info("MQTT: connected to %s again", self.config.host)
        else:
            logger.info("MQTT: connected to %s", self.config.host)
        self._problem = None

    def _on_connect_fail(self, client: "mqtt.Client", userdata: Any) -> None:
        self._report("Broker nicht erreichbar")

    def _on_disconnect(
        self, client: "mqtt.Client", userdata: Any, flags: Any, reason: Any, properties: Any
    ) -> None:
        was_connected = self.connected
        self._connected.clear()
        if was_connected and reason.is_failure:  # after a refusal paho calls this too
            self._report(f"Verbindung verloren ({reason})")

    def _report(self, problem: str) -> None:
        if problem != self._problem:
            logger.warning("MQTT %s: %s, paho tries again", self.config.host, problem)
        self._problem = problem


def probe(config: MqttChannel, host: str, message: Message) -> None:
    """Connect anew, send ``message`` to ``<prefix>/test`` and wait for the broker to
    confirm it (QoS 1); blocks, so call it in a thread."""
    client = _new_client(config, f"reifeos-{host}-test-{uuid.uuid4().hex[:6]}")
    answered = threading.Event()
    reasons: list[Any] = []

    def on_connect(
        client: "mqtt.Client", userdata: Any, flags: Any, reason: Any, properties: Any
    ) -> None:
        reasons.append(reason)
        answered.set()

    client.on_connect = on_connect
    try:
        client.connect(config.host, config.port, keepalive=KEEPALIVE_S)
    except ssl.SSLError as exc:
        raise SendError(f"Verschlüsselung zum Broker gescheitert: {exc.reason}") from None
    except OSError as exc:
        reason = exc.strerror or str(exc) or type(exc).__name__
        raise SendError(f"Broker nicht erreichbar: {reason}") from None
    client.loop_start()
    try:
        if not answered.wait(PROBE_WAIT_S):
            raise SendError(f"Der Broker antwortet nicht binnen {PROBE_WAIT_S:.0f} s")
        if reasons[0].is_failure:
            raise SendError(f"Der Broker lehnt die Verbindung ab: {_refusal(reasons[0])}")
        info = client.publish(f"{config.topic or host}/test", message.full_text, qos=1)
        try:
            info.wait_for_publish(PROBE_WAIT_S)
        except (ValueError, RuntimeError) as exc:
            raise SendError(f"Die Nachricht ging nicht hinaus: {exc}") from None
        if not info.is_published():
            raise SendError(f"Der Broker bestätigt die Nachricht nicht binnen {PROBE_WAIT_S:.0f} s")
    finally:
        client.disconnect()
        client.loop_stop()
