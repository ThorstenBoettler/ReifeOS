# SPDX-License-Identifier: GPL-3.0-only
"""The English of the event texts, see :mod:`reifeos.translate` for the placeholders.

A text that changes gets a new entry and the old one stays: events with it are still in the
databases (those are marked with the last version that wrote them). The first template that
fits counts, so a longer text stands before a shorter one that would swallow it.
"""

from typing import Final

EVENTS: Final[dict[str, dict[str, str]]] = {
    # --- the service -----------------------------------------------------------------------
    "service_started": {"ReifeOS {version} gestartet.": "ReifeOS {version} started."},
    "service_stopped": {"ReifeOS beendet.": "ReifeOS stopped."},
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
        "WLAN „{ssid}“ gewählt (im Browser).": "Wi-Fi “{ssid}” chosen (in the browser).",
        "WLAN „{ssid}“ vergessen (im Browser).": "Wi-Fi “{ssid}” forgotten (in the browser).",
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
    "clock_set": {
        "Uhr auf {time:d} gestellt (im Browser).": "Clock set to {time} (in the browser).",
        "Zeitzone {zone} eingestellt (im Browser).": "Time zone set to {zone} (in the browser).",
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
    "Backup gespeichert": "Backup saved",
    "Backup gescheitert": "Backup failed",
    "Timelapse ohne neues Bild": "Timelapse without a new picture",
    "Neue ReifeOS-Version": "New ReifeOS version",
    "Update installiert": "Update installed",
    "Update fehlgeschlagen": "Update failed",
    "Update zurückgenommen": "Update rolled back",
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
}
"""Texts inside others: reasons, places, titles."""
