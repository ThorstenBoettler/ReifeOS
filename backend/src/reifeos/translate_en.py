# SPDX-License-Identifier: GPL-3.0-only
"""The English of the texts, see :mod:`reifeos.translate` for the placeholders.

A text that changes gets a new entry and the old one stays: events with it are still in the
databases (those are marked with the last version that wrote them). The first template that
fits counts, so a longer text stands before a shorter one that would swallow it.
"""

from typing import Final

EVENTS: Final[dict[str, dict[str, str]]] = {
    # --- the service -----------------------------------------------------------------------
    "service_started": {"ReifeOS {version} gestartet.": "ReifeOS {version} started."},
    "service_stopped": {"ReifeOS beendet.": "ReifeOS stopped."},
    "test": {
        "Diese Nachricht hat ReifeOS zum Test geschickt. Wenn sie ankommt, stimmen die "
        "Zugangsdaten.": (
            "ReifeOS sent this message as a test. If it arrives, the access data is right."
        ),
        "Diese Nachricht hat ReifeOS zum Test geschickt. Browser-Push funktioniert auf diesem "
        "Gerät.": "ReifeOS sent this message as a test. Browser push works on this device.",
    },
    "api_unavailable": {
        "Die API kann {address} nicht öffnen ({error}), neuer Versuch alle {seconds} s": (
            "The API cannot open {address} ({error}), trying again every {seconds} s"
        )
    },
    "credentials_unreadable": {
        "{problem:t}; keine Benachrichtigungen.": "{problem}; no notifications."
    },
    "sensor_failed": {"{reason:t}": "{reason}"},
    # --- control -----------------------------------------------------------------------------
    "control_inactive": {"{problem:t}": "{problem}"},
    "control_started": {"Regelung gestartet ({where:t}).": "Control started ({where})."},
    "control_stopped": {
        "Regelung angehalten ({where:t}): Relais aus, Licht-Taste und Schalter wirken weiter.": (
            "Control stopped ({where}): relays off, light button and switch still work."
        )
    },
    "settings_changed": {
        "{where:t} geändert: {changes:c}. Auch in Phase {phase} von „{program}“ gespeichert.": (
            "Changed {where}: {changes}. Also saved in phase {phase} of “{program}”."
        ),
        "{where:t} gespeichert, ohne Änderung. Auch in Phase {phase} von „{program}“ "
        "gespeichert.": (
            "Saved {where}, nothing changed. Also saved in phase {phase} of “{program}”."
        ),
        "{where:t} geändert: {changes:c}": "Changed {where}: {changes}",
        "{where:t} gespeichert, ohne Änderung.": "Saved {where}, nothing changed.",
    },
    "calibration_changed": {
        "Feuchte des {sensor:t}s korrigiert um {offset:n} % (vorher {previous:n} %)": (
            "Humidity of the {sensor} corrected by {offset} % (was {previous} %)"
        ),
        "Fühler {channel}: {type:t}": "Probe {channel}: {type}",
        "Waage {number} eingestellt: Referenzwert {reference:n}, Nullpunkt {offset:n} g": (
            "Scale {number} set: reference value {reference}, zero point {offset} g"
        ),
        "Waage {number} tariert": "Scale {number} tared",
        "Waage {number} mit {weight:n} g kalibriert: Referenzwert {reference:n}": (
            "Scale {number} calibrated with {weight} g: reference value {reference}"
        ),
    },
    "weight_goal_changed": {
        "Zielgewicht für Waage {number}: {target:n} g, {percent:n} % weniger als {start:n} g": (
            "Target weight for scale {number}: {target} g, {percent} % less than {start} g"
        ),
        "Kein Zielgewicht mehr für Waage {number}": "No target weight for scale {number} any more",
    },
    "weight_goal_reached": {
        "Das Stück an Waage {number} wiegt noch {grams:n} g, {percent:n} % weniger als am Anfang. "
        "Das Zielgewicht war {target:n} g.": (
            "The piece on scale {number} now weighs {grams} g, {percent} % less than at the "
            "start. The target weight was {target} g."
        ),
    },
    "defrost_started": {"Abtauen bis {until:n} °C": "Defrosting up to {until} °C"},
    "defrost_stopped": {
        "Abtauen beendet bei {temperature:n} °C": "Defrosting ended at {temperature} °C",
        "Abtauen beendet, die Regelung wurde angehalten": (
            "Defrosting ended, the control was stopped"
        ),
    },
    # --- monitoring --------------------------------------------------------------------------
    "temperature_low": {
        "Die Temperatur im Schrank hat die {limit:t} von {value:n} °C erreicht: {mean:n} °C im "
        "Mittel der letzten {minutes} min.": (
            "The temperature in the cabinet has reached the {limit} of {value} °C: {mean} °C on "
            "average over the last {minutes} min."
        )
    },
    "humidifier_failure": {
        "Die Feuchte bleibt seit {minutes} min mehr als {tolerance:n} % unter dem Sollwert von "
        "{setpoint:n} % ({mean:n} % im Mittel): vielleicht arbeitet der Befeuchter nicht.": (
            "The humidity has been more than {tolerance} % below the setpoint of {setpoint} % "
            "for {minutes} min ({mean} % on average): maybe the humidifier does not work."
        )
    },
    "compressor_not_running": {
        "Kühlung seit drei Durchläufen ein, aber nur {current:n} A: der Kompressor läuft nicht": (
            "Cooling on for three passes, but only {current} A: the compressor is not running"
        )
    },
    "compressor_not_stopping": {
        "Kühlung seit drei Durchläufen aus, aber {current:n} A: der Kompressor läuft weiter": (
            "Cooling off for three passes, but {current} A: the compressor keeps running"
        )
    },
    "ups_battery_low": {
        "Die USV meldet einen schwachen Akku.": "The UPS reports a low battery.",
        "Die USV meldet einen schwachen Akku. Der Raspberry Pi fährt herunter.": (
            "The UPS reports a low battery. The Raspberry Pi shuts down."
        ),
    },
    "ups_battery_ok": {
        "Der Akku der USV ist wieder in Ordnung.": "The battery of the UPS is fine again."
    },
    "power_failed": {"Die Stromversorgung ist ausgefallen.": "The power supply has failed."},
    "power_restored": {"Die Stromversorgung ist wieder da.": "The power supply is back."},
    "switch_closed": {"Der Schalter ist geschlossen.": "The switch is closed."},
    "switch_opened": {"Der Schalter ist offen.": "The switch is open."},
    # --- curing programs ----------------------------------------------------------------------
    "program_started": {
        "Reifeprogramm „{name}“ gestartet: Phase {phase} von {phases} ab Stunde {hour} "
        "({hours} h). {values:t}": (
            "Curing program “{name}” started: phase {phase} of {phases} from hour {hour} "
            "({hours} h). {values}"
        ),
        "Reifeprogramm „{name}“ gestartet: Phase {phase} von {phases} ({hours} h). {values:t}": (
            "Curing program “{name}” started: phase {phase} of {phases} ({hours} h). {values}"
        ),
    },
    "program_resumed": {
        "Reifeprogramm „{name}“ läuft weiter: Phase {phase} von {phases}, Stunde {hour} von "
        "{hours}. {values:t}": (
            "Curing program “{name}” continues: phase {phase} of {phases}, hour {hour} of "
            "{hours}. {values}"
        ),
        "Reifeprogramm „{name}“ läuft weiter: Phase {phase} von {phases}, Stunde {hour} von "
        "{hours}": (
            "Curing program “{name}” continues: phase {phase} of {phases}, hour {hour} of {hours}"
        ),
    },
    "program_changed": {
        "Reifeprogramm „{name}“ geändert, Phase {phase} von {phases} gilt sofort. {values:t}": (
            "Curing program “{name}” changed, phase {phase} of {phases} applies at once. {values}"
        )
    },
    "program_phase": {
        "Reifeprogramm „{name}“: Phase {phase} von {phases} ({hours} h). {values:t}": (
            "Curing program “{name}”: phase {phase} of {phases} ({hours} h). {values}"
        )
    },
    "program_finished": {
        "Reifeprogramm „{name}“ ist fertig. Es bleibt bei {values:c}.": (
            "Curing program “{name}” is finished. These values stay: {values}."
        )
    },
    "program_stopped": {
        "Reifeprogramm „{name}“ angehalten in Phase {phase} von {phases}, Stunde {hour}. Die "
        "Werte der Phase bleiben.": (
            "Curing program “{name}” stopped in phase {phase} of {phases}, hour {hour}. The "
            "values of the phase stay."
        )
    },
    "program_failed": {
        "Reifeprogramm „{name}“ kann nicht laufen: {problem:t}": (
            "Curing program “{name}” cannot run: {problem}"
        )
    },
    # --- backup, timelapse, display ----------------------------------------------------------
    "backup_started": {
        "Backup gestartet (im Browser).": "Backup started (in the browser).",
        "Automatisches Backup gestartet.": "Automatic backup started.",
    },
    "backup_finished": {
        "Automatisches Backup {file} gespeichert ({size:n}).": (
            "Automatic backup {file} saved ({size})."
        ),
        "Automatisches Backup {file} gespeichert ({size:n}), 1 altes gelöscht.": (
            "Automatic backup {file} saved ({size}), 1 old one deleted."
        ),
        "Automatisches Backup {file} gespeichert ({size:n}), {count} alte gelöscht.": (
            "Automatic backup {file} saved ({size}), {count} old ones deleted."
        ),
        "Backup {file} gespeichert ({size:n}).": "Backup {file} saved ({size}).",
        "Backup {file} gespeichert ({size:n}), 1 altes gelöscht.": (
            "Backup {file} saved ({size}), 1 old one deleted."
        ),
        "Backup {file} gespeichert ({size:n}), {count} alte gelöscht.": (
            "Backup {file} saved ({size}), {count} old ones deleted."
        ),
    },
    "backup_failed": {"{what:t} gescheitert: {reason:t}": "{what} failed: {reason}"},
    "timelapse_started": {
        "Timelapse „{name}“ gestartet, {interval:t} ein Bild.": (
            "Timelapse “{name}” started, one picture {interval}."
        )
    },
    "timelapse_stopped": {
        "Timelapse „{name}“ mit dem Reifeprogramm beendet: {count:t}.": (
            "Timelapse “{name}” ended with the curing program: {count}."
        ),
        "Timelapse „{name}“ beendet: {count:t}.": "Timelapse “{name}” ended: {count}.",
    },
    "timelapse_failed": {
        "Timelapse „{name}“: kein neues Bild. {reason:t}": (
            "Timelapse “{name}”: no new picture. {reason}"
        )
    },
    "display_firmware_started": {
        "Display-Firmware wird aufgespielt ({size:n}).": "Installing the display firmware ({size})."
    },
    "display_firmware_finished": {
        "Display-Firmware aufgespielt ({size:n}).": "Display firmware installed ({size}).",
        "Display-Firmware aufgespielt ({size:n}, Display meldet Firmware {version}).": (
            "Display firmware installed ({size}, the display reports firmware {version})."
        ),
    },
    "display_firmware_failed": {
        "Display-Firmware nicht aufgespielt: {reason:t}": (
            "Display firmware not installed: {reason}"
        )
    },
    # --- messages ----------------------------------------------------------------------------
    "notifications_changed": {
        "Browser-Push: „{device}“ eingeschaltet.": "Browser push: “{device}” switched on.",
        "Browser-Push: „{device}“ ausgeschaltet.": "Browser push: “{device}” switched off.",
        "{channel:t} eingerichtet{where:t}.": "{channel} set up{where}.",
        "{channel:t} geändert{where:t}.": "{channel} changed{where}.",
        "{channel:t} entfernt{where:t}.": "{channel} removed{where}.",
        "{channel:t} eingerichtet.": "{channel} set up.",
        "{channel:t} geändert.": "{channel} changed.",
        "{channel:t} entfernt.": "{channel} removed.",
    },
    "notification_failed": {
        "{channel:t}: „{title:t}“ nicht zugestellt, {attempts} Versuche: {reason:t}": (
            "{channel}: “{title}” not delivered, {attempts} attempts: {reason}"
        )
    },
    "push_device_gone": {
        "Browser-Push: „{device}“ nimmt keine Nachrichten mehr an und ist aus der Liste "
        "entfernt. Bei Bedarf dort neu einschalten.": (
            "Browser push: “{device}” no longer takes messages and was removed from the list. "
            "Switch it on there again if you need it."
        )
    },
    # --- users -------------------------------------------------------------------------------
    "password_set": {
        "Passwort beim ersten Start gesetzt (von {client})": (
            "Password set at the first start (from {client})"
        ),
        "Passwort von „{name}“ auf dem Pi gesetzt (reifeos password), {count} Sitzung(en) "
        "beendet": (
            "Password of “{name}” set on the Pi (reifeos password), {count} session(s) ended"
        ),
        "Passwort von „{name}“ auf dem Pi gesetzt (reifeos password)": (
            "Password of “{name}” set on the Pi (reifeos password)"
        ),
        "„{name}“ hat das eigene Passwort geändert (von {client}), {count} andere Sitzung(en) "
        "beendet": (
            "“{name}” changed their own password (from {client}), {count} other session(s) ended"
        ),
        "„{name}“ hat das eigene Passwort geändert (von {client})": (
            "“{name}” changed their own password (from {client})"
        ),
        # up to 0.5.0
        "Passwort auf dem Pi gesetzt (reifeos password), {count} Sitzung(en) beendet": (
            "Password set on the Pi (reifeos password), {count} session(s) ended"
        ),
        "Passwort auf dem Pi gesetzt (reifeos password)": (
            "Password set on the Pi (reifeos password)"
        ),
        "Passwort geändert (von {client}), {count} andere Sitzung(en) beendet": (
            "Password changed (from {client}), {count} other session(s) ended"
        ),
        "Passwort geändert (von {client})": "Password changed (from {client})",
    },
    "login_blocked": {
        "{failures} falsche Passwörter in Folge von {client}, Anmeldung für {seconds} s "
        "gesperrt": "{failures} wrong passwords in a row from {client}, login blocked for "
        "{seconds} s"
    },
    "user_added": {
        "Benutzer „{name}“ ({role}) angelegt von „{by}“": "User “{name}” ({role}) added by “{by}”"
    },
    "user_changed": {
        "Benutzer „{name}“ {what:t}, geändert von „{by}“": (
            "User “{name}” {what}, changed by “{by}”"
        )
    },
    "user_removed": {"Benutzer „{name}“ gelöscht von „{by}“": "User “{name}” deleted by “{by}”"},
    # --- system ------------------------------------------------------------------------------
    "network_changed": {
        "WLAN „{ssid}“ gewählt (im Browser).": "WLAN “{ssid}” chosen (in the browser).",
        "WLAN „{ssid}“ vergessen (im Browser).": "WLAN “{ssid}” forgotten (in the browser).",
        "Hotspot „{ssid}“ eingerichtet (im Browser).": (
            "Hotspot “{ssid}” set up (in the browser)."
        ),
        "Hotspot eingeschaltet (im Browser).": "Hotspot switched on (in the browser).",
        "Hotspot ausgeschaltet (im Browser).": "Hotspot switched off (in the browser).",
        "Kein Netz: Einrichtungs-Hotspot „{ssid}“ ohne Passwort gestartet, ReifeOS unter {url}.": (
            "No network: setup hotspot “{ssid}” started without a password, ReifeOS at {url}."
        ),
        "Seit {minutes} Minuten kein Netz: Hotspot „{ssid}“ gestartet, ReifeOS unter {url}.": (
            "No network for {minutes} minutes: hotspot “{ssid}” started, ReifeOS at {url}."
        ),
    },
    "hardware_changed": {
        "Verbaute Komponenten geändert (im Browser): {keys}. ReifeOS startet neu.": (
            "Installed components changed (in the browser): {keys}. ReifeOS restarts."
        ),
        # before 0.1.0
        "Teile im Schrank geändert (im Browser): {keys}. ReifeOS startet neu.": (
            "Installed components changed (in the browser): {keys}. ReifeOS restarts."
        ),
    },
    "demo_mode": {
        "Demo-Modus eingeschaltet (im Browser). ReifeOS startet neu.": (
            "Demo mode switched on (in the browser). ReifeOS restarts."
        ),
        "Auf echte Hardware umgeschaltet (im Browser). ReifeOS startet neu.": (
            "Switched to real hardware (in the browser). ReifeOS restarts."
        ),
        "Demo-Modus: ein simulierter Schrank mit eigenen Daten.": (
            "Demo mode: a simulated cabinet with data of its own."
        ),
        "Demo-Modus beendet, es gelten wieder die Daten von vorher.": (
            "Demo mode ended, the data from before apply again."
        ),
    },
    "clock_set": {
        "Uhr auf {time:d} gestellt (im Browser).": "Clock set to {time} (in the browser).",
        "Zeitzone {zone} eingestellt (im Browser).": "Time zone set to {zone} (in the browser).",
    },
    "language_changed": {
        "Sprache „{name}“ hochgeladen (im Browser): {translated} von {total} Texten übersetzt.": (
            "Language “{name}” uploaded (in the browser): {translated} of {total} texts translated."
        ),
        "Sprache „{name}“ gelöscht (im Browser).": "Language “{name}” deleted (in the browser).",
    },
    "system_reboot": {"Neustart des Pi (im Browser).": "Pi restarted (in the browser)."},
    "system_poweroff": {"Pi heruntergefahren (im Browser).": "Pi shut down (in the browser)."},
    # --- updates -----------------------------------------------------------------------------
    "update_available": {
        "ReifeOS {version} ist erschienen (läuft: {current}).": (
            "ReifeOS {version} is out (running: {current})."
        )
    },
    "update_started": {
        "Update von {old} auf {new} gestartet (im Browser).": (
            "Update from {old} to {new} started (in the browser)."
        )
    },
    "update_finished": {
        "ReifeOS {new} läuft (vorher {old}).": "ReifeOS {new} is running (was {old})."
    },
    "update_failed": {
        "Update auf {new} fehlgeschlagen ({reason:t}), und der Weg zurück auf {old} hat nicht "
        "ganz geklappt: {problems}. Bitte nachsehen: journalctl -u reifeos-update": (
            "Update to {new} failed ({reason}), and the way back to {old} did not work "
            "completely: {problems}. Please check: journalctl -u reifeos-update"
        ),
        "Update auf {new} fehlgeschlagen: {reason:t}. ReifeOS {old} läuft weiter.": (
            "Update to {new} failed: {reason}. ReifeOS {old} keeps running."
        ),
        "Update fehlgeschlagen: {reason:t}. ReifeOS {old} läuft weiter.": (
            "Update failed: {reason}. ReifeOS {old} keeps running."
        ),
    },
    "update_rolled_back": {
        "Update auf {new} fehlgeschlagen: {reason:t}. ReifeOS {old} läuft mit der Datenbank von "
        "vorher.": (
            "Update to {new} failed: {reason}. ReifeOS {old} is running with the database from "
            "before."
        ),
        "Update auf {new} fehlgeschlagen: {reason:t}. ReifeOS {old} läuft wieder.": (
            "Update to {new} failed: {reason}. ReifeOS {old} is running again."
        ),
    },
    # --- restoring a backup ------------------------------------------------------------------
    "restore_started": {
        "{backup:t} wird eingespielt (im Browser gestartet).": (
            "{backup} is being restored (started in the browser)."
        )
    },
    "restore_finished": {"{backup:t} eingespielt.": "{backup} restored."},
    "restore_failed": {
        "{backup:t} nicht eingespielt ({reason:t}), und der Weg zurück hat nicht ganz geklappt: "
        "{problems}. Bitte nachsehen: journalctl -u reifeos-restore": (
            "{backup} not restored ({reason}), and the way back did not work completely: "
            "{problems}. Please check: journalctl -u reifeos-restore"
        ),
        "{backup:t} nicht eingespielt: {reason:t}. ReifeOS läuft weiter wie bisher.": (
            "{backup} not restored: {reason}. ReifeOS keeps running as before."
        ),
    },
    "restore_rolled_back": {
        "{backup:t} nicht eingespielt: {reason:t}. ReifeOS läuft wieder mit dem Stand von "
        "vorher.": (
            "{backup} not restored: {reason}. ReifeOS is running again with the data from before."
        )
    },
}
EVENTS["temperature_high"] = EVENTS["temperature_low"]

PHRASES: Final[dict[str, str]] = {
    # --- who, where, what --------------------------------------------------------------------
    "am Display": "at the display",
    "Am Display": "at the display",
    "im Browser": "in the browser",
    "Im Browser": "in the browser",
    " (im Browser)": " (in the browser)",
    "beim Start": "at the start",
    "mit reifeos control": "with reifeos control",
    "Mit reifeos settings": "with reifeos settings",
    "Untergrenze": "lower limit",
    "Obergrenze": "upper limit",
    "Klimasensor": "climate sensor",
    "Außensensor": "outside sensor",
    "Fleischfühler": "meat probes",
    "Waage 1": "scale 1",
    "Waage 2": "scale 2",
    "Stromsensor": "current sensor",
    "Schalter und USV": "switch and UPS",
    "kein Fühler": "no probe",
    "Automatisches Backup": "Automatic backup",
    "E-Mail": "Email",
    "Browser-Push": "Browser push",
    "jede Minute": "every minute",
    "alle {minutes} Minuten": "every {minutes} minutes",
    "jede Stunde": "every hour",
    "alle {hours} Stunden": "every {hours} hours",
    "kein Bild": "no picture",
    "1 Bild": "1 picture",
    "{count} Bilder": "{count} pictures",
    "heißt jetzt „{name}“, {more:t}": "is now called “{name}”, {more}",
    "heißt jetzt „{name}“": "is now called “{name}”",
    "ist jetzt {role} (bisher {before}), {more:t}": "is now {role} (was {before}), {more}",
    "ist jetzt {role} (bisher {before})": "is now {role} (was {before})",
    "hat ein neues Passwort": "has a new password",
    # --- titles of the messages (reifeos.notify.routing) -------------------------------------
    "Temperatur zu niedrig": "Temperature too low",
    "Temperatur zu hoch": "Temperature too high",
    "Befeuchter ohne Wirkung": "Humidifier without effect",
    "USV-Batterie schwach": "UPS battery low",
    "USV-Batterie wieder in Ordnung": "UPS battery fine again",
    "Stromausfall": "Power failure",
    "Strom wieder da": "Power back",
    "Schalter geschlossen": "Switch closed",
    "Schalter geöffnet": "Switch opened",
    "Abtauen begonnen": "Defrosting started",
    "Abtauen beendet": "Defrosting ended",
    "Kompressor läuft nicht an": "Compressor does not start",
    "Kompressor geht nicht aus": "Compressor does not stop",
    "Sensor ausgefallen": "Sensor failed",
    "Sensor wieder da": "Sensor back",
    "Alles aus (sicherer Zustand)": "All off (safe state)",
    "Sicherer Zustand beendet": "Safe state ended",
    "Reifeprogramm gestartet": "Curing program started",
    "Nächste Phase des Reifeprogramms": "Next phase of the curing program",
    "Reifeprogramm beendet": "Curing program finished",
    "Reifeprogramm angehalten": "Curing program stopped",
    "Reifeprogramm abgebrochen": "Curing program aborted",
    "Regelung gestartet": "Control started",
    "Regelung angehalten": "Control stopped",
    "Interner Fehler im Dienst": "Internal error in the service",
    "Zielgewicht erreicht": "Target weight reached",
    "Backup gespeichert": "Backup saved",
    "Backup gescheitert": "Backup failed",
    "Timelapse ohne neues Bild": "Timelapse without a new picture",
    "Neue ReifeOS-Version": "New ReifeOS version",
    "Update installiert": "Update installed",
    "Update fehlgeschlagen": "Update failed",
    "Update zurückgenommen": "Update rolled back",
    "Testnachricht": "Test message",
    # --- curing programs and settings ---------------------------------------------------------
    "Neue Werte: {changes:c}": "New values: {changes}",
    "Die Werte bleiben gleich.": "The values stay the same.",
    "Ihre Werte lassen sich nicht übernehmen, es bleibt bei den alten: {problem:t}": (
        "Its values cannot be used, the old ones stay: {problem}"
    ),
    "die Phasen sind ungültig ({error})": "the phases are not valid ({error})",
    "es gibt keine Regelungseinstellungen": "there are no control settings",
    "Es gibt noch keine Regelungseinstellungen. Pi-Ager-Datenbank importieren (reifeos "
    "import-piager) oder über die API einstellen (PATCH /api/settings).": (
        "There are no control settings yet. Import a Pi-Ager database (reifeos import-piager) "
        "or set them through the API (PATCH /api/settings)."
    ),
    "Die gespeicherten Regelungseinstellungen sind ungültig: {error}": (
        "The stored control settings are not valid: {error}"
    ),
    "Die Pi-Ager-Einstellungen lassen sich nicht übernehmen: {problem:t}": (
        "The Pi-Ager settings cannot be used: {problem}"
    ),
    "Keine Pi-Ager-Einstellungen (piager.config) vorhanden.": (
        "There are no Pi-Ager settings (piager.config)."
    ),
    "Zeile ohne Zahlen in der Tabelle: {row}": "Row without numbers in the table: {row}",
    # --- climate sensors ---------------------------------------------------------------------
    "I2C-Bus {bus} fehlt ({path}). Steht in /boot/firmware/config.txt die Zeile {line}?": (
        "I2C bus {bus} is missing ({path}). Does /boot/firmware/config.txt have the line {line}?"
    ),
    "SPI-Bus {bus} fehlt ({path}). Steht in /boot/firmware/config.txt die Zeile {line}?": (
        "SPI bus {bus} is missing ({path}). Does /boot/firmware/config.txt have the line {line}?"
    ),
    "Kein Zugriff auf {path}. Der Benutzer muss in der Gruppe {group} sein.": (
        "No access to {path}. The user must be in the group {group}."
    ),
    "{sensor} an {address} (I2C-Bus {bus}) antwortet nicht. Kabel und Adresse prüfen.": (
        "{sensor} at {address} (I2C bus {bus}) does not answer. Check cable and address."
    ),
    "{sensor} an {address} (I2C-Bus {bus}): {reason:t}": (
        "{sensor} at {address} (I2C bus {bus}): {reason}"
    ),
    "Die Adresse ist von einem Kerneltreiber belegt.": "A kernel driver occupies the address.",
    "Zeitüberschreitung auf dem I2C-Bus.": "Timeout on the I2C bus.",
    "Die vorige Messung hängt noch.": "The previous measurement still hangs.",
    "Der I2C-Bus ist belegt.": "The I2C bus is busy.",
    "{problem:t}, {attempts} Versuche": "{problem}, {attempts} attempts",
    "Prüfsumme falsch ({data})": "wrong checksum ({data})",
    "Prüfsumme des Statusregisters falsch ({data})": (
        "wrong checksum of the status register ({data})"
    ),
    "Messung noch nicht fertig": "measurement not finished yet",
    "liefert nur Nullen": "delivers only zeros",
    "meldet nach dem Neustart einen Fehler im Statusregister": (
        "reports an error in the status register after the restart"
    ),
    "lässt sich nicht initialisieren": "cannot be initialized",
    # --- MiThermometer -----------------------------------------------------------------------
    "MiThermometer {address} (Bluetooth): {reason:t}": (
        "MiThermometer {address} (Bluetooth): {reason}"
    ),
    "Noch keine Daten empfangen.": "No data received yet.",
    "Noch keine Daten empfangen. {problem:t}": "No data received yet. {problem}",
    "Seit {time} keine Daten (außer Reichweite, Batterie leer oder Bluetooth gestört).": (
        "No data for {time} (out of range, battery empty or Bluetooth disturbed)."
    ),
    "Seit {time} keine Daten (außer Reichweite, Batterie leer oder Bluetooth gestört). "
    "{problem:t}": (
        "No data for {time} (out of range, battery empty or Bluetooth disturbed). {problem}"
    ),
    "Das MiThermometer sendet nicht im Format „Custom“. {hint:t}": (
        "The MiThermometer does not send in the format “Custom”. {hint}"
    ),
    "Das MiThermometer sendet im Format „atc1441“. {hint:t}": (
        "The MiThermometer sends in the format “atc1441”. {hint}"
    ),
    "Das MiThermometer sendet ein unbekanntes Format ({size} Byte). {hint:t}": (
        "The MiThermometer sends an unknown format ({size} bytes). {hint}"
    ),
    "In der Firmware des MiThermometers (Telink Flasher, Advertising type) bitte „Custom“ "
    "einstellen, wie für Pi-Ager.": (
        "Please choose “Custom” in the firmware of the MiThermometer (Telink Flasher, "
        "Advertising type), as for Pi-Ager."
    ),
    "Der Bluetooth-Dienst läuft nicht (sudo systemctl enable --now bluetooth).": (
        "The Bluetooth service is not running (sudo systemctl enable --now bluetooth)."
    ),
    "Kein Zugriff auf den Bluetooth-Dienst. Der Benutzer braucht die Gruppe bluetooth (für den "
    "Dienst trägt deploy/install.sh sie ein).": (
        "No access to the Bluetooth service. The user needs the group bluetooth (for the "
        "service deploy/install.sh adds it)."
    ),
    "Bluetooth ist ausgeschaltet (sudo rfkill unblock bluetooth).": (
        "Bluetooth is switched off (sudo rfkill unblock bluetooth)."
    ),
    "Kein Bluetooth-Adapter gefunden (bluetoothctl list). In /boot/firmware/config.txt darf "
    "dtoverlay=disable-bt nicht stehen.": (
        "No Bluetooth adapter found (bluetoothctl list). /boot/firmware/config.txt must not "
        "have dtoverlay=disable-bt."
    ),
    "Kein Zugriff auf Bluetooth: {error}": "No access to Bluetooth: {error}",
    "Der Bluetooth-Dienst antwortet nicht.": "The Bluetooth service does not answer.",
    "Der Systembus (D-Bus) ist nicht erreichbar: {error}": (
        "The system bus (D-Bus) cannot be reached: {error}"
    ),
    "Bluetooth-Fehler: {error}": "Bluetooth error: {error}",
    "Das Paket bleak fehlt, Bluetooth geht nur auf dem Raspberry Pi (Linux).": (
        "The package bleak is missing, Bluetooth only works on the Raspberry Pi (Linux)."
    ),
    # --- meat probes, current sensor, scales ---------------------------------------------------
    "Fleischfühler: {reason:t}": "Meat probes: {reason}",
    "Stromsensor {name} an Kanal {channel}: Messwert außerhalb des Bereichs, ist er "
    "angeschlossen?": (
        "Current sensor {name} on channel {channel}: value out of range, is it connected?"
    ),
    "Stromsensor {name}: {reason:t}": "Current sensor {name}: {reason}",
    "Der Wandler (MCP3204) ist belegt.": "The converter (MCP3204) is busy.",
    "Waage {number} (HX711, Daten GPIO {data}, Takt GPIO {clock}): {reason:t}": (
        "Scale {number} (HX711, data GPIO {data}, clock GPIO {clock}): {reason}"
    ),
    "belegt (Tara oder Kalibrierung läuft).": "busy (taring or calibrating).",
    "nicht bereit, ist der HX711 angeschlossen?": "not ready, is the HX711 connected?",
    "keine gültige Messung nach {attempts} Versuchen": (
        "no valid measurement after {attempts} attempts"
    ),
    # --- webcam and timelapse ------------------------------------------------------------------
    "Der Schrank ist wegen einer Störung im sicheren Zustand, das Licht bleibt aus. Das nächste "
    "Bild kommt danach.": (
        "The cabinet is in the safe state because of a fault, the light stays off. The next "
        "picture comes after that."
    ),
    "Auf der SD-Karte sind nur noch {free:n} GB frei, neue Bilder gibt es erst wieder ab 1 GB. "
    "Alte Timelapses löschen schafft Platz.": (
        "Only {free} GB are left on the SD card, there are new pictures again from 1 GB on. "
        "Deleting old timelapses makes room."
    ),
    "Die Webcam antwortet nicht.": "The webcam does not answer.",
    "Die simulierte Webcam ist ausgefallen.": "The simulated webcam has failed.",
    "Keine Webcam unter {path} (eingesteckt?).": "No webcam at {path} (plugged in?).",
    "Kein Zugriff auf {path}: Der Dienst braucht die Gruppe video.": (
        "No access to {path}: the service needs the group video."
    ),
    "Keine Webcam gefunden (kein Gerät /dev/video*). Eingesteckt?": (
        "No webcam found (no device /dev/video*). Plugged in?"
    ),
    "Keine Webcam mit JPEG-Bildern unter {paths}. {problem:t}": (
        "No webcam with JPEG pictures at {paths}. {problem}"
    ),
    "Keine Webcam mit JPEG-Bildern unter {paths}.": "No webcam with JPEG pictures at {paths}.",
    "{path} ist keine Kamera ({name}).": "{path} is not a camera ({name}).",
    "Die Webcam unter {path} wird gerade von einem anderen Programm benutzt.": (
        "Another program is using the webcam at {path} right now."
    ),
    "Die Webcam unter {path} ist nicht mehr da (abgezogen?).": (
        "The webcam at {path} is gone (unplugged?)."
    ),
    "Die Webcam unter {path} lässt sich nicht öffnen: {error}.": (
        "The webcam at {path} cannot be opened: {error}."
    ),
    "Die Webcam unter {path} lässt sich nicht {doing:t}: {error}.": (
        "The webcam at {path} cannot be {doing}: {error}."
    ),
    "abfragen": "queried",
    "vorbereiten": "prepared",
    "auslesen": "read",
    "einstellen": "set up",
    "starten": "started",
    "Die Webcam unter {path} liefert kein JPEG, nur {formats}. ReifeOS braucht eine Webcam mit "
    "MJPEG (das können fast alle USB-Webcams).": (
        "The webcam at {path} delivers no JPEG, only {formats}. ReifeOS needs a webcam with "
        "MJPEG (almost every USB webcam has it)."
    ),
    "Die Webcam unter {path} lässt sich nicht auf JPEG stellen.": (
        "The webcam at {path} cannot be set to JPEG."
    ),
    "Die Webcam unter {path} gibt keinen Bildspeicher.": (
        "The webcam at {path} gives no picture memory."
    ),
    "Die Webcam unter {path} liefert keine Bilder (nichts in {seconds} s).": (
        "The webcam at {path} delivers no pictures (nothing in {seconds} s)."
    ),
    "Die Webcam unter {path} liefert nur kaputte Bilder.": (
        "The webcam at {path} delivers only broken pictures."
    ),
    "Die Webcam liefert kein gültiges JPEG.": "The webcam delivers no valid JPEG.",
    "Die Webcam liefert ein unvollständiges JPEG.": "The webcam delivers an incomplete JPEG.",
    "Das JPEG der Webcam hat keine Bildgröße.": "The JPEG of the webcam has no picture size.",
    # --- backup --------------------------------------------------------------------------------
    "Interner Fehler: {error}": "Internal error: {error}",
    "Es läuft schon ein Backup.": "A backup is already running.",
    "Es läuft gerade ein Backup, geprüft wird erst danach wieder.": (
        "A backup is running, checking works again after it."
    ),
    "Das Backup ist noch nicht eingerichtet (Freigabe fehlt).": (
        "The backup is not set up yet (no share)."
    ),
    # up to 0.9.0
    "Das Backup ist noch nicht eingerichtet (NFS-Freigabe fehlt).": (
        "The backup is not set up yet (no NFS share)."
    ),
    "Für die SMB-Freigabe fehlen Benutzer und Passwort.": (
        "User and password for the SMB share are missing."
    ),
    "Auf der SD-Karte ist zu wenig Platz für das Backup ({free:n} frei, {needed:n} nötig).": (
        "There is not enough space on the SD card for the backup ({free} free, {needed} needed)."
    ),
    "Die Kopie der Datenbank ist fehlerhaft: {error}": (
        "The copy of the database is faulty: {error}"
    ),
    "Der Systemhelfer hat keine Datei genannt.": "The system helper named no file.",
    "Schreiben auf die Freigabe ging nicht: {error}": "Writing to the share failed: {error}",
    "Auf der Freigabe ist kein Platz mehr.": "There is no space left on the share.",
    "Die Freigabe ist auf dem NAS nur zum Lesen freigegeben.": (
        "The NAS shares it for reading only."
    ),
    "Auf der Freigabe darf der Pi nicht schreiben. Das NAS sieht ihn meist als Benutzer nobody "
    "(root squash): Die Freigabe muss für ihn beschreibbar sein.": (
        "The Pi may not write to the share. The NAS usually sees it as the user nobody (root "
        "squash): the share must be writable for that user."
    ),
    "Auf der Freigabe darf der Benutzer nicht schreiben. Er braucht auf dem NAS Schreibrechte "
    "für diese Freigabe.": (
        "The user may not write to the share. They need write permission for this share on the NAS."
    ),
    "Auf der Freigabe lässt sich schreiben, aber nichts umbenennen oder löschen. Das braucht "
    "ReifeOS für seine eigenen Backups.": (
        "ReifeOS can write to the share, but not rename or delete anything there. It needs that "
        "for its own backups."
    ),
    "Das NAS antwortet nicht.": "The NAS does not answer.",
    "Das NAS verweigert den Zugriff. Ist die Freigabe für die Adresse des Pi erlaubt?": (
        "The NAS denies access. Is the share allowed for the address of the Pi?"
    ),
    "Die Freigabe gibt es auf dem NAS so nicht.": "The NAS does not have this share.",
    "Das NAS ist unter diesem Namen im Netz nicht zu finden. Geht es mit der IP-Adresse?": (
        "The NAS cannot be found in the network by this name. Does its IP address work?"
    ),
    "Auf dem Pi fehlt NFS (Paket nfs-common).": "The Pi has no NFS (package nfs-common).",
    "Die NFS-Freigabe ließ sich nicht einhängen: {error}": (
        "The NFS share could not be mounted: {error}"
    ),
    "{name} gibt es auf der Freigabe schon.": "{name} is already on the share.",
    "Das Backup kam nicht vollständig an ({written} von {size} Bytes).": (
        "The backup did not arrive completely ({written} of {size} bytes)."
    ),
    "Das NAS „{host}“ ist im Netz nicht zu finden. Stimmt der Name? Seine IP-Adresse geht auch.": (
        "The NAS “{host}” cannot be found in the network. Is the name right? Its IP address "
        "works too."
    ),
    "Die Mount-Optionen sind zu lang.": "The mount options are too long.",
    "Das NAS lehnt die Anmeldung ab. Stimmen Benutzer und Passwort, und darf der Benutzer auf "
    "diese Freigabe?": (
        "The NAS refuses the login. Are user and password right, and may the user access this "
        "share?"
    ),
    "Das NAS lehnt das Passwort ab. Es ist abgelaufen oder muss geändert werden.": (
        "The NAS refuses the password. It has expired or must be changed."
    ),
    "Die Freigabe oder den Ordner darin gibt es auf dem NAS so nicht.": (
        "The NAS does not have this share or the folder in it."
    ),
    "Das NAS antwortet nicht auf SMB. Ist SMB dort eingeschaltet, mindestens in Version 2.1?": (
        "The NAS does not answer to SMB. Is SMB switched on there, at least version 2.1?"
    ),
    "Das NAS kann diese SMB-Version oder Anmeldeart nicht.": (
        "The NAS does not support this SMB version or kind of login."
    ),
    "Das NAS oder der Pi nimmt eine der Mount-Optionen nicht an.": (
        "The NAS or the Pi does not accept one of the mount options."
    ),
    "Dem Pi fehlt die Unterstützung für SMB (Kernelmodul cifs). Nach einem Systemupdate hilft "
    "oft ein Neustart.": (
        "The Pi has no support for SMB (kernel module cifs). After a system update a restart "
        "often helps."
    ),
    "Die SMB-Freigabe ließ sich nicht einhängen: {error:t}": (
        "The SMB share could not be mounted: {error}"
    ),
    "unbekannter Fehler": "unknown error",
    # --- the system helper -----------------------------------------------------------------------
    "Der Systemhelfer läuft nicht (reifeos-helper.socket ist nicht eingerichtet).": (
        "The system helper is not running (reifeos-helper.socket is not set up)."
    ),
    "Der Dienst darf den Systemhelfer nicht benutzen (Gruppe reifeos?).": (
        "The service may not use the system helper (group reifeos?)."
    ),
    "Der Systemhelfer nimmt nichts an: {error}": "The system helper accepts nothing: {error}",
    "Die Antwort des Systemhelfers ist zu lang.": "The answer of the system helper is too long.",
    "Der Systemhelfer hat binnen {seconds} s nicht geantwortet.": (
        "The system helper did not answer within {seconds} s."
    ),
    "Die Verbindung zum Systemhelfer brach ab: {error}": (
        "The connection to the system helper broke off: {error}"
    ),
    "Der Systemhelfer hat die Anfrage abgelehnt.": "The system helper refused the request.",
    "Die Antwort des Systemhelfers ist unlesbar.": (
        "The answer of the system helper is not readable."
    ),
    "Unbekannter Fehler.": "Unknown error.",
    "Unbekannte Aktion {name}.": "Unknown action {name}.",
    "Die Argumente fehlen.": "The arguments are missing.",
    "Diese Aktion nimmt keine Datei.": "This action takes no file.",
    "Der Systemhelfer ist noch mit „{action}“ beschäftigt.": (
        "The system helper is still busy with “{action}”."
    ),
    "Interner Fehler im Systemhelfer: {error}": "Internal error in the system helper: {error}",
    "{program} fehlt auf diesem System.": "{program} is missing on this system.",
    "{program} ist nach {seconds} s nicht fertig geworden.": (
        "{program} did not finish within {seconds} s."
    ),
    # --- messages that did not get through ------------------------------------------------------
    "unerwarteter Fehler ({error})": "unexpected error ({error})",
    "{devices}: abgemeldet und aus der Liste entfernt": (
        "{devices}: signed off and removed from the list"
    ),
    "„{device}“: {reason:t}": "“{device}”: {reason}",
    "{service:t} nicht erreichbar: {reason:t}": "{service} cannot be reached: {reason}",
    "{service} antwortet nicht binnen {seconds} s": (
        "{service} does not answer within {seconds} s"
    ),
    "keine Antwort binnen {seconds} s": "no answer within {seconds} s",
    "Zertifikat nicht gültig ({error})": "certificate not valid ({error})",
    "{service} meldet {status}: {reason:t} (stimmt die Uhrzeit des Pi?)": (
        "{service} reports {status}: {reason} (is the clock of the Pi right?)"
    ),
    "Der Mailserver meldet {status}: {error}": "The mail server reports {status}: {error}",
    "{service} meldet {status}: {reason:t}": "{service} reports {status}: {reason}",
    "Bot-Token unbekannt": "bot token unknown",
    "OpenWA lehnt den API-Key ab (401)": "OpenWA refuses the API key (401)",
    "Mailserver": "Mail server",
    "Der Mailserver lehnt die Anmeldung ab: Benutzername oder Passwort stimmen nicht": (
        "The mail server refuses the login: user name or password are wrong"
    ),
    "Der Mailserver kann das nicht: {error}": "The mail server does not support this: {error}",
    "Der Mailserver nimmt die Empfänger nicht an: {recipients}": (
        "The mail server does not accept the recipients: {recipients}"
    ),
    "Der Mailserver nimmt den Absender nicht an: {sender}": (
        "The mail server does not accept the sender: {sender}"
    ),
    "Fehler beim Mailserver: {error}": "Error at the mail server: {error}",
    "Verschlüsselung zum Mailserver gescheitert: {reason:t}": (
        "Encryption to the mail server failed: {reason}"
    ),
    "Der Mailserver spricht auf Port {port} kein SSL. {hint:t}": (
        "The mail server does not speak SSL on port {port}. {hint}"
    ),
    "Der Mailserver antwortet nicht binnen {seconds} s. Port 465 braucht SSL. {hint:t}": (
        "The mail server does not answer within {seconds} s. Port 465 needs SSL. {hint}"
    ),
    "Der Mailserver antwortet nicht binnen {seconds} s": (
        "The mail server does not answer within {seconds} s"
    ),
    'Meist passt Port 465 mit SSL oder Port 587 mit STARTTLS ("security" weglassen, dann '
    "richtet es sich nach dem Port).": (
        'Usually port 465 with SSL or port 587 with STARTTLS is right (leave out "security", '
        "then it follows the port)."
    ),
    "Die Verschlüsselung für Browser-Push startet nicht: {error}": (
        "The encryption for browser push does not start: {error}"
    ),
    "Die Verschlüsselung für Browser-Push hat zu lange gedauert": (
        "The encryption for browser push took too long"
    ),
    "Die Verschlüsselung für Browser-Push ist gescheitert, siehe Protokoll": (
        "The encryption for browser push failed, see the log"
    ),
    "Verschlüsseln geht nicht ({error}), bitte neu einschalten": (
        "Encrypting does not work ({error}), please switch it on again"
    ),
    "{path} lässt sich nicht öffnen: {error}": "{path} cannot be opened: {error}",
    "{path} lässt sich nicht schreiben: {error}": "{path} cannot be written: {error}",
    "{path} ist kein gültiges JSON: {error}": "{path} is not valid JSON: {error}",
    "{path}: unbekanntes Format, erwartet format {number}": (
        "{path}: unknown format, expected format {number}"
    ),
    # --- display firmware -----------------------------------------------------------------------
    "interner Fehler ({error})": "internal error ({error})",
    "Die Firmware-Datei ist leer.": "The firmware file is empty.",
    "Die Schnittstelle ließ sich nicht öffnen: {error}": "The port could not be opened: {error}",
    "Die Verbindung zum Display ist abgerissen.": "The connection to the display broke off.",
    "Die Datei war kürzer als angekündigt ({sent} von {size} Bytes).": (
        "The file was shorter than announced ({sent} of {size} bytes)."
    ),
    "Das Display {problem:t} (keine Antwort).": "The display {problem} (no answer).",
    "Das Display {problem:t} (Antwort {answer}).": "The display {problem} (answer {answer}).",
    "nimmt die Firmware nicht an": "does not accept the firmware",
    "hat nach {sent} Bytes abgebrochen": "stopped after {sent} bytes",
    # --- restoring a backup --------------------------------------------------------------------
    "Backup vom {time:d}": "Backup from {time}",
    "Lesen von der Freigabe ging nicht: {error}": "Reading from the share failed: {error}",
    "Das NAS lässt den Pi die Dateien auf der Freigabe nicht lesen.": (
        "The NAS does not let the Pi read the files on the share."
    ),
    "{name} gibt es auf der Freigabe nicht mehr.": "{name} is no longer on the share.",
    "Auf der SD-Karte ist zu wenig Platz für dieses Backup.": (
        "There is not enough space on the SD card for this backup."
    ),
    "Auf der SD-Karte ist zu wenig Platz für dieses Backup ({free:n} frei, {needed:n} nötig).": (
        "There is not enough space on the SD card for this backup ({free} free, {needed} needed)."
    ),
    "Schreiben auf die SD-Karte ging nicht: {error}": "Writing to the SD card failed: {error}",
    "Das ist kein Backup von ReifeOS.": "This is not a backup from ReifeOS.",
    "Dieses Backup hat ein Format, das diese Version nicht kennt ({format}).": (
        "This backup has a format this version does not know ({format})."
    ),
    "Die Backup-Datei ist beschädigt oder unvollständig.": (
        "The backup file is damaged or incomplete."
    ),
    "Dieses Backup ist von ReifeOS {version}, hier läuft {current}. Bitte zuerst ReifeOS "
    "aktualisieren.": (
        "This backup is from ReifeOS {version}, {current} is running here. Please update ReifeOS "
        "first."
    ),
    "Die Datenbank im Backup lässt sich nicht auf den Stand von ReifeOS {version} bringen: "
    "{error}": (
        "The database in the backup cannot be brought up to date for ReifeOS {version}: {error}"
    ),
    "In diesem Backup gibt es keinen Benutzer, der sich anmelden könnte.": (
        "There is no user in this backup who could log in."
    ),
    "Es wird schon ein Backup geladen.": "A backup is already being loaded.",
    "Es wird gerade ein Backup geladen.": "A backup is being loaded.",
    "Es wird schon ein Backup eingespielt.": "A backup is already being restored.",
    "Es wird gerade ein Backup eingespielt.": "A backup is being restored.",
    "Es läuft gerade ein Backup.": "A backup is running.",
    "Es läuft gerade ein Backup, die Liste kommt erst danach.": (
        "A backup is running, the list is available after it."
    ),
    "Es läuft gerade ein Update.": "An update is running.",
    "Es liegt kein geprüftes Backup bereit ({file} fehlt)": (
        "There is no checked backup ({file} is missing)"
    ),
    "Es liegt kein geprüftes Backup bereit": "There is no checked backup",
    "Es liegt kein geprüftes Backup bereit.": "There is no checked backup.",
    "{file} im Backup ist zu groß": "{file} in the backup is too large",
    "Die Konfiguration im Backup ist ungültig: {error:t}": (
        "The configuration in the backup is not valid: {error}"
    ),
    "Die Konfiguration im Backup ändert {keys}, das geht nur direkt auf dem Pi": (
        "The configuration in the backup changes {keys}, that only works directly on the Pi"
    ),
    "Die Konfiguration aus dem Backup lässt sich nicht übernehmen.": (
        "The configuration from the backup cannot be used."
    ),
    "Die Dateien ließen sich nicht ersetzen: {error}": "The files could not be replaced: {error}",
    "Der Stand von vorher ließ sich nicht zurückholen: {error}": (
        "The data from before could not be brought back: {error}"
    ),
    "Es läuft schon ein Update, oder ein Backup wird gerade eingespielt": (
        "An update is already running, or a backup is being restored"
    ),
    "Das Einspielen von Backups ist in diesem Dienst nicht eingerichtet.": (
        "Restoring backups is not set up in this service."
    ),
    "Einspielen geht nur auf einem Pi, auf dem ReifeOS installiert ist (mit {path}).": (
        "Restoring only works on a Pi where ReifeOS is installed (with {path})."
    ),
    "Die Datei für das Backup fehlt (eine geöffnete Datei).": (
        "The file for the backup is missing (an open file)."
    ),
    "Eine Backup-Datei endet auf .tar.gz und liegt direkt in der Freigabe.": (
        "A backup file ends in .tar.gz and lies directly in the share."
    ),
    "Der Name der Backup-Datei": "The name of the backup file",
    "Das Einspielen ließ sich nicht starten: {error}": "Restoring could not be started: {error}",
    "Einspielen wird vorbereitet": "Preparing to restore",
    "Halte ReifeOS an": "Stopping ReifeOS",
    "Spiele das Backup ein": "Restoring the backup",
    "Tauschen der Daten": "Replacing the data",
    "Starte ReifeOS und prüfe, ob es läuft": "Starting ReifeOS and checking whether it runs",
    "Fehler: {reason:t}. Hole den Stand von vorher zurück": (
        "Error: {reason}. Bringing back the data from before"
    ),
    # --- updates --------------------------------------------------------------------------------
    "{program} fehlt auf diesem System": "{program} is missing on this system",
    "{program} ist nach {seconds} s nicht fertig geworden": (
        "{program} did not finish within {seconds} s"
    ),
    "Es läuft schon ein Update": "An update is already running",
    "Diese Installation kann sich nicht selbst aktualisieren: ReifeOS läuft nicht aus {path}. "
    "Einmal mit deploy.sh oder dem SD-Karten-Image installieren, dann gehen Updates.": (
        "This installation cannot update itself: ReifeOS does not run from {path}. Install it "
        "once with deploy.sh or the SD card image, then updates work."
    ),
    "Zu wenig Platz auf der SD-Karte: frei {free} MB, nötig etwa {needed} MB": (
        "Not enough space on the SD card: {free} MB free, about {needed} MB needed"
    ),
    "Zu wenig Platz für die Sicherung der Datenbank in {path}": (
        "Not enough space for the copy of the database in {path}"
    ),
    "ReifeOS {version} hat auf GitHub keine Update-Datei ({file})": (
        "ReifeOS {version} has no update file on GitHub ({file})"
    ),
    "ReifeOS {version} ist nicht neuer als {current}": (
        "ReifeOS {version} is not newer than {current}"
    ),
    "Die Update-Datei ist für ReifeOS {version}, nicht {wanted}": (
        "The update file is for ReifeOS {version}, not {wanted}"
    ),
    "Installieren hat nicht geklappt (install.sh, Exit-Code {code}; Einzelheiten: journalctl -u "
    "reifeos-update)": (
        "Installing failed (install.sh, exit code {code}; details: journalctl -u reifeos-update)"
    ),
    "Die neue Version meldet sich nicht richtig: {error}": (
        "The new version does not answer correctly: {error}"
    ),
    "ReifeOS {version} lehnt die Konfiguration ab: {error}": (
        "ReifeOS {version} refuses the configuration: {error}"
    ),
    "install.sh --activate: Exit-Code {code}": "install.sh --activate: exit code {code}",
    "{path} zeigt nicht auf {version}": "{path} does not point to {version}",
    "absichtlicher Fehler zum Ausprobieren (--simulate-failure)": (
        "failure on purpose, to try it out (--simulate-failure)"
    ),
    "{what:t} hat nicht geklappt: {error}": "{what} failed: {error}",
    "Anhalten": "Stopping",
    "Sichern der Datenbank": "Copying the database",
    "Aktualisieren der Datenbank": "Updating the database",
    "ReifeOS {version} startet nicht: {error}": "ReifeOS {version} does not start: {error}",
    "ReifeOS {version} ist abgestürzt und wurde neu gestartet": (
        "ReifeOS {version} crashed and was started again"
    ),
    "ReifeOS {version} läuft nicht mehr ({state})": (
        "ReifeOS {version} is not running any more ({state})"
    ),
    "ReifeOS {version} antwortet nach {seconds} s nicht": (
        "ReifeOS {version} does not answer after {seconds} s"
    ),
    "„{version}“ ist keine gültige Versionsnummer": "“{version}” is not a valid version number",
    "{path} ist keine vollständige ReifeOS-Installation": (
        "{path} is not a complete ReifeOS installation"
    ),
    "ReifeOS {version} läuft gerade und bleibt": "ReifeOS {version} is running and stays",
    "GitHub hat unerwartet geantwortet": "GitHub gave an unexpected answer",
    "Die neueste Version auf GitHub hat keine gültige Nummer ({tag})": (
        "The newest version on GitHub has no valid number ({tag})"
    ),
    "„{name}“ ist kein GitHub-Repository (besitzer/name)": (
        "“{name}” is not a GitHub repository (owner/name)"
    ),
    "GitHub lässt gerade keine weiteren Anfragen zu, bitte später noch einmal": (
        "GitHub allows no more requests right now, please try again later"
    ),
    "GitHub antwortet mit Fehler {code}": "GitHub answers with error {code}",
    "GitHub ist nicht erreichbar: {reason}": "GitHub cannot be reached: {reason}",
    "Die Antwort von GitHub ist zu groß": "The answer from GitHub is too large",
    "Auf GitHub ist noch keine Version veröffentlicht": "No version is published on GitHub yet",
    "„{version}“ ist keine Versionsnummer (X.Y.Z)": "“{version}” is not a version number (X.Y.Z)",
    "ReifeOS {version} gibt es auf GitHub nicht": "ReifeOS {version} is not on GitHub",
    "{file} von ReifeOS {version} gibt es auf GitHub nicht": (
        "{file} of ReifeOS {version} is not on GitHub"
    ),
    "{file} von ReifeOS {version} ist nicht lesbar": (
        "{file} of ReifeOS {version} is not readable"
    ),
    "{file} ist zu groß ({size} Byte)": "{file} is too large ({size} bytes)",
    "{file} ist größer als angekündigt": "{file} is larger than announced",
    "Laden von {file}: Fehler {code}": "Loading {file}: error {code}",
    "Laden von {file} abgebrochen: {reason}": "Loading {file} broke off: {reason}",
    "{file} ist unvollständig ({loaded} von {size} Byte)": (
        "{file} is incomplete ({loaded} of {size} bytes)"
    ),
    "Prüfsumme von {file} stimmt nicht": "The checksum of {file} is wrong",
    "Die Update-Datei hat zu viele Einträge ({count})": (
        "The update file has too many entries ({count})"
    ),
    "Unerwarteter Eintrag in der Update-Datei: {name}": (
        "Unexpected entry in the update file: {name}"
    ),
    "Unerwarteter Pfad in der Update-Datei: {name}": "Unexpected path in the update file: {name}",
    "Unerwarteter Ordner in der Update-Datei: {name}": (
        "Unexpected folder in the update file: {name}"
    ),
    "Die Update-Datei ist ausgepackt zu groß": "The update file is too large when unpacked",
    "Die Update-Datei muss genau einen Ordner enthalten": (
        "The update file must contain exactly one folder"
    ),
    "{file} fehlt oder ist nicht lesbar: {error}": "{file} is missing or not readable: {error}",
    "Diese Update-Datei hat ein unbekanntes Format; bitte zuerst eine Version dazwischen "
    "installieren": (
        "This update file has an unknown format; please install a version in between first"
    ),
    "{file} nennt keine gültige Version": "{file} names no valid version",
    "{file} hat keine gültige Dateiliste": "{file} has no valid list of files",
    "Die Update-Datei ist beschädigt: {error}": "The update file is damaged: {error}",
    "Ordner {folder} passt nicht zur Version {version}": (
        "Folder {folder} does not match version {version}"
    ),
    "Die Dateien passen nicht zur Liste in {file} (zu viel: {extra}; fehlt: {missing})": (
        "The files do not match the list in {file} (too many: {extra}; missing: {missing})"
    ),
    "Das ReifeOS-Paket für {version} fehlt in der Update-Datei": (
        "The ReifeOS package for {version} is missing in the update file"
    ),
    "{first} oder {second} fehlt": "{first} or {second} is missing",
    # --- the API: login and users --------------------------------------------------------------
    "nicht angemeldet": "not logged in",
    "Das Passwort ist falsch.": "The password is wrong.",
    "Der Benutzername oder das Passwort ist falsch.": "The user name or the password is wrong.",
    "Das bisherige Passwort ist falsch.": "The current password is wrong.",
    "Das Passwort ist schon gesetzt. Ändern geht nach dem Login oder auf dem Pi mit reifeos "
    "password.": (
        "The password is already set. Change it after the login, or on the Pi with reifeos "
        "password."
    ),
    "Es ist noch kein Passwort gesetzt: erst POST /api/auth/setup oder auf dem Pi reifeos "
    "password.": (
        "No password is set yet: first POST /api/auth/setup, or reifeos password on the Pi."
    ),
    "Es gibt mehrere Benutzer: Bitte gib auch deinen Benutzernamen an.": (
        "There are several users: please enter your user name too."
    ),
    "Zu viele falsche Passwörter, wieder möglich in {seconds} s.": (
        "Too many wrong passwords, try again in {seconds} s."
    ),
    "Das Passwort braucht mindestens {count} Zeichen.": (
        "The password needs at least {count} characters."
    ),
    "Das Passwort darf höchstens {count} Zeichen haben.": (
        "The password may have at most {count} characters."
    ),
    "Das Passwort darf nicht nur aus Leerzeichen bestehen.": (
        "The password must not consist of spaces only."
    ),
    "Das dürfen nur Benutzer mit der Rolle User oder Admin.": (
        "Only users with the role User or Admin may do this."
    ),
    "Das darf nur ein Admin.": "Only an admin may do this.",
    "Der Benutzername darf nicht leer sein.": "The user name must not be empty.",
    "Der Benutzername darf nicht mit einem Leerzeichen beginnen oder enden.": (
        "The user name must not begin or end with a space."
    ),
    "Der Benutzername darf höchstens {count} Zeichen haben.": (
        "The user name may have at most {count} characters."
    ),
    "Der Benutzername darf nur druckbare Zeichen enthalten.": (
        "The user name may contain only printable characters."
    ),
    "Einen Benutzer „{name}“ gibt es schon.": "There is already a user “{name}”.",
    "Mehr als {count} Benutzer gehen nicht.": "More than {count} users are not possible.",
    "Diesen Benutzer gibt es nicht (mehr).": "This user does not exist (any more).",
    "Es muss mindestens einen Admin geben.": "There must be at least one admin.",
    "Die eigene Rolle kann nur ein anderer Admin ändern.": (
        "Only another admin can change your own role."
    ),
    "Das eigene Konto kann nur ein anderer Admin löschen.": (
        "Only another admin can delete your own account."
    ),
    "Das eigene Passwort änderst du unter „Mein Konto“.": (
        "Change your own password under “My account”."
    ),
    # --- the API: parts that are missing here ----------------------------------------------------
    "Der Schrank ist nicht verbunden.": "The cabinet is not connected.",
    "Der Systemhelfer ist in diesem Dienst nicht eingerichtet.": (
        "The system helper is not set up in this service."
    ),
    "Das Backup ist in diesem Dienst nicht eingerichtet.": (
        "The backup is not set up in this service."
    ),
    "Updates sind in diesem Dienst nicht eingerichtet.": (
        "Updates are not set up in this service."
    ),
    "Timelapses sind in diesem Dienst nicht eingerichtet.": (
        "Timelapses are not set up in this service."
    ),
    "Die Benachrichtigungen laufen nicht.": "The notifications are not running.",
    "Es ist keine Webcam eingerichtet.": "No webcam is set up.",
    "Es ist kein Nextion-Display eingerichtet.": "No Nextion display is set up.",
    "Kein Systemhelfer": "No system helper",
    "Die Datenbank meldet einen Fehler, es wurde nichts geändert: {error}": (
        "The database reports an error, nothing was changed: {error}"
    ),
    "Der Anfang muss vor dem Ende liegen.": "The start must be before the end.",
    "Das Zielgewicht muss kleiner sein als das Startgewicht.": (
        "The target weight must be less than the start weight."
    ),
    "Der Beginn darf nicht in der Zukunft liegen.": "The start must not be in the future.",
    "Ein Ereignis {number} gibt es nicht.": ("There is no event with the number {number}."),
    # --- the API: control and curing programs ----------------------------------------------------
    "Keine Änderung angegeben.": "No change given.",
    "Eine Einstellung „{name}“ gibt es nicht, nur: {names}.": (
        "There is no setting “{name}”, only: {names}."
    ),
    "{name:f}: erwartet wird ein JSON-Objekt, z. B. {example}.": (
        "{name}: a JSON object is expected, e.g. {example}."
    ),
    "{field:f}: mindestens eine Zeile nötig": "{field}: at least one row is needed",
    "{field:f}: Solltemperaturen müssen aufsteigend sein": (
        "{field}: the set temperatures must rise from row to row"
    ),
    "temperature_low muss kleiner als temperature_high sein": (
        "temperature_low must be less than temperature_high"
    ),
    "unbekannte Tonfolge {name} (vorhanden: {names})": (
        "unknown beep pattern {name} (there are: {names})"
    ),
    "Tonfolge ohne Zahlen: {values}": "Beep pattern without numbers: {values}",
    "Tonfolge {name}: {error}": "Beep pattern {name}: {error}",
    "{field:f}: Pi-Ager kennt nur 0, 1 und 2, nicht {value}": (
        "{field}: Pi-Ager only knows 0, 1 and 2, not {value}"
    ),
    "Die gespeicherten Einstellungen für {what:t} sind ungültig: {problem:t}": (
        "The stored settings for {what} are not valid: {problem}"
    ),
    "die Zeitsteuerung": "the timers",
    "das Abtauen": "defrosting",
    "die Prüfung des Kompressors": "the check of the compressor",
    "die Überwachung": "the monitoring",
    "das MiThermometer": "the MiThermometer",
    "den Schalter": "the switch",
    "den Summer": "the buzzer",
    "die Benachrichtigungen": "the notifications",
    "das System": "the system",
    "Es läuft kein Reifeprogramm, in dessen Phase die Werte gespeichert werden könnten. Nichts "
    "wurde gespeichert.": (
        "No curing program is running in whose phase the values could be stored. Nothing was saved."
    ),
    "In einer Phase gehen höchstens {limit} °C. Nichts wurde gespeichert.": (
        "A phase can have {limit} °C at most. Nothing was saved."
    ),
    "Ein Reifeprogramm mit der Nummer {number} gibt es nicht.": (
        "There is no curing program with the number {number}."
    ),
    "Einen Reifeprozess mit der Nummer {number} gibt es nicht.": (
        "There is no curing run with the number {number}."
    ),
    "Es gibt schon ein Reifeprogramm „{name}“.": "There is already a curing program “{name}”.",
    "„{name}“ läuft gerade in Phase {phase}. Solange es läuft, braucht es mindestens {count} "
    "Phasen.": (
        "“{name}” is running in phase {phase}. As long as it runs, it needs at least {count} "
        "phases."
    ),
    "„{name}“ läuft gerade, und die Phasen passen nicht zu den Einstellungen: {problem:t}": (
        "“{name}” is running, and the phases do not fit the settings: {problem}"
    ),
    "„{name}“ passt nicht zu den Einstellungen: {problem:t}": (
        "“{name}” does not fit the settings: {problem}"
    ),
    "Es läuft kein Reifeprogramm.": "No curing program is running.",
    "Es läuft schon ein Reifeprogramm.": "A curing program is already running.",
    "Es läuft schon „{name}“. Erst anhalten.": "“{name}” is already running. Stop it first.",
    "Es läuft schon „{name}“ ({position:t}).": "“{name}” is already running ({position}).",
    "gestartet ab Phase {phase}, Stunde {hour}": "started from phase {phase}, hour {hour}",
    "Phase {phase} von {phases}, Stunde {hour}": "phase {phase} of {phases}, hour {hour}",
    "„{name}“ hat keine Phasen.": "“{name}” has no phases.",
    "Phase {phase} gibt es nicht, „{name}“ hat {phases:t}.": (
        "There is no phase {phase}, “{name}” has {phases}."
    ),
    "1 Phase": "1 phase",
    "{count} Phasen": "{count} phases",
    "Stunde {hour} gibt es nicht, Phase {phase} hat {hours}.": (
        "There is no hour {hour}, phase {phase} has {hours}."
    ),
    "Ohne Regelungseinstellungen läuft kein Programm: {problem:t}": (
        "Without control settings no program runs: {problem}"
    ),
    "Phase {phase}: {problem:t}": "Phase {phase}: {problem}",
    # --- the API: calibrations -------------------------------------------------------------------
    "Einen Klimasensor „{name}“ gibt es nicht.": "There is no climate sensor “{name}”.",
    "Kanal {channel} gibt es nicht, der MCP3204 hat Kanal 1 bis 4.": (
        "There is no channel {channel}, the MCP3204 has the channels 1 to 4."
    ),
    "Typ {type} unbekannt, die Liste zeigt: reifeos probes types": (
        "Unknown type {type}, reifeos probes types shows the list"
    ),
    "{name} ist ein Stromsensor, den misst ReifeOS nur an Kanal {channel} (wie Pi-Ager).": (
        "{name} is a current sensor, ReifeOS reads it on channel {channel} only (like Pi-Ager)."
    ),
    "Der Referenzwert darf nicht 0 sein.": "The reference unit must not be 0.",
    "Das Gewicht muss größer als 0 g sein.": "The weight must be more than 0 g.",
    "Waage {number} gibt es nicht, es ist keine eingerichtet.": (
        "There is no scale {number}, none is set up."
    ),
    "Waage {number} gibt es nicht, nur {first} bis {last}.": (
        "There is no scale {number}, only {first} to {last}."
    ),
    "Waage {number} gibt es nicht, nur {numbers}.": ("There is no scale {number}, only {numbers}."),
    "Waage {number} lässt sich hier nicht kalibrieren (Simulator).": (
        "Scale {number} cannot be calibrated here (simulator)."
    ),
    "Erst die leere Waage {number} tarieren, dann das Gewicht auflegen und innerhalb von "
    "{minutes} Minuten kalibrieren.": (
        "First tare the empty scale {number}, then put the weight on it and calibrate within "
        "{minutes} minutes."
    ),
    "Mit und ohne Gewicht kam dasselbe heraus. Lag das Gewicht auf? Nichts geändert.": (
        "The result was the same with and without the weight. Was the weight on the scale? "
        "Nothing changed."
    ),
    "Die Pi-Ager-Einstellungen für {what:t} lassen sich nicht übernehmen: {problem:t}": (
        "Pi-Ager's settings for {what} cannot be taken over: {problem}"
    ),
    "{problem:t} Nichts geändert.": "{problem} Nothing changed.",
    # --- the API: notifications ------------------------------------------------------------------
    "Dieses Gerät ist nicht in der Liste.": "This device is not in the list.",
    "{channel:t} ist nicht eingerichtet.": "{channel} is not set up.",
    "Es gibt noch keinen Schlüssel für Browser-Push.": "There is no key for browser push yet.",
    "Mehr als {count} Geräte gehen nicht.": "More than {count} devices are not possible.",
    "{fields}: kein gespeicherter Wert vorhanden": "{fields}: there is no stored value",
    "nur der Name oder die Adresse des Servers, ohne http:// und Pfad": (
        "only the name or the address of the server, without http:// and path"
    ),
    "„{text}“ ist keine E-Mail-Adresse": "“{text}” is not an email address",
    "sender oder username muss eine E-Mail-Adresse sein": (
        "sender or username must be an email address"
    ),
    "„{text}“ ist keine Chat-ID wie 491511234567@c.us": (
        "“{text}” is not a chat ID like 491511234567@c.us"
    ),
    "„{text}“ ist keine Gruppen-ID wie 123456789-1620000000": (
        "“{text}” is not a group ID like 123456789-1620000000"
    ),
    "„{text}“ ist keine Telefonnummer": "“{text}” is not a phone number",
    "Die Telefonnummer „{text}“ braucht die Ländervorwahl, etwa 4915112345678": (
        "The phone number “{text}” needs the country code, e.g. 4915112345678"
    ),
    "„{text}“ ist zu kurz oder zu lang für eine Telefonnummer": (
        "“{text}” is too short or too long for a phone number"
    ),
    "kein öffentlicher P-256-Schlüssel": "not a public P-256 key",
    "kein Geheimnis mit 16 Bytes": "not a secret of 16 bytes",
    "ohne # und +": "without # and +",
    "Verschlüsselung zum Broker gescheitert: {error}": "Encryption to the broker failed: {error}",
    "Der Broker antwortet nicht binnen {seconds} s": (
        "The broker does not answer within {seconds} s"
    ),
    "Der Broker lehnt die Verbindung ab: {reason:t}": (
        "The broker refuses the connection: {reason}"
    ),
    "Benutzername oder Passwort falsch": "user name or password wrong",
    "nicht berechtigt": "not authorized",
    "Broker nicht bereit": "broker not ready",
    "Client-ID abgelehnt": "client ID refused",
    "Die Nachricht ging nicht hinaus: {error}": "The message did not go out: {error}",
    "Der Broker bestätigt die Nachricht nicht binnen {seconds} s": (
        "The broker does not confirm the message within {seconds} s"
    ),
    # --- the API: display and timelapse ----------------------------------------------------------
    "Es ist kein Display verbunden.": "No display is connected.",
    "Es wird schon Firmware aufgespielt.": "Firmware is already being installed.",
    "Es kam keine Datei an.": "No file arrived.",
    "Die Übertragung brach ab.": "The transfer broke off.",
    "Die Firmware ist größer als {size} MB.": "The firmware is larger than {size} MB.",
    "Diese Firmware gibt es für das Modell dieses Displays nicht.": (
        "There is no such firmware for the model of this display."
    ),
    "Die ZIP-Datei ist kaputt ({error}).": "The ZIP file is broken ({error}).",
    "Die ZIP-Datei ließ sich nicht entpacken ({error}).": (
        "The ZIP file could not be unpacked ({error})."
    ),
    "Die ZIP-Datei muss genau eine .tft-Datei enthalten (bei Pi-Ager: pi-ager.tft).": (
        "The ZIP file must contain exactly one .tft file (from Pi-Ager: pi-ager.tft)."
    ),
    "Das ist keine Firmware für ein Nextion-Display.": (
        "This is not a firmware for a Nextion display."
    ),
    "Die Firmware-Datei ist beschädigt.": "The firmware file is damaged.",
    "Die Firmware-Datei ist nicht vollständig.": "The firmware file is not complete.",
    "Diese Firmware ist nicht die von Pi-Ager. Nimm Pi-Agers unveränderte pi-ager.tft.": (
        "This firmware is not the one from Pi-Ager. Take Pi-Ager's unchanged pi-ager.tft."
    ),
    "Diese Firmware lässt sich nicht umbauen. Es geht mit Pi-Agers pi-ager.tft für Displays mit "
    "K oder T im Namen (zum Beispiel NX3224K028).": (
        "This firmware cannot be rebuilt. It works with Pi-Ager's pi-ager.tft for displays with "
        "K or T in the name (for example NX3224K028)."
    ),
    "In dieser Firmware ist kein Platz für die Seiten von ReifeOS. Nimm Pi-Agers unveränderte "
    "pi-ager.tft.": (
        "There is no room in this firmware for the pages of ReifeOS. Take Pi-Ager's unchanged "
        "pi-ager.tft."
    ),
    "Eine Timelapse mit der Nummer {number} gibt es nicht.": (
        "There is no timelapse with the number {number}."
    ),
    "Dieses Bild gibt es nicht.": "This picture does not exist.",
    "Diese Timelapse wird nicht mehr aufgenommen.": "This timelapse is no longer being recorded.",
    "Diese Timelapse wird gerade aufgenommen. Beende sie zuerst.": (
        "This timelapse is being recorded. End it first."
    ),
    "Es wird schon eine Timelapse aufgenommen. Beende sie zuerst.": (
        "A timelapse is already being recorded. End it first."
    ),
    # --- the API: backup -------------------------------------------------------------------------
    "Benutzer und Passwort gibt es nur bei SMB, NFS kennt keine.": (
        "Only SMB has user and password, NFS knows none."
    ),
    "Es ist noch kein Passwort gespeichert.": "No password is stored yet.",
    "Für das automatische Backup fehlt die Freigabe.": (
        "The share for the automatic backup is missing."
    ),
    "Für eine SMB-Freigabe fehlt der Benutzer.": "The user for an SMB share is missing.",
    "Die Art der Freigabe ist nfs oder smb.": "The kind of share is nfs or smb.",
    "Die NFS-Freigabe sieht aus wie Adresse:/Pfad, zum Beispiel 192.168.1.10:/volume1/backup.": (
        "The NFS share looks like address:/path, for example 192.168.1.10:/volume1/backup."
    ),
    "Die SMB-Freigabe sieht aus wie //Adresse/Freigabe, zum Beispiel //192.168.1.10/backup.": (
        "The SMB share looks like //address/share, for example //192.168.1.10/backup."
    ),
    "Der Benutzer für die SMB-Freigabe hat 1 bis {count} Zeichen.": (
        "The user for the SMB share has 1 to {count} characters."
    ),
    "Der Benutzer für die SMB-Freigabe darf kein Komma und keine Steuerzeichen enthalten.": (
        "The user for the SMB share must not contain a comma or control characters."
    ),
    "Das Passwort für die SMB-Freigabe hat bis zu {count} Zeichen, keine Steuerzeichen.": (
        "The password for the SMB share has up to {count} characters, no control characters."
    ),
    "Die Mount-Option „{option}“ ist nicht erlaubt.": "The mount option “{option}” is not allowed.",
    "{name} kann sein: {choices}.": "{name} can be: {choices}.",
    "{name} ist eine Zahl von {low} bis {high}.": "{name} is a number from {low} to {high}.",
    "Der Name des Backups hat bis zu 64 Zeichen: Buchstaben ohne Umlaute, Ziffern, Punkt, Minus "
    "und Unterstrich, vorne kein Satzzeichen.": (
        "The name of the backup has up to 64 characters: letters without accents, digits, dot, "
        "hyphen and underscore, no punctuation at the start."
    ),
    "Aufheben lassen sich 1 bis {count} Backups.": "You can keep 1 to {count} backups.",
    "„auto“ ist ja oder nein.": "“auto” is yes or no.",
    "Die Größe der Datei fehlt.": "The size of the file is missing.",
    "Das Backup fehlt (eine geöffnete Datei).": "The backup is missing (an open file).",
    "{what:t} fehlt oder ist kein Text.": "{what} is missing or not a text.",
    "{name} muss true oder false sein.": "{name} must be true or false.",
    "Der WLAN-Name": "The WLAN name",
    "Das WLAN-Passwort": "The WLAN password",
    "Das Land": "The country",
    "Der Name der Verbindung": "The name of the connection",
    "Die Art der Freigabe": "The kind of share",
    "Die NFS-Freigabe": "The NFS share",
    "Die SMB-Freigabe": "The SMB share",
    "Der Benutzer für die SMB-Freigabe": "The user for the SMB share",
    "Das Passwort für die SMB-Freigabe": "The password for the SMB share",
    "Die Mount-Optionen": "The mount options",
    "Der Name des Backups": "The name of the backup",
    "Die Zeitzone": "The time zone",
    # --- the API: network and clock --------------------------------------------------------------
    "Ein WLAN-Name hat 1 bis {count} Bytes.": "A WLAN name has 1 to {count} bytes.",
    "Der WLAN-Name enthält Steuerzeichen.": "The WLAN name contains control characters.",
    "Das WLAN-Passwort braucht {low} bis {high} Zeichen.": (
        "The WLAN password needs {low} to {high} characters."
    ),
    "Das WLAN-Passwort darf nur Buchstaben ohne Umlaute, Ziffern, Leerzeichen und die üblichen "
    "Sonderzeichen enthalten.": (
        "The WLAN password may contain only letters without accents, digits, spaces and the "
        "usual special characters."
    ),
    "Das Land ist ein Code aus zwei Großbuchstaben, zum Beispiel DE.": (
        "The country is a code of two capital letters, for example DE."
    ),
    "{code} ist kein Ländercode nach ISO 3166.": "{code} is not a country code of ISO 3166.",
    "Den Namen der Verbindung gibt es so nicht.": "There is no connection with this name.",
    "Der Pi hat kein WLAN (wlan0).": "The Pi has no WLAN (wlan0).",
    "nmcli fehlt: Ist NetworkManager installiert?": (
        "nmcli is missing: is NetworkManager installed?"
    ),
    "NetworkManager meldet: {error}": "NetworkManager reports: {error}",
    "NetworkManager nimmt das Profil nicht: {error}": (
        "NetworkManager does not accept the profile: {error}"
    ),
    "Die Suche nach WLANs ging nicht: {error}": "The search for WLANs did not work: {error}",
    "Während der Hotspot läuft, kann der Pi nicht nach WLANs suchen.": (
        "The Pi cannot search for WLANs while the hotspot is running."
    ),
    "Das WLAN lässt sich nicht einschalten: {error}": "The WLAN cannot be switched on: {error}",
    "Das WLAN-Land lässt sich hier nicht setzen.": "The WLAN country cannot be set here.",
    "Das WLAN-Land ließ sich nicht setzen: {error}": "The WLAN country could not be set: {error}",
    "Ein WLAN „{name}“ ist nicht gespeichert.": "There is no stored WLAN “{name}”.",
    "Über „{name}“ ist der Pi gerade verbunden. Erst ein anderes WLAN verbinden.": (
        "The Pi is connected through “{name}” right now. Connect another WLAN first."
    ),
    "Der Hotspot ist noch nicht eingerichtet.": "The hotspot is not set up yet.",
    "Hotspot aus.": "Hotspot off.",
    "Kein bekanntes WLAN in Reichweite.": "No known WLAN in range.",
    "Keine WLAN-Suche möglich: {error:t}": "No search for WLANs possible: {error}",
    "Hotspot läuft, Adresse {address}.": "The hotspot is running, address {address}.",
    "Verbunden mit „{name}“.": "Connected to “{name}”.",
    "{problem:t} Zurück auf „{name}“.": "{problem} Back on “{name}”.",
    "Das WLAN-Passwort stimmt nicht.": "The WLAN password is wrong.",
    "Das WLAN „{name}“ ist nicht in Reichweite.": "The WLAN “{name}” is out of range.",
    "Keine Verbindung binnen {seconds} s.": "No connection within {seconds} s.",
    "Die Uhr wird schon über das Internet gestellt (NTP).": (
        "The clock is already set over the internet (NTP)."
    ),
    "Die Zeit fehlt (Unix-Sekunden).": "The time is missing (Unix seconds).",
    "Die Zeit muss zwischen 2024 und 2100 liegen.": "The time must be between 2024 and 2100.",
    "Die Zeitzone „{name}“ gibt es nicht.": "There is no time zone “{name}”.",
    "timedatectl meldet: {error:t}": "timedatectl reports: {error}",
    "Unbekanntes Protokoll: {name}.": "Unknown log: {name}.",
    "lines: 1 bis {count}.": "lines: 1 to {count}.",
    "warnings: true oder false.": "warnings: true or false.",
    "journalctl meldet: {error:t}": "journalctl reports: {error}",
    "Exit-Code {code}": "exit code {code}",
    # --- the API: the installed components -------------------------------------------------------
    "{name:f} braucht einen Wert.": "{name} needs a value.",
    "Im Browser geht das nur, wenn ReifeOS mit {path} läuft (hier: {here}). Bitte die Datei von "
    "Hand ändern.": (
        "In the browser this only works if ReifeOS runs with {path} (here: {here}). Please "
        "change the file by hand."
    ),
    "Es ist keine Änderung angegeben.": "No change is given.",
    "{name} lässt sich nicht im Browser ändern.": "{name} cannot be changed in the browser.",
    "{name}: ungültiger Wert.": "{name}: not a valid value.",
    "{path} ist nicht lesbar: {error}": "{path} is not readable: {error}",
    "{path} ließ sich nicht schreiben: {error}": "{path} could not be written: {error}",
    "[hardware] in {path} ist keine Tabelle.": "[hardware] in {path} is not a table.",
    "{path} ist anders aufgebaut als erwartet und bleibt unverändert. Bitte auf dem Pi von Hand "
    "ändern.": (
        "{path} is structured differently than expected and stays unchanged. Please change it "
        "by hand on the Pi."
    ),
    "ReifeOS läuft mit den neuen Komponenten.": "ReifeOS is running with the new components.",
    "Der Demo-Modus ist an.": "The demo mode is on.",
    "ReifeOS arbeitet mit der echten Hardware.": "ReifeOS works with the real hardware.",
    "Das Umschalten hat nicht geklappt: {reason:t} ReifeOS läuft wieder wie vorher.": (
        "Switching did not work: {reason} ReifeOS runs again as before."
    ),
    "Das Umschalten hat nicht geklappt: {reason:t} Auch so wie vorher startet ReifeOS nicht, "
    "bitte auf dem Pi nachsehen: journalctl -u reifeos": (
        "Switching did not work: {reason} ReifeOS does not start as before either, please look "
        "on the Pi: journalctl -u reifeos"
    ),
    "Im Demo-Modus geht das nicht. Bitte erst unter „Hardware“ ausschalten.": (
        "This is not possible in demo mode. Please switch it off under “Hardware” first."
    ),
    "der Demo-Modus ist an, bitte erst ausschalten": (
        "the demo mode is on, please switch it off first"
    ),
    "ReifeOS ist mit den neuen Komponenten nicht angelaufen: {reason:t} Die alten Komponenten "
    "gelten wieder.": (
        "ReifeOS did not start with the new components: {reason} The old components are back."
    ),
    "ReifeOS ist mit den neuen Komponenten nicht angelaufen: {reason:t} Auch mit den alten "
    "Komponenten startet ReifeOS nicht, bitte auf dem Pi nachsehen: journalctl -u reifeos": (
        "ReifeOS did not start with the new components: {reason} ReifeOS does not start with "
        "the old components either, please look on the Pi: journalctl -u reifeos"
    ),
    "{reason:t} Die alte Konfiguration ließ sich nicht zurückschreiben: {error}": (
        "{reason} The old configuration could not be written back: {error}"
    ),
    "{field:f} = {address} passt nicht zu {sensor}, möglich ist {choices}.": (
        "{field} = {address} does not fit {sensor}, possible is {choices}."
    ),
    "Das MiThermometer hat keine I2C-Adresse: external_sensor_address bitte weglassen.": (
        "The MiThermometer has no I2C address: please leave out external_sensor_address."
    ),
    "Innen- und Außensensor haben beide die I2C-Adresse {address}. Einer braucht eine andere "
    "Adresse (sensor_address bzw. external_sensor_address), wie bei Pi-Ager z. B. SHT3x-mod mit "
    "0x45.": (
        "The sensors in the cabinet and outside both have the I2C address {address}. One needs "
        "another address (sensor_address or external_sensor_address), as with Pi-Ager e.g. "
        "SHT3x-mod with 0x45."
    ),
    "Mit current_sensor = true ist Kanal 4 des MCP3204 der Stromsensor, wie bei Pi-Ager. Dann "
    "gehen höchstens 3 Fleischfühler (meat_probes = 3).": (
        "With current_sensor = true, channel 4 of the MCP3204 is the current sensor, as with "
        "Pi-Ager. Then there can be 3 meat probes at most (meat_probes = 3)."
    ),
    'Mit external_sensor_type = "mithermometer" fehlt mithermometer, der Name wie im '
    'Pi-Ager-Webinterface, z. B. mithermometer = "ATC_800BF3".': (
        'With external_sensor_type = "mithermometer", mithermometer is missing, the name as in '
        'the web interface of Pi-Ager, e.g. mithermometer = "ATC_800BF3".'
    ),
    "mithermometer = {name}: erwartet wird der Name wie im Pi-Ager-Webinterface (z. B. "
    "ATC_800BF3) oder die Bluetooth-Adresse (z. B. A4:C1:38:80:0B:F3).": (
        "mithermometer = {name}: the name as in the web interface of Pi-Ager is expected (e.g. "
        "ATC_800BF3), or the Bluetooth address (e.g. A4:C1:38:80:0B:F3)."
    ),
    "real_mithermometer = true braucht unter [hardware] external_sensor = true, "
    'external_sensor_type = "mithermometer" und mithermometer = "ATC_…".': (
        "real_mithermometer = true needs under [hardware] external_sensor = true, "
        'external_sensor_type = "mithermometer" and mithermometer = "ATC_…".'
    ),
    "trusted_proxies: {entry} ist keine IP-Adresse und kein Netz.": (
        "trusted_proxies: {entry} is neither an IP address nor a network."
    ),
    "erwartet besitzer/name eines GitHub-Repositorys": (
        "expected owner/name of a GitHub repository"
    ),
    # --- the API: updates ------------------------------------------------------------------------
    "Es läuft schon ein Update.": "An update is already running.",
    "ReifeOS {version} ist nicht neuer als {current}.": (
        "ReifeOS {version} is not newer than {current}."
    ),
    "Kein Update möglich: {reason:t}.": "No update possible: {reason}.",
    "ReifeOS läuft nicht aus einer installierten Version unter {path} (auf dem PC oder vor 0.8.0 "
    "installiert)": (
        "ReifeOS does not run from an installed version in {path} (on the PC, or installed "
        "before 0.8.0)"
    ),
    "{path} zeigt nicht auf die laufende Version {version}": (
        "{path} does not point to the running version {version}"
    ),
    "Erwartet eine Versionsnummer wie 0.8.1.": "A version number like 0.8.1 is expected.",
    "Das Update ließ sich nicht starten: {error}": "The update could not be started: {error}",
    "Update wird vorbereitet": "Preparing the update",
    "Prüfe {file}": "Checking {file}",
    "Lade ReifeOS {version} ({size:n} MB)": "Loading ReifeOS {version} ({size} MB)",
    "Installiere ReifeOS {version} neben {old}": "Installing ReifeOS {version} next to {old}",
    "ReifeOS {version} prüft die Konfiguration": "ReifeOS {version} checks the configuration",
    "Halte ReifeOS {old} an und sichere die Datenbank": (
        "Stopping ReifeOS {old} and copying the database"
    ),
    "ReifeOS {version} bringt die Datenbank auf den Stand": (
        "ReifeOS {version} brings the database up to date"
    ),
    "Schalte auf ReifeOS {version} um": "Switching to ReifeOS {version}",
    "Starte ReifeOS {version} und prüfe, ob es läuft": (
        "Starting ReifeOS {version} and checking whether it runs"
    ),
    "Fehler: {reason:t}. Stelle ReifeOS {old} wieder her": (
        "Error: {reason}. Restoring ReifeOS {old}"
    ),
    "Die Datenbank {path} fehlt": "The database {path} is missing",
    "Die Datenbank ließ sich nicht sichern: {error:t}": (
        "The database could not be copied: {error}"
    ),
    "Die Datenbank lässt sich nicht öffnen: {error}": "The database cannot be opened: {error}",
    "Die Sicherung {path} ist fehlerhaft: {error}": "The copy {path} is faulty: {error}",
    "Die Sicherung ließ sich nicht zurückspielen: {error}": (
        "The copy could not be restored: {error}"
    ),
    "Die Datenbank hat Schema-Version {current}, diese ReifeOS-Version kennt nur bis {latest}. "
    "Bitte die passende ReifeOS-Version installieren.": (
        "The database has schema version {current}, this ReifeOS version only knows up to "
        "{latest}. Please install the matching ReifeOS version."
    ),
    # --- uploaded languages --------------------------------------------------------------------
    "In diesem Paket fehlt die Oberfläche, darum gibt es keine Sprachdateien.": (
        "This package lacks the interface, so there are no language files."
    ),
    "Diese Sprache ist nicht hochgeladen.": "This language is not uploaded.",
    "Die Sprache „{code}“ gibt es nicht.": "There is no language “{code}”.",
    "„{name}“ ist die Systemsprache. Bitte dort erst eine andere wählen.": (
        "“{name}” is the system language. Please choose another one there first."
    ),
    "Mehr als {count} Sprachen gehen nicht.": "More than {count} languages are not possible.",
    "Die Datei ist größer als {size} MB.": "The file is larger than {size} MB.",
    "Die Datei ist kein Text in UTF-8.": "The file is not a text in UTF-8.",
    "Die Datei ist kein gültiges JSON, Zeile {line}, Spalte {column}: {error}": (
        "The file is not valid JSON, line {line}, column {column}: {error}"
    ),
    "Das ist keine Sprachdatei von ReifeOS.": "This is not a language file of ReifeOS.",
    "Die Sprachdatei ist für eine neuere Version von ReifeOS.": (
        "The language file is for a newer version of ReifeOS."
    ),
    "Das Kürzel der Sprache („language“) fehlt oder ist ungültig. Beispiele: fr, nl, pt-BR.": (
        "The code of the language (“language”) is missing or not valid. Examples: fr, nl, pt-BR."
    ),
    "Deutsch und Englisch sind eingebaut und bleiben, wie sie sind.": (
        "German and English are built in and stay as they are."
    ),
    "Der Name der Sprache („name“) fehlt oder ist länger als {count} Zeichen.": (
        "The name of the language (“name”) is missing or longer than {count} characters."
    ),
    "In der Sprachdatei fehlt die Liste „texts“.": "The language file lacks the list “texts”.",
    "In der Datei ist kein brauchbarer Text übersetzt.": (
        "The file has no usable translation of any text."
    ),
    "Die Übersetzung ist kein Text.": "The translation is not a text.",
    "Der Platzhalter „{name}“ fehlt.": "The placeholder “{name}” is missing.",
    "Den Platzhalter „{name}“ gibt es in diesem Text nicht.": (
        "This text has no placeholder “{name}”."
    ),
    "Geschweifte Klammern stehen nur um Platzhalter.": (
        "Curly brackets are only for placeholders."
    ),
    "Hier stehen {count} Formen, getrennt durch „ | “.": (
        "There are {count} forms here, separated by “ | ”."
    ),
    "Hier steht die Zahl 1.234,5 so, wie man sie in der Sprache schreibt.": (
        "Here is the number 1,234.5 as it is written in the language."
    ),
    "Hier steht das Datum 31.12.2026 so, wie man es in der Sprache schreibt, nur mit Ziffern.": (
        "Here is the date Dec 31, 2026 as it is written in the language, with digits only."
    ),
    # --- values that are not valid: last, they fit many texts ------------------------------------
    "Value error, {problem:t}": "{problem}",
    "{field:f}: {problem:t}": "{field}: {problem}",
}
"""Every other text: reasons, places and titles inside events, and the errors of the API."""
