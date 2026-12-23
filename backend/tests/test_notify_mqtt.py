# SPDX-License-Identifier: GPL-3.0-only
"""Values and events to an MQTT broker, Pi-Ager's topics, the test message (step 3.4)."""

import asyncio
import contextlib
import json
import logging
import socket
from collections.abc import AsyncIterator

import pytest

from apitest import open_api
from fakeservers import FakeBroker
from reifeos.db import Database
from reifeos.hardware import Relay
from reifeos.notify.channels import Channel, MqttChannel
from reifeos.notify.mqtt import MqttPublisher, mqtt_values, probe
from reifeos.notify.routing import probe_message
from reifeos.notify.send import SendError

VALUES = {"status_piager": "1", "temperature_avg": "12.3", "status_cooling_compressor": "0"}


@contextlib.asynccontextmanager
async def broker(users: dict[str, str] | None = None) -> AsyncIterator[FakeBroker]:
    fake = FakeBroker(users)
    await fake.start()
    try:
        yield fake
    finally:
        await fake.stop()


@contextlib.asynccontextmanager
async def running(publisher: MqttPublisher) -> AsyncIterator[MqttPublisher]:
    task = asyncio.create_task(publisher.run())
    try:
        yield publisher
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def config(port: int, **changes: object) -> MqttChannel:
    return MqttChannel.model_validate({"host": "127.0.0.1", "port": port} | changes)


async def test_values_with_pi_agers_topics_and_events() -> None:
    async with broker() as fake:
        publisher = MqttPublisher(config(fake.port), "schrank", values=lambda: VALUES)
        async with running(publisher):
            await fake.wait_for(lambda: "schrank/status/temperature_avg" in set(fake.topics()))
            assert publisher.connected
            publisher.event("power_failed", "alarm", "Strom weg", {"since": 3}, 1_800_000_000.0)
            await fake.wait_for(lambda: bool(fake.payloads("schrank/event")))
        [connected] = fake.connected
        assert connected.client_id == "reifeos-schrank"
        assert connected.will == ("schrank/status/online", "0")
        assert fake.payloads("schrank/status/status_piager")[0] == "1"
        assert fake.payloads("schrank/status/temperature_avg")[0] == "12.3"
        assert fake.payloads("schrank/status/event") == ["power_failed"]
        assert json.loads(fake.payloads("schrank/event")[0]) == {
            "kind": "power_failed",
            "severity": "alarm",
            "message": "Strom weg",
            "data": {"since": 3},
            "time": 1_800_000_000.0,
        }
        online = [m for m in fake.published if m.topic == "schrank/status/online"]
        assert [(m.payload, m.retain) for m in online] == [("1", True), ("0", True)]


async def test_own_prefix_and_login() -> None:
    async with broker({"reifeos": "pw"}) as fake:
        mqtt = config(fake.port, topic="keller/reife", username="reifeos", password="pw")
        async with running(MqttPublisher(mqtt, "schrank", values=lambda: VALUES)):
            await fake.wait_for(lambda: bool(fake.payloads("keller/reife/status/status_piager")))
        assert (fake.connected[0].username, fake.connected[0].password) == ("reifeos", "pw")


async def test_refused_login_is_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    async with broker({"reifeos": "pw"}) as fake:
        mqtt = config(fake.port, username="reifeos", password="falsch")
        publisher = MqttPublisher(mqtt, "schrank", values=lambda: VALUES)
        with caplog.at_level(logging.WARNING):
            async with running(publisher):
                await fake.wait_for(lambda: len(fake.connected) >= 2, within_s=10)
                assert not publisher.connected
    refusals = [r for r in caplog.records if "lehnt ab" in r.getMessage()]
    assert len(refusals) == 1
    assert "Benutzername oder Passwort falsch" in refusals[0].getMessage()
    assert not any(m.topic.endswith("status_piager") for m in fake.published)


async def test_an_unreachable_broker_is_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    publisher = MqttPublisher(config(port), "schrank", values=lambda: VALUES)
    with caplog.at_level(logging.WARNING):
        async with running(publisher):
            await asyncio.sleep(1.5)  # paho tries again after 1 s
    unreachable = [r for r in caplog.records if "nicht erreichbar" in r.getMessage()]
    assert len(unreachable) == 1


async def test_connects_again_after_the_broker_was_away() -> None:
    fake = FakeBroker()
    await fake.start()
    port = fake.port
    publisher = MqttPublisher(config(port), "schrank", values=lambda: VALUES)
    async with running(publisher):
        await fake.wait_for(lambda: publisher.connected)
        await fake.stop()
        await fake.wait_for(lambda: not publisher.connected)
        publisher.event("power_failed", "alarm", "", None, 1.0)  # held until it is back
        again = FakeBroker()
        await again.start(port)
        try:
            await again.wait_for(lambda: bool(again.payloads("schrank/status/event")), 10)
            await again.wait_for(lambda: bool(again.payloads("schrank/status/status_piager")))
        finally:
            await again.stop()


async def test_probe_waits_for_the_broker_to_confirm() -> None:
    message = probe_message(Channel.MQTT, "schrank")
    async with broker() as fake:
        await asyncio.to_thread(probe, config(fake.port), "schrank", message)
    [sent] = fake.published
    assert (sent.topic, sent.qos) == ("schrank/test", 1)
    assert sent.payload == message.full_text
    assert fake.connected[0].client_id.startswith("reifeos-schrank-test-")


async def test_probe_errors() -> None:
    message = probe_message(Channel.MQTT, "schrank")
    async with broker({"reifeos": "pw"}) as fake:
        wrong = config(fake.port, username="reifeos", password="falsch")
        with pytest.raises(SendError, match="lehnt die Verbindung ab: Benutzername oder Pass"):
            await asyncio.to_thread(probe, wrong, "schrank", message)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with pytest.raises(SendError, match="Broker nicht erreichbar"):
        await asyncio.to_thread(probe, config(port), "schrank", message)


async def test_the_values_of_the_cabinet(db: Database) -> None:
    async with open_api(db) as api:
        core = api.cabinet.core
        values = mqtt_values(api.cabinet)
        assert values["status_piager"] == "1"
        assert "temperature_avg" not in values  # nothing measured yet
        for _ in range(3):
            await core.measure_once()
        await core.control_once()
        values = mqtt_values(api.cabinet)
    status = core.status
    shown = api.cabinet.display_values()
    assert values["temperature_avg"] == str(shown.temperature)
    assert values["humidity_avg"] == str(shown.humidity)
    assert values["humidity_abs_avg"] == str(shown.humidity_abs)
    assert values["status_cooling_compressor"] == ("1" if status.relays[Relay.COOLING] else "0")
    assert values["status_circulating_air"] == (
        "1" if status.relays[Relay.CIRCULATION_FAN] else "0"
    )
    meat = [value for value in status.meat if value is not None]
    assert values["temperature_meat1"] == str(round(meat[0], 1))
    assert set(values) >= {
        "status_heater",
        "status_humidifier",
        "status_exhaust_air",
        "status_uv",
        "status_light",
        "status_dehumidifier",
        "scale1",
    }
    if status.inputs is not None:
        assert values["pi_switch_state"] in ("on", "off")
        assert values["power_monitor_state"] in ("powergood", "powerfail")
        assert values["UPS_battery_state"] in ("ok", "low")
