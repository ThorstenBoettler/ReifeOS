# SPDX-License-Identifier: GPL-3.0-only
"""Which events reach people, Pi-Ager's choice taken over, how a message reads (step 3.4)."""

import shutil
import sqlite3
import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import EventKind, NotificationSettings
from reifeos.db import Database
from reifeos.db._common import JsonValue
from reifeos.notify.channels import Channel, MessageChannel
from reifeos.notify.routing import (
    EVENT_TITLES,
    MAX_TEXT,
    Message,
    message_for,
    probe_message,
)
from reifeos.piager_import import import_piager

SAMPLE = Path(__file__).parent / "data" / "pi-ager-9caf293.sqlite3"
EMAIL, PUSHOVER, TELEGRAM = MessageChannel.EMAIL, MessageChannel.PUSHOVER, MessageChannel.TELEGRAM


def row(name: str, email: int, pushover: int, telegram: int = 0, active: int = 1) -> JsonValue:
    return {
        "event": name,
        "e-mail": email,
        "pushover": pushover,
        "telegram": telegram,
        "alarm": " ",
        "event_text": "",
        "active": active,
    }


def exception(name: str, email: int, pushover: int, active: int = 1) -> JsonValue:
    return {
        "exception": name,
        "e-mail": email,
        "pushover": pushover,
        "telegram": 0,
        "alarm": " ",
        "raise_exception": 1,
        "active": active,
    }


def test_every_reportable_event_has_a_german_title() -> None:
    assert set(EVENT_TITLES) == {str(kind) for kind in EventKind}


def test_settings_drop_doubles_and_empty_lists() -> None:
    settings = NotificationSettings.model_validate(
        {"events": {"power_failed": ["email", "email", "openwa"], "switch_closed": []}}
    )
    assert settings.events == {EventKind.POWER_FAILED: [EMAIL, MessageChannel.OPENWA]}
    assert settings.channels_for("power_failed") == [EMAIL, MessageChannel.OPENWA]
    assert settings.channels_for("switch_closed") == []
    assert settings.channels_for("settings_changed") == []  # not reportable
    with pytest.raises(ValidationError):
        NotificationSettings.model_validate({"events": {"power_failed": ["mqtt"]}})
    with pytest.raises(ValidationError):
        NotificationSettings.model_validate({"events": {"kaffee_alle": ["email"]}})


def test_thorstens_choice_in_pi_ager() -> None:
    """As in the copy of his database (21.12.2026)."""
    values: dict[str, JsonValue] = {
        "piager.config_messenger_event": [
            row("Pi-Ager_started", 0, 0),
            row("ups_bat_low", 1, 1),
            row("ups_bat_ok", 0, 0, active=0),
            row("powerfail", 1, 1),
            row("switch_off", 0, 0),
            row("humidifier_failure", 1, 0),
            row("Mi_Sensor_failed", 0, 0),
            row("cooler_turned_on_failure", 1, 0, active=0),  # not active: not reported
        ],
        "piager.config_messenger_exception": [
            exception("unknown", 1, 1),
            exception("cx_i2c_bus_error", 1, 1),
            exception("OSError", 0, 0, active=0),
        ],
    }
    settings = control_settings.notifications_from_piager(values)
    assert settings == NotificationSettings(
        events={
            EventKind.UPS_BATTERY_LOW: [EMAIL, PUSHOVER],
            EventKind.POWER_FAILED: [EMAIL, PUSHOVER],
            EventKind.HUMIDIFIER_FAILURE: [EMAIL],
            EventKind.TASK_CRASHED: [EMAIL, PUSHOVER],
            EventKind.SENSOR_FAILED: [EMAIL, PUSHOVER],
            EventKind.SAFE_STATE_ENTERED: [EMAIL, PUSHOVER],
        }
    )


def test_pi_ager_message_events_and_telegram() -> None:
    values: dict[str, JsonValue] = {
        "piager.config_messenger_event": [
            row("Mi_Sensor_failed", 0, 0, telegram=1),
            row("Mi_Sensor_ok", 0, 0, telegram=1),
            row("GPIO_status_changed", 1, 1),  # no counterpart
        ]
    }
    settings = control_settings.notifications_from_piager(values)
    assert settings is not None
    assert settings.events == {
        EventKind.SENSOR_FAILED: [TELEGRAM],
        EventKind.SENSOR_RECOVERED: [TELEGRAM],
    }
    assert control_settings.notifications_from_piager({"piager.config": {}}) is None


async def test_import_takes_the_choice_over_but_no_access_data(
    db: Database, tmp_path: Path
) -> None:
    piager = tmp_path / "pi-ager.sqlite3"
    shutil.copy(SAMPLE, piager)
    with sqlite3.connect(piager) as conn:
        conn.execute(
            'UPDATE config_messenger_event SET "e-mail" = 1, active = 1 WHERE event = "powerfail"'
        )
        conn.execute("UPDATE config_messenger_exception SET pushover = 1 WHERE id = 1")
        conn.execute(
            "INSERT INTO config_pushover (user_key, api_token, active) VALUES ('u', 'geheim', 1)"
        )
    conn.close()
    report = await db.write(lambda c: import_piager(c, piager, history=False))
    assert "notifications" in report.settings
    assert any("config_pushover" in w and "„Benachrichtigungen“" in w for w in report.warnings)
    setup = await db.read(control_settings.load)
    assert setup.notifications == NotificationSettings(
        events={
            EventKind.POWER_FAILED: [EMAIL],
            EventKind.TASK_CRASHED: [PUSHOVER],
            EventKind.SENSOR_FAILED: [PUSHOVER],
            EventKind.SAFE_STATE_ENTERED: [PUSHOVER],
        }
    )
    stored = await db.read(lambda c: c.execute("SELECT value FROM settings").fetchall())
    assert not any("geheim" in str(value) for (value,) in stored)


def test_message_text() -> None:
    now = time.mktime((2026, 12, 22, 12, 30, 5, 0, 0, -1))
    message = message_for(
        "power_failed", "alarm", "Die Stromversorgung ist ausgefallen.", "reifeschrank", now
    )
    assert message.subject == "ReifeOS reifeschrank: Stromausfall"
    assert message.body == "Die Stromversorgung ist ausgefallen.\n22.12.2026 12:30:05"
    assert message.full_text == f"{message.subject}\n{message.body}"
    without_text = message_for("sensor_recovered", "info", "", "reifeschrank", now)
    assert without_text.body == "22.12.2026 12:30:05"
    assert message_for("whatever", "info", "x", "h", now).title == "whatever"
    long = message_for("task_crashed", "warning", "x" * 5000, "h", now)
    assert len(long.text) == MAX_TEXT and long.text.endswith("…")
    assert message.key != without_text.key  # each message its own key for the retries


def test_message_in_english() -> None:
    now = time.mktime((2026, 12, 22, 12, 30, 5, 0, 0, -1))
    message = message_for(
        "power_failed", "alarm", "Die Stromversorgung ist ausgefallen.", "reifeschrank", now, "en"
    )
    assert message.subject == "ReifeOS reifeschrank: Power failure"
    assert message.body == "The power supply has failed.\nDec 22, 2026, 12:30:05"
    # a text that nobody translated goes out as it is
    assert message_for("task_crashed", "warning", "Kaputt", "h", now, "en").text == "Kaputt"
    for channel, text in (
        (Channel.TELEGRAM, "If it arrives, the access data is right."),
        (Channel.WEBPUSH, "Browser push works on this device."),
    ):
        test = probe_message(channel, "reifeschrank", now, "en")
        assert test.subject == "ReifeOS reifeschrank: Test message"
        assert test.text == f"ReifeOS sent this message as a test. {text}"


def test_probe_message() -> None:
    message = probe_message(Channel.EMAIL, "reifeschrank")
    assert isinstance(message, Message)
    assert message.subject == "ReifeOS reifeschrank: Testnachricht"
    assert "zum Test" in message.body
