# SPDX-License-Identifier: GPL-3.0-only
"""Access data and test messages over the API (step 3.4)."""

import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from apitest import CabinetApi, open_api
from fakebrowser import APPLE, ORIGIN, FakeBrowser
from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import EventKind, NotificationSettings, SystemSettings
from reifeos.db import Database
from reifeos.logsetup import language
from reifeos.notify.channels import (
    MASK,
    Channels,
    MessageChannel,
    MqttChannel,
    PushDevice,
    WebPushChannel,
)
from reifeos.notify.credentials import CredentialStore
from reifeos.notify.notifier import Notifier
from reifeos.notify.routing import Message
from reifeos.notify.send import SendError
from reifeos.notify.webpush import PushResult

EMAIL = {
    "host": "smtp.example.org",
    "port": 465,
    "username": "schrank@example.org",
    "password": "geheim",
    "recipients": ["koch@example.org"],
}
OPENWA = {
    "url": "http://192.168.1.100:2785",
    "api_key": "wa-key",
    "session": "Reifeschrank",
    "chat_id": "+49 151 123-45678",
}


class Sender:
    def __init__(self) -> None:
        self.sent: list[tuple[Any, Message]] = []
        self.error: str | None = None

    async def __call__(self, config: Any, message: Message) -> None:
        if self.error:
            raise SendError(self.error)
        self.sent.append((config, message))


class Api:
    def __init__(self, api: CabinetApi, notifier: Notifier, senders: dict[MessageChannel, Sender]):
        self.api = api
        self.client = api.client
        self.notifier = notifier
        self.senders = senders
        self.probed: list[MqttChannel] = []
        self.pushed: list[tuple[Sequence[PushDevice], Message]] = []


@pytest.fixture
async def api(db: Database, tmp_path: Path) -> AsyncIterator[Api]:
    async with open_api(db) as cabinet_api:
        senders = {channel: Sender() for channel in MessageChannel}

        async def push(
            config: WebPushChannel, message: Message, devices: Sequence[PushDevice]
        ) -> PushResult:
            wrapper.pushed.append((devices, message))
            return PushResult(delivered={device.id for device in devices})

        notifier = Notifier(
            CredentialStore(tmp_path / "credentials.json"),
            Channels(),
            NotificationSettings(),
            events=cabinet_api.cabinet.core.events,
            host="schrank",
            senders=senders,
            push=push,
            probe_mqtt=lambda config, host, message: wrapper.probed.append(config),
        )
        cabinet_api.cabinet.notifier = notifier
        wrapper = Api(cabinet_api, notifier, senders)
        yield wrapper


async def test_nothing_set_up(api: Api) -> None:
    body = (await api.client.get("/api/notifications")).json()
    assert body["channels"] == dict.fromkeys(
        ["email", "pushover", "telegram", "openwa", "webpush", "mqtt"]
    )
    assert body["names"]["openwa"] == "WhatsApp (OpenWA)"
    assert body["events"]["power_failed"] == "Stromausfall"
    assert body["mqtt_connected"] is None


async def test_without_the_notifier_the_answer_is_503(db: Database) -> None:
    async with open_api(db) as cabinet_api:
        response = await cabinet_api.client.get("/api/notifications")
    assert response.status_code == 503
    assert response.json()["detail"] == "Die Benachrichtigungen laufen nicht."


async def test_set_up_change_and_remove_a_channel(api: Api, tmp_path: Path) -> None:
    response = await api.client.put("/api/notifications/email", json=EMAIL)
    assert response.status_code == 200, response.text
    assert response.json()["password"] == MASK
    assert response.json()["port"] == 465
    stored = json.loads((tmp_path / "credentials.json").read_text())
    assert stored["channels"]["email"]["password"] == "geheim"
    shown = (await api.client.get("/api/notifications")).json()["channels"]["email"]
    assert shown["password"] == MASK and "geheim" not in json.dumps(shown)

    # a form sends everything back, the secret as "***"
    response = await api.client.put(
        "/api/notifications/email", json=shown | {"recipients": ["neu@example.org"]}
    )
    assert response.status_code == 200, response.text
    config = api.notifier.channels.email
    assert config is not None
    assert (config.password, config.recipients) == ("geheim", ["neu@example.org"])

    response = await api.client.delete("/api/notifications/email")
    assert response.status_code == 204
    assert (await api.client.get("/api/notifications")).json()["channels"]["email"] is None
    assert "email" not in json.loads((tmp_path / "credentials.json").read_text())["channels"]
    events = await api.api.events("notifications_changed")
    assert [e.message for e in events] == [
        "E-Mail eingerichtet (im Browser).",
        "E-Mail geändert (im Browser).",
        "E-Mail entfernt (im Browser).",
    ]


async def test_invalid_access_data_change_nothing(api: Api) -> None:
    response = await api.client.put(
        "/api/notifications/pushover", json={"user_key": "u" * 30, "api_token": MASK}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "api_token: kein gespeicherter Wert vorhanden"
    response = await api.client.put(
        "/api/notifications/openwa", json=OPENWA | {"chat_id": "0151 1234567"}
    )
    assert response.status_code == 422
    assert "Ländervorwahl" in response.text
    response = await api.client.put("/api/notifications/fax", json={})
    assert response.status_code in (404, 405)
    assert api.notifier.channels == Channels()


async def test_whatsapp_through_openwa(api: Api) -> None:
    response = await api.client.put("/api/notifications/openwa", json=OPENWA)
    assert response.status_code == 200, response.text
    assert response.json() | {"api_key": "wa-key"} == OPENWA | {"group": False}
    assert response.json()["api_key"] == MASK
    response = await api.client.post("/api/notifications/openwa/test")
    assert response.status_code == 204, response.text
    [(config, message)] = api.senders[MessageChannel.OPENWA].sent
    assert config.chat == "4915112345678@c.us"
    assert message.subject == "ReifeOS schrank: Testnachricht"


async def test_test_message_answers(api: Api) -> None:
    response = await api.client.post("/api/notifications/telegram/test")
    assert response.status_code == 409
    assert response.json()["detail"] == "Telegram ist nicht eingerichtet."
    await api.client.put("/api/notifications/email", json=EMAIL)
    api.senders[MessageChannel.EMAIL].error = "Der Mailserver lehnt die Anmeldung ab"
    response = await api.client.post("/api/notifications/email/test")
    assert response.status_code == 502
    assert response.json()["detail"] == "Der Mailserver lehnt die Anmeldung ab"
    await api.client.put("/api/notifications/mqtt", json={"host": "192.168.1.5"})
    response = await api.client.post("/api/notifications/mqtt/test")
    assert response.status_code == 204
    assert api.probed == [MqttChannel(host="192.168.1.5")]
    response = await api.client.post("/api/notifications/fax/test")
    assert response.status_code == 422


async def test_browser_push_from_the_key_to_the_message(api: Api, tmp_path: Path) -> None:
    browser = FakeBrowser()
    body = browser.subscription() | {"name": browser.name, "origin": ORIGIN}
    response = await api.client.post("/api/notifications/webpush/devices", json=body)
    assert response.status_code == 409
    assert "keinen Schlüssel" in response.json()["detail"]
    key = (await api.client.post("/api/notifications/webpush/key")).json()["public_key"]
    assert len(key) == 87
    channels = (await api.client.get("/api/notifications")).json()["channels"]
    assert channels["webpush"] is None  # not set up until a browser is on the list

    response = await api.client.post("/api/notifications/webpush/devices", json=body)
    assert response.status_code == 201, response.text
    device = response.json()
    assert (device["name"], device["service"]) == ("iPhone (App)", "Apple")
    shown = (await api.client.get("/api/notifications")).json()["channels"]["webpush"]
    assert shown == {"devices": [device]}
    stored = json.loads((tmp_path / "credentials.json").read_text())["channels"]["webpush"]
    assert stored["public_key"] == key and stored["devices"][0]["endpoint"] == APPLE + "/abc"

    response = await api.client.post("/api/notifications/webpush/test")
    assert response.status_code == 204, response.text
    [(devices, message)] = api.pushed
    assert [d.id for d in devices] == [device["id"]]
    assert "auf diesem Gerät" in message.text

    new = browser.subscription("/neu")
    path = f"/api/notifications/webpush/devices/{device['id']}"
    response = await api.client.put(path, json=new)
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "iPhone (App)" and response.json()["id"] != device["id"]
    for method in ("PUT", "DELETE"):
        response = await api.client.request(method, path, json=new)
        assert (response.status_code, response.json()["detail"]) == (
            404,
            "Dieses Gerät ist nicht in der Liste.",
        )
    [now] = (await api.client.get("/api/notifications")).json()["channels"]["webpush"]["devices"]
    response = await api.client.delete(f"/api/notifications/webpush/devices/{now['id']}")
    assert response.status_code == 204
    assert (await api.client.get("/api/notifications")).json()["channels"]["webpush"] is None


async def test_browser_push_takes_only_whole_subscriptions(api: Api) -> None:
    await api.client.post("/api/notifications/webpush/key")
    good = FakeBrowser().subscription() | {"name": "iPhone", "origin": ORIGIN}
    for change in ({"endpoint": "http://10.0.0.1/x"}, {"auth": ""}, {"name": ""}, {"added": 1}):
        response = await api.client.post("/api/notifications/webpush/devices", json=good | change)
        assert response.status_code == 422, response.text
    response = await api.client.put("/api/notifications/webpush", json={})
    assert response.status_code in (404, 405)  # nothing to type in here


async def test_the_system_language_holds_for_messages_and_the_log(api: Api) -> None:
    assert (api.notifier.language, language()) == ("de", "de")
    response = await api.client.patch("/api/settings", json={"system": {"language": "en"}})
    assert response.status_code == 200, response.text
    assert response.json()["values"]["system"] == {"language": "en"}
    assert (api.notifier.language, language()) == ("en", "en")
    setup = await api.api.db.read(control_settings.load)
    assert setup.system == SystemSettings(language="en")
    response = await api.client.patch("/api/settings", json={"system": {"language": "fr"}})
    assert response.status_code == 422
    assert response.json()["detail"] == "Die Sprache „fr“ gibt es nicht."
    assert language() == "en"


async def test_which_events_go_where_is_a_setting(api: Api) -> None:
    await api.client.put("/api/notifications/email", json=EMAIL)
    response = await api.client.patch(
        "/api/settings", json={"notifications": {"events": {"power_failed": ["email"]}}}
    )
    assert response.status_code == 200, response.text
    assert response.json()["values"]["notifications"] == {"events": {"power_failed": ["email"]}}
    assert api.notifier.routing == NotificationSettings(
        events={EventKind.POWER_FAILED: [MessageChannel.EMAIL]}
    )
    setup = await api.api.db.read(control_settings.load)
    assert setup.notifications == api.notifier.routing
    response = await api.client.patch(
        "/api/settings", json={"notifications": {"events": {"power_failed": ["fax"]}}}
    )
    assert response.status_code == 422
    assert "notifications.events.power_failed" in response.json()["detail"]
