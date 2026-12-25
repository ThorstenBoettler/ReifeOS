# SPDX-License-Identifier: GPL-3.0-only
"""The events in English: every text the code writes has a translation, and it reads right."""

import ast
import functools
import itertools
import re
from collections import defaultdict
from collections.abc import Iterator
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest

import reifeos
from reifeos.api import permissions
from reifeos.control import describe
from reifeos.control.climate import Mode
from reifeos.notify.routing import EVENT_TITLES
from reifeos.restore import service as restore_service
from reifeos.translate import (
    _find,
    _phrases,
    event_text,
    find_event_text,
    find_phrase,
    phrase_text,
)
from reifeos.translate_en import EVENTS, PHRASES
from reifeos.update.watch import FINAL_EVENTS

SOURCE = Path(reifeos.__file__).parent

# --- what the English says -----------------------------------------------------------------

EXAMPLES = [
    ("service_started", "ReifeOS 0.12.0 gestartet.", "ReifeOS 0.12.0 started."),
    ("control_started", "Regelung gestartet (am Display).", "Control started (at the display)."),
    (
        "temperature_high",
        "Die Temperatur im Schrank hat die Obergrenze von 15,0 °C erreicht: 16,25 °C im Mittel "
        "der letzten 40 min.",
        "The temperature in the cabinet has reached the upper limit of 15.0 °C: 16.25 °C on "
        "average over the last 40 min.",
    ),
    (
        "sensor_failed",
        "SHT3x an 0x44 (I2C-Bus 3): Prüfsumme falsch (be ef 92), 3 Versuche",
        "SHT3x at 0x44 (I2C bus 3): wrong checksum (be ef 92), 3 attempts",
    ),
    (
        "sensor_failed",
        "MiThermometer A4:C1:38:80:0B:F3 (Bluetooth): Seit 30 min keine Daten (außer "
        "Reichweite, Batterie leer oder Bluetooth gestört). Bluetooth ist ausgeschaltet (sudo "
        "rfkill unblock bluetooth).",
        "MiThermometer A4:C1:38:80:0B:F3 (Bluetooth): No data for 30 min (out of range, battery "
        "empty or Bluetooth disturbed). Bluetooth is switched off (sudo rfkill unblock "
        "bluetooth).",
    ),
    (
        "sensor_failed",
        "Waage 1 (HX711, Daten GPIO 10, Takt GPIO 9): keine gültige Messung nach 40 Versuchen",
        "Scale 1 (HX711, data GPIO 10, clock GPIO 9): no valid measurement after 40 attempts",
    ),
    (
        "program_started",
        "Reifeprogramm „Salami für Oma“ gestartet: Phase 1 von 3 ab Stunde 5 (48 h). Neue "
        "Werte: Kühlen mit Befeuchtung (vorher Kühlen), 18,5 °C (vorher 12,0 °C), Umluft immer "
        "an (vorher ohne Timer), Abluft 5 min an, 55 min Pause (vorher aus)",
        "Curing program “Salami für Oma” started: phase 1 of 3 from hour 5 (48 h). New values: "
        "Cooling with humidifying (was Cooling), 18.5 °C (was 12.0 °C), Circulation always on "
        "(was without timer), Exhaust 5 min on, 55 min pause (was off)",
    ),
    (
        "settings_changed",
        "Im Browser geändert: 14,0 °C (vorher 12,0 °C); außerdem defrost eingerichtet, "
        "timers.light.on_s und 3 weitere. Auch in Phase 2 von „Salami“ gespeichert.",
        "Changed in the browser: 14.0 °C (was 12.0 °C); also defrost set up, timers.light.on_s "
        "and 3 more. Also saved in phase 2 of “Salami”.",
    ),
    (
        "settings_changed",
        "Mit reifeos settings gespeichert, ohne Änderung.",
        "Saved with reifeos settings, nothing changed.",
    ),
    (
        "backup_failed",
        "Automatisches Backup gescheitert: Das NAS antwortet nicht.",
        "Automatic backup failed: The NAS does not answer.",
    ),
    (
        "backup_finished",
        "Automatisches Backup ReifeOS-pi_2026-12-25-030000_auto.tar.gz gespeichert (12,3 MB), "
        "2 alte gelöscht.",
        "Automatic backup ReifeOS-pi_2026-12-25-030000_auto.tar.gz saved (12.3 MB), 2 old ones "
        "deleted.",
    ),
    (
        "notification_failed",
        "Browser-Push: „Stromausfall“ nicht zugestellt, 3 Versuche: „Mac“: Apple meldet 503: "
        "unbekannter Fehler; „Handy“: Google nicht erreichbar: keine Antwort binnen 20 s",
        "Browser push: “Power failure” not delivered, 3 attempts: “Mac”: Apple reports 503: "
        "unknown error; “Handy”: Google cannot be reached: no answer within 20 s",
    ),
    (
        "notification_failed",
        "E-Mail: „Temperatur zu hoch“ nicht zugestellt, 3 Versuche: unerwarteter Fehler "
        "(RuntimeError)",
        "Email: “Temperature too high” not delivered, 3 attempts: unexpected error (RuntimeError)",
    ),
    (
        "user_changed",
        "Benutzer „Anna“ heißt jetzt „Anne“, ist jetzt User (bisher Viewer), hat ein neues "
        "Passwort, geändert von „admin“",
        "User “Anna” is now called “Anne”, is now User (was Viewer), has a new password, changed "
        "by “admin”",
    ),
    (
        "clock_set",
        "Uhr auf 03.01.2027 09:05 gestellt (im Browser).",
        "Clock set to Jan 3, 2027, 09:05 (in the browser).",
    ),
    (
        "update_rolled_back",
        "Update auf 0.12.0 fehlgeschlagen: ReifeOS 0.12.0 antwortet nach 90 s nicht. ReifeOS "
        "0.11.1 läuft mit der Datenbank von vorher.",
        "Update to 0.12.0 failed: ReifeOS 0.12.0 does not answer after 90 s. ReifeOS 0.11.1 is "
        "running with the database from before.",
    ),
    (
        "restore_rolled_back",
        "Backup vom 24.12.2026 03:00 nicht eingespielt: ReifeOS 0.17.0 antwortet nach 90 s "
        "nicht. ReifeOS läuft wieder mit dem Stand von vorher.",
        "Backup from Dec 24, 2026, 03:00 not restored: ReifeOS 0.17.0 does not answer after 90 "
        "s. ReifeOS is running again with the data from before.",
    ),
    # texts of older versions, still in the databases
    (
        "password_set",
        "Passwort geändert (von 192.168.1.5), 2 andere Sitzung(en) beendet",
        "Password changed (from 192.168.1.5), 2 other session(s) ended",
    ),
]


@pytest.mark.parametrize(("kind", "german", "english"), EXAMPLES)
def test_events_read_in_english(kind: str, german: str, english: str) -> None:
    assert event_text(kind, german) == english


ERRORS = [
    ("Das WLAN-Passwort stimmt nicht.", "The WLAN password is wrong."),
    (
        "Das WLAN „Käse, 5 GHz“ ist nicht in Reichweite. Zurück auf „Zuhause“.",
        "The WLAN “Käse, 5 GHz” is out of range. Back on “Zuhause”.",
    ),
    (
        "climate.setpoint_humidity: Input should be less than or equal to 100; timers.light: "
        "Field required",
        "climate.setpoint_humidity: Input should be less than or equal to 100; timers.light: "
        "Field required",
    ),
    (
        "monitoring: Value error, temperature_low muss kleiner als temperature_high sein",
        "monitoring: temperature_low must be less than temperature_high",
    ),
    (
        "„Salami“ passt nicht zu den Einstellungen: Phase 2: setpoint_temperature: Input should "
        "be less than or equal to 25",
        "“Salami” does not fit the settings: Phase 2: setpoint_temperature: Input should be "
        "less than or equal to 25",
    ),
    (
        "Phase 4 gibt es nicht, „Salami“ hat 3 Phasen.",
        "There is no phase 4, “Salami” has 3 phases.",
    ),
    (
        "Die gespeicherten Einstellungen für das Abtauen sind ungültig: interval_min: Input "
        "should be a valid integer",
        "The stored settings for defrosting are not valid: interval_min: Input should be a "
        "valid integer",
    ),
    (
        "ReifeOS ist mit den neuen Komponenten nicht angelaufen: Kein HX711 gefunden. Die alten "
        "Komponenten gelten wieder.",
        "ReifeOS did not start with the new components: Kein HX711 gefunden. The old components "
        "are back.",
    ),
    ("E-Mail ist nicht eingerichtet.", "Email is not set up."),
    ("Der WLAN-Name fehlt oder ist kein Text.", "The WLAN name is missing or not a text."),
    ("Lade ReifeOS 0.15.0 (6,2 MB)", "Loading ReifeOS 0.15.0 (6.2 MB)"),
    (
        "Die ZIP-Datei ist kaputt (File is not a zip file). Nichts geändert.",
        "The ZIP file is broken (File is not a zip file). Nothing changed.",
    ),
]


@pytest.mark.parametrize(("german", "english"), ERRORS)
def test_errors_read_in_english(german: str, english: str) -> None:
    assert phrase_text(german) == english


def test_names_stay_as_they_are() -> None:
    """Names come from people: nothing in them is translated, whatever they contain."""
    name = "Kühlen, 1,5 kg {0} “x”; „y“ ist fertig"
    german = f"Timelapse „{name}“ gestartet, alle 2 Stunden ein Bild."
    assert event_text("timelapse_started", german) == (
        f"Timelapse “{name}” started, one picture every 2 hours."
    )


def test_what_nobody_translated_stays_german() -> None:
    assert event_text("task_crashed", "ValueError: kaputt") == "ValueError: kaputt"
    assert event_text("gibt_es_nicht", "Etwas ist passiert.") == "Etwas ist passiert."
    assert event_text("backup_failed", "Backup gescheitert: Neuer Grund.") == (
        "Backup failed: Neuer Grund."
    )
    assert event_text("sensor_recovered", "") == ""


@pytest.mark.parametrize("mode", Mode)
def test_changed_values_have_no_german_word_left(mode: Mode) -> None:
    fans: list[tuple[int, int]] = [(0, 60), (60, 0), (300, 3300), (45, 7200)]
    for on, off in fans:
        values: dict[str, Any] = {
            "mode": int(mode),
            "setpoint_temperature": 12.5,
            "setpoint_humidity": 80,
            "circulation.on_s": on,
            "circulation.off_s": off,
            "exhaust.on_s": off,
            "exhaust.off_s": on,
        }
        german = f"Am Display geändert: {describe.changes_text({}, values)}"
        english = event_text("settings_changed", german)
        words = set(re.findall(r"[^\W\d_]{2,}", english))
        assert words <= {
            *("Changed", "at", "the", "display", "was", "without", "timer", "and", "with"),
            *("Cooling", "Heating", "Automatic", "humidifying", "dehumidifying"),
            *("Circulation", "Exhaust", "always", "on", "off", "pause", "min"),
        }
        assert "12.5 °C" in english


def test_the_titles_of_messages_have_english() -> None:
    assert set(EVENT_TITLES.values()) <= PHRASES.keys()


# --- every text in the code ------------------------------------------------------------------

type Function = ast.FunctionDef | ast.AsyncFunctionDef

ANY = "1"
"""Stands for a value in a sample text: fits every placeholder that is no date."""
DATE = "24.12.2026 10:00"


class Module:
    """The texts one module can write, read from its source."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.tree = ast.parse((SOURCE / name).read_text(encoding="utf-8"))
        dotted = name.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
        self.namespace = vars(import_module(f"reifeos.{dotted}"))

    def functions(self) -> Iterator[Function]:
        for node in ast.walk(self.tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                yield node

    def calls(self) -> Iterator[tuple[Function, str, ast.Call]]:
        for function in self.functions():
            for node in ast.walk(function):
                if isinstance(node, ast.Call):
                    yield function, ast.unparse(node.func).rpartition(".")[2], node

    def value(self, node: ast.expr) -> object:
        """What a constant of the module is, e.g. ``FAILED_KIND``; ``None``: no constant."""
        try:
            return eval(ast.unparse(node), self.namespace)
        except (NameError, AttributeError):
            return None

    def samples(self, node: ast.expr, function: Function) -> list[str] | None:
        """The texts ``node`` can be, :data:`ANY` for values; ``None``: known only at runtime."""
        match node:
            case ast.Constant(value=str(text)):
                return [text]
            case ast.JoinedStr(values=parts):
                return self._joined([self.samples(p, function) or [ANY] for p in parts])
            case ast.FormattedValue(value=value):
                return self.samples(value, function)
            case ast.BinOp(left=left, op=ast.Add(), right=right):
                return self._joined([self.samples(p, function) or [ANY] for p in (left, right)])
            case ast.IfExp(body=body, orelse=other):
                return [t for p in (body, other) for t in self.samples(p, function) or [ANY]]
            case ast.Name(id=name):
                return self._assigned(name, function) or self._constant(node)
            case ast.Attribute():
                return self._constant(node)
            case ast.Call(func=ast.Attribute(value=template, attr="format")):
                return [re.sub(r"\{\w*\}", ANY, t) for t in self.samples(template, function) or []]
        return None

    @staticmethod
    def _joined(parts: list[list[str]]) -> list[str]:
        return ["".join(texts) for texts in itertools.product(*parts)]

    def _constant(self, node: ast.expr) -> list[str] | None:
        value = self.value(node)
        return [value] if isinstance(value, str) else None

    def _assigned(self, name: str, function: Function) -> list[str]:
        texts: list[str] = []
        added: list[str] = []
        for node in ast.walk(function):
            match node:
                case ast.Assign(targets=[ast.Name(id=target)], value=value) if target == name:
                    if name not in {n.id for n in ast.walk(value) if isinstance(n, ast.Name)}:
                        texts += self.samples(value, function) or []
                case ast.AugAssign(target=ast.Name(id=target), value=value) if target == name:
                    added += self.samples(value, function) or []
        return texts + [text + more for text in texts for more in added]


@functools.cache
def module(name: str) -> Module:
    return Module(name)


REPORTING: dict[str, dict[str, tuple[int | str, int]]] = {
    # function: position of the kind (or the kind itself) and of the text
    "": {"emit": (0, 2), "add_event": (1, 3), "ControlEvent": (0, 2)},
    "backup.py": {"BackupResult": ("backup_finished", 2)},
    "cabinet.py": {"_calibrated": ("calibration_changed", 1)},
    "control/monitoring.py": {"_event": (0, 2)},
    "notify/notifier.py": {"_changed": ("notifications_changed", 1)},
}
MODULES = sorted(
    str(path.relative_to(SOURCE))
    for path in SOURCE.rglob("*.py")
    if re.search(rf"\b(?:{'|'.join(REPORTING[''])})\(", path.read_text(encoding="utf-8"))
)
PASSED_ON = {
    # the text comes from elsewhere, where this test sees it too
    ("backup.py", "reason"),  # see REASONS
    ("backup.py", "result.message"),
    ("cabinet.py", "message"),
    ("control/monitoring.py", "message"),
    ("core/core.py", "event.message"),
    ("core/core.py", "reason"),  # from the sensors, see REASONS
    ("core/events.py", "message"),
    ("notify/notifier.py", "text"),
    ("restore/service.py", "status.message"),  # see test_the_results_of_a_job_have_english
    ("service.py", "setup.problem"),  # see REASONS
    ("update/watch.py", "status.message"),  # see test_the_results_of_a_job_have_english
}


def test_every_event_text_has_english() -> None:
    """A new or changed event text needs its English in reifeos/translate_en.py."""
    kinds: dict[tuple[str, str], set[str]] = defaultdict(set)
    texts: dict[tuple[str, str], set[str]] = defaultdict(set)
    passed_on = set()
    for name in MODULES:
        source, reporting = module(name), REPORTING[""] | REPORTING.get(name, {})
        for function, called, call in source.calls():
            if called not in reporting or function.name == called:
                continue
            kind_at, text_at = reporting[called]
            if len(call.args) <= text_at:  # an event without a text
                continue
            kind = source.value(call.args[kind_at]) if isinstance(kind_at, int) else kind_at
            samples = source.samples(call.args[text_at], function)
            if samples is None:
                passed_on.add((name, ast.unparse(call.args[text_at])))
                continue
            where = name, function.name
            kinds[where] |= {str(kind)} if kind is not None else EVENTS.keys()
            # one that begins with a space lacks its first part: the code reports nothing then
            texts[where].update(text for text in samples if re.match(r"\S.*[^\W\d_]{3}", text))

    missing = [
        (*where, text)
        for where, samples in texts.items()
        for text in sorted(samples)
        if not any(
            find_event_text(kind, sample)
            for kind in kinds[where]
            for sample in (text, text.replace(ANY, DATE))
        )
    ]
    assert missing == []
    assert passed_on <= PASSED_ON
    assert sum(map(len, texts.values())) > 80  # the search still finds the events


JOBS: dict[str, dict[Any, tuple[str, str]]] = {
    "update/job.py": {**FINAL_EVENTS},
    "restore/job.py": {**restore_service.FINAL_EVENTS},
}


@pytest.mark.parametrize("name", JOBS)
def test_the_results_of_a_job_have_english(name: str) -> None:
    job = module(name)
    checked = 0
    for function, called, call in job.calls():
        if called != "_status":
            continue
        kind = JOBS[name].get(job.value(call.args[0]))
        if kind is None:
            continue
        for sample in job.samples(call.args[1], function) or []:
            assert find_event_text(kind[0], sample) is not None, sample
            checked += 1
    assert checked >= 4


REASONS = {
    # what goes wrong and ends up in an event: the errors of a module, functions with texts
    "backup.py": {"BackupError", "BackupRunningError"},
    "control/program_runner.py": {"_fail"},
    "hardware/climate.py": {"SensorError", "ChecksumError", "SensorBusyError"},
    "hardware/hx711.py": {"SensorError", "Hx711Error"},
    "hardware/i2c.py": {"describe_error"},
    "hardware/mcp3204.py": {"SensorError"},
    "hardware/mithermometer.py": {
        *("SensorError", "PacketFormatError", "BluetoothError", "bluetooth_problem"),
    },
    "hardware/nextion.py": {"UploadFailedError"},
    "hardware/spi.py": {"describe_error"},
    "hardware/v4l2.py": {"CameraError", "CameraBusyError"},
    "helper/backup.py": {"HelperError", "_mount_reason"},
    "helper/base.py": {"MissingProgramError", "SlowProgramError"},
    "helper/client.py": {"HelperError", "HelperUnavailableError"},
    "helper/server.py": {"HelperError"},
    "helper/smb.py": {"HelperError", "reason"},
    "notify/credentials.py": {"CredentialsError"},
    "notify/send.py": {"SendError", "_reason", "_openwa_error"},
    "notify/webpush.py": {"SendError"},
    "restore/archive.py": {"RestoreError", "NoSpaceError"},
    "restore/job.py": {"UpdateError"},
    "restore/service.py": {"RestoreError", "RestoreBusyError", "NoSpaceError"},
    "restore/staged.py": {"RestoreError"},
    "restore/swap.py": {"RestoreError"},
    "timelapse.py": {"CameraError"},
    "update/bundle.py": {"BundleError"},
    "update/job.py": {"UpdateError"},
    "update/layout.py": {"LayoutError"},
    "update/releases.py": {"ReleaseError"},
    "update/system.py": {"UpdateError", "AlreadyRunningError"},
}
NOT_IN_EVENTS = {
    # building the update file, not installing it
    "1 ist nicht das ReifeOS-Paket für 1",
    "1/install.sh fehlt",
}


def reasons(name: str) -> Iterator[str]:
    source, wanted = module(name), REASONS[name]
    for function, called, call in source.calls():
        if called in wanted and call.args:
            text = call.args[1] if called == "_fail" else call.args[0]
            yield from source.samples(text, function) or []
    for function in source.functions():
        for node in ast.walk(function) if function.name in wanted else ():
            if isinstance(node, ast.Return) and node.value is not None:
                yield from source.samples(node.value, function) or []


@pytest.mark.parametrize("name", REASONS)
def test_every_reason_has_english(name: str) -> None:
    found = {text.strip() for text in reasons(name) if re.search(r"[^\W\d_]{3}", text)}
    german = found - NOT_IN_EVENTS
    assert german
    # the name of a sensor in front has a template of its own
    missing = [
        text
        for text in sorted(german)
        if _find(_phrases(), text) is None
        and _find(_phrases(), text.removeprefix(f"{ANY}: ")) is None
    ]
    assert missing == []


NOT_IN_THE_INTERFACE = re.compile(
    # on the command line, in the log or in a program only
    r"(?:.*cli|.*__main__|api/openapi|(?:control/)?piager_.*|db/(?!migrate|users_db).*"
    r"|hardware/(?:gpio|hx711|mcp3204|nextion|serial|simulator.*)|notify/webpush_crypto)\.py"
)
ERROR_MODULES = [
    name
    for name in sorted(str(path.relative_to(SOURCE)) for path in SOURCE.rglob("*.py"))
    if not NOT_IN_THE_INTERFACE.fullmatch(name)
]
NOT_SHOWN = {
    # the service or the control tool does not start, or a bug: a browser never gets these
    "api/settings.py": {"admin"},  # an argument, not a text
    "config.py": {"Konfigurationsdatei nicht gefunden: 1", "Ungültige Konfiguration (1):\n1"},
    "control/climate.py": {"empty parameter table"},
    "control/edit.py": {"Kein gültiges JSON: 1 (Zeichen 11)"},
    "control/program.py": {
        "every phase needs a duration: 1",
        "phase 1 is not in the program",
        "phase and hour are counted from 1",
    },
    "control/program_commands.py": {
        *("Es läuft schon „1“ (1).1", "Kein Reifeprogramm „1“. Vorhanden: 1"),
    },
    "db/migrate.py": {
        "Migration 1_1 failed: 1",
        "Migrations must be numbered 1..n without gaps, got 1",
    },
    "hardware/climate.py": {"unreachable"},
    "hardware/v4l2.py": {"unreachable"},
    "helper/protocol.py": {"message longer than 1 bytes", "not a JSON object"},
    "helper/server.py": {"request incomplete or too long", "too many file descriptors"},
    "qr.py": {"at most 1 bytes, not 1"},
    "service.py": {"core stopped unexpectedly"},
    "update/bundle.py": NOT_IN_EVENTS,
}


def errors(name: str) -> Iterator[str]:
    """What the module raises, and what it answers with an error status."""
    source = module(name)
    for function in source.functions():
        for node in ast.walk(function):
            match node:
                case ast.Call(func=ast.Name(id="problem" | "HTTPException"), args=[_, text, *_]):
                    pass
                case ast.Raise(exc=ast.Call(func=called, args=[text, *_])) if ast.unparse(
                    called
                ) not in ("problem", "HTTPException"):
                    pass
                case _:
                    continue
            yield from source.samples(text, function) or []


def test_every_error_has_english() -> None:
    """A new or changed error text needs its English in reifeos/translate_en.py."""
    texts = {
        (name, text.strip())
        for name in ERROR_MODULES
        for text in errors(name)
        if re.search(r"[^\W\d_]{3}", text) and text not in NOT_SHOWN.get(name, ())
    }
    missing = [where for where in sorted(texts) if find_phrase(where[1]) is None]
    assert missing == []
    assert len(texts) > 200  # the search still finds them


ANSWERS = {
    # texts for the interface that nothing raises: functions that return one, and calls with
    # the position of the text
    "control/program_commands.py": ({"_phrase", "_position"}, {}),
    "control/settings.py": ({"_load_optional"}, {"_load_optional": 4}),
    "db/users.py": ({"name_problem"}, {}),
    "helper/checks.py": (set(), {"_text": 1}),
    "helper/hardware.py": (set(), {"_record": 1}),
    "helper/network.py": ({"_nmcli_reason"}, {"_record": 3}),
    "helper/server.py": (set(), {"HelperError": 0}),
    "passwords.py": ({"problem"}, {}),
    "restore/job.py": (set(), {"_status": 1}),
    "restore/service.py": ({"impossible"}, {}),
    "update/job.py": (set(), {"_status": 1}),
    "update/watch.py": ({"self_update_problem"}, {}),
}


def answers(name: str) -> Iterator[str]:
    source = module(name)
    returning, called_with = ANSWERS[name]
    for function in source.functions():
        for node in ast.walk(function):
            match node:
                case ast.Return(value=ast.expr() as text) if function.name in returning:
                    pass
                case ast.Return(value=ast.Tuple(elts=[_, text])) if function.name in returning:
                    pass
                case _:
                    continue
            yield from source.samples(text, function) or []
    for function, called, call in source.calls():
        if called in called_with and len(call.args) > called_with[called]:
            yield from source.samples(call.args[called_with[called]], function) or []


@pytest.mark.parametrize("name", ANSWERS)
def test_every_answer_has_english(name: str) -> None:
    texts = {text for text in answers(name) if re.search(r"[^\W\d_]{3}", text)}
    assert texts
    finals = [kind for kind, _ in JOBS[name].values()] if name in JOBS else []
    missing = [
        text
        for text in sorted(texts)
        if find_phrase(text) is None and not any(find_event_text(kind, text) for kind in finals)
    ]
    assert missing == []


def test_the_refusals_of_a_role_have_english() -> None:
    assert set(permissions.REFUSED.values()) <= PHRASES.keys()


@pytest.mark.parametrize("texts", [*EVENTS.values(), PHRASES])
def test_the_english_uses_every_placeholder(texts: dict[str, str]) -> None:
    for german, english in texts.items():
        names = re.findall(r"\{(\w+)(?::\w)?\}", german)
        assert sorted(re.findall(r"\{(\w+)\}", english)) == sorted(names), german
