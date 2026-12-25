# SPDX-License-Identifier: GPL-3.0-only
"""How a message about an event reads, the same on every channel (step 3.4).

Which events become messages is a setting, ``notifications``
(:class:`~reifeos.control.monitoring_settings.NotificationSettings`). They are in the system
language (``system``): a message goes out on its own, no browser is there that could tell it.
"""

import time
import uuid
from dataclasses import dataclass, field
from typing import Final

from reifeos.control.monitoring_settings import EventKind
from reifeos.db.history import Severity
from reifeos.notify.channels import Channel
from reifeos.translate import Language, date_text, event_text, phrase_text

EVENT_TITLES: Final[dict[str, str]] = {
    EventKind.TEMPERATURE_LOW: "Temperatur zu niedrig",
    EventKind.TEMPERATURE_HIGH: "Temperatur zu hoch",
    EventKind.HUMIDIFIER_FAILURE: "Befeuchter ohne Wirkung",
    EventKind.UPS_BATTERY_LOW: "USV-Batterie schwach",
    EventKind.UPS_BATTERY_OK: "USV-Batterie wieder in Ordnung",
    EventKind.POWER_FAILED: "Stromausfall",
    EventKind.POWER_RESTORED: "Strom wieder da",
    EventKind.SWITCH_CLOSED: "Schalter geschlossen",
    EventKind.SWITCH_OPENED: "Schalter geöffnet",
    EventKind.DEFROST_STARTED: "Abtauen begonnen",
    EventKind.DEFROST_STOPPED: "Abtauen beendet",
    EventKind.COMPRESSOR_NOT_RUNNING: "Kompressor läuft nicht an",
    EventKind.COMPRESSOR_NOT_STOPPING: "Kompressor geht nicht aus",
    EventKind.SENSOR_FAILED: "Sensor ausgefallen",
    EventKind.SENSOR_RECOVERED: "Sensor wieder da",
    EventKind.SAFE_STATE_ENTERED: "Alles aus (sicherer Zustand)",
    EventKind.SAFE_STATE_LEFT: "Sicherer Zustand beendet",
    EventKind.PROGRAM_STARTED: "Reifeprogramm gestartet",
    EventKind.PROGRAM_PHASE: "Nächste Phase des Reifeprogramms",
    EventKind.PROGRAM_FINISHED: "Reifeprogramm beendet",
    EventKind.PROGRAM_STOPPED: "Reifeprogramm angehalten",
    EventKind.PROGRAM_FAILED: "Reifeprogramm abgebrochen",
    EventKind.CONTROL_STARTED: "Regelung gestartet",
    EventKind.CONTROL_STOPPED: "Regelung angehalten",
    EventKind.TASK_CRASHED: "Interner Fehler im Dienst",
    EventKind.BACKUP_FINISHED: "Backup gespeichert",
    EventKind.BACKUP_FAILED: "Backup gescheitert",
    EventKind.TIMELAPSE_FAILED: "Timelapse ohne neues Bild",
    EventKind.UPDATE_AVAILABLE: "Neue ReifeOS-Version",
    EventKind.UPDATE_FINISHED: "Update installiert",
    EventKind.UPDATE_FAILED: "Update fehlgeschlagen",
    EventKind.UPDATE_ROLLED_BACK: "Update zurückgenommen",
    EventKind.WEIGHT_GOAL_REACHED: "Zielgewicht erreicht",
}
"""The subject of a message per event, in German."""
TEST_KIND: Final = "test"
TEST_TITLE: Final = "Testnachricht"


# --- the message -------------------------------------------------------------------------

MAX_TEXT: Final = 1000
"""Characters of the event text in a message at most (Pushover takes 1024)."""


@dataclass(frozen=True, slots=True)
class Message:
    """What one event says to people, the same on every channel."""

    kind: str
    severity: Severity
    title: str
    text: str
    host: str
    time: float
    language: Language = "de"
    """What ``title`` and ``text`` are written in."""
    key: str = field(default_factory=lambda: uuid.uuid4().hex)
    """Stays the same on every retry, so a gateway can drop a duplicate."""

    @property
    def subject(self) -> str:
        return f"ReifeOS {self.host}: {self.title}"

    @property
    def body(self) -> str:
        """The text and when it happened, in the Pi's local time."""
        when = time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(self.time))
        if self.language == "en":
            when = date_text(when)
        text = self.text if self.text and self.text != self.title else ""
        return f"{text}\n{when}" if text else when

    @property
    def full_text(self) -> str:
        """Subject and body in one, for the chat channels."""
        return f"{self.subject}\n{self.body}"


def title_of(kind: str) -> str:
    """The subject of a message about an event ``kind``, in German."""
    return TEST_TITLE if kind == TEST_KIND else EVENT_TITLES.get(kind, kind)


def message_for(
    kind: str,
    severity: Severity,
    text: str,
    host: str,
    now: float | None = None,
    language: Language = "de",
) -> Message:
    """The message about an event with the German ``text``, in ``language``."""
    title = title_of(kind)
    if language == "en":
        title, text = phrase_text(title), event_text(kind, text)
    shortened = text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"
    when = time.time() if now is None else now
    return Message(kind, severity, title, shortened, host, when, language)


def probe_message(
    channel: Channel, host: str, now: float | None = None, language: Language = "de"
) -> Message:
    text = "Diese Nachricht hat ReifeOS zum Test geschickt. "
    if channel is Channel.WEBPUSH:  # nobody typed in anything
        text += "Browser-Push funktioniert auf diesem Gerät."
    else:
        text += "Wenn sie ankommt, stimmen die Zugangsdaten."
    return message_for(TEST_KIND, "info", text, host, now, language)
