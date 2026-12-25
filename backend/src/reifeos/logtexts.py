# SPDX-License-Identifier: GPL-3.0-only
"""What the service writes into its log, in German.

In the code a log line is English, as ``logger.info("Relay %s %s (%s)", ...)``; here is its
German for the system language (:mod:`reifeos.logsetup` puts it in when a line is written).
The values keep their order. ``%t`` instead of ``%s`` is a value with a German word of its own
in :data:`WORDS`, e.g. the name of a relay.

``tests/test_logtexts.py`` finds every line in the code that has no German here.
"""

from typing import Final

WORDS: Final = {
    "on": "an",
    "off": "aus",
    "started": "gestartet",
    "stopped": "angehalten",
    "open": "offen",
    "closed": "geschlossen",
    "ok": "in Ordnung",
    "low": "schwach",
    "failed": "ausgefallen",
    "broken": "kaputt",
    "timer": "Zeitgeber",
    # relays
    "cooling": "Kühlung",
    "heating": "Heizung",
    "humidifier": "Befeuchter",
    "dehumidifier": "Entfeuchter",
    "circulation_fan": "Umluft",
    "exhaust_fan": "Abluft",
    "light": "Licht",
    "uv": "UV-Licht",
    # why a relay switched, and who started or stopped the control
    "startup": "Start",
    "shutdown": "Ende",
    "control": "Regelung",
    "switch": "Schalter",
    "safe_state": "sicherer Zustand",
    "light_button": "Licht-Taste",
    "timelapse": "Timelapse",
    "display": "Display",
    "api": "Browser",
    "command": "Kommandozeile",
    # sensors
    "climate": "Klimasensor",
    "climate_external": "Außensensor",
    "meat_probes": "Fleischfühler",
    "scale_1": "Waage 1",
    "scale_2": "Waage 2",
    "current_sensor": "Stromsensor",
    "inputs": "Schalter und USV",
    # channels
    "email": "E-Mail",
    "pushover": "Pushover",
    "telegram": "Telegram",
    "openwa": "WhatsApp",
    "webpush": "Browser-Push",
    "mqtt": "MQTT",
    # networks
    "wifi": "WLAN",
    "hotspot": "Hotspot",
    # settings
    "no timer settings": "keine Einstellungen",
}
"""The words the code uses for these things, in German."""

GERMAN: Final = {
    # --- the service (service, cli, supervisor, database) --------------------------------
    "ReifeOS %s starting (hardware: %s, data: %s)": "ReifeOS %s startet (Hardware: %s, Daten: %s)",
    "ReifeOS ready": "ReifeOS ist bereit",
    "ReifeOS stopped": "ReifeOS ist beendet",
    "Stop requested, shutting down": "Ende angefordert, ReifeOS fährt herunter",
    "Cannot start: %s": "Start nicht möglich: %s",
    "No password is set yet, the API only allows setting it: POST /api/auth/setup "
    "(see /api/docs) or on the Pi: sudo -u reifeos reifeos password": (
        "Es gibt noch kein Passwort, die API erlaubt nur, eines zu setzen: POST "
        "/api/auth/setup (siehe /api/docs) oder auf dem Pi: sudo -u reifeos reifeos password"
    ),
    "systemd watchdog active, ping every %.1f s": "systemd-Watchdog aktiv, Meldung alle %.1f s",
    "The control is stopped; start it with: reifeos control start": (
        "Die Regelung ist angehalten; starten mit: reifeos control start"
    ),
    "%s; the defaults apply": "%s; es gelten die Vorgaben",
    "Climate control: mode %d, %.1f °C, %.0f %% (settings from %s)": (
        "Klimaregelung: Betriebsart %d, %.1f °C, %.0f %% (Einstellungen von %s)"
    ),
    "No timers, the fans run only for the climate control, light and UV light stay off: %s": (
        "Keine Timer, die Lüfter laufen nur für die Klimaregelung, Licht und UV-Licht bleiben "
        "aus: %t"
    ),
    "No defrosting: %s": "Kein Abtauen: %s",
    "The compressor is not checked: %s": "Der Kompressor wird nicht geprüft: %s",
    "No current sensor configured, the compressor is not checked": (
        "Kein Stromsensor eingerichtet, der Kompressor wird nicht geprüft"
    ),
    "Could not store where the aging program is": (
        "Der Stand des Reifeprogramms ließ sich nicht speichern"
    ),
    "Notifications: %s": "Benachrichtigungen: %t",
    "sd_notify(%s) failed: %s": "sd_notify(%s) fehlgeschlagen: %s",
    "Shutdown requested (%s)": "Herunterfahren angefordert (%s)",
    "Could not request the shutdown (%s): %s": (
        "Das Herunterfahren ließ sich nicht anfordern (%s): %s"
    ),
    "Task %s ended unexpectedly, restarting in %.0f s": (
        "Aufgabe %s ist unerwartet zu Ende, neuer Start in %.0f s"
    ),
    "Task %s crashed, restarting in %.0f s": "Aufgabe %s ist abgestürzt, neuer Start in %.0f s",
    "Database %s migrated to schema version %d": "Datenbank %s auf Schema-Version %d gebracht",
    "Database %s at schema version %d": "Datenbank %s hat Schema-Version %d",
    "Applying migration %04d_%s": "Führe Migration %04d_%s aus",
    "The demo mode begins, its data are in %s": "Der Demo-Modus beginnt, seine Daten sind in %s",
    "The demo mode goes on, its data are in %s": (
        "Der Demo-Modus geht weiter, seine Daten sind in %s"
    ),
    "The demo mode is over, its data are removed": (
        "Der Demo-Modus ist zu Ende, seine Daten sind gelöscht"
    ),
    "Could not remove the data of the demo mode: %s": (
        "Die Daten des Demo-Modus ließen sich nicht löschen: %s"
    ),
    # --- measuring, switching, events ----------------------------------------------------
    "Measured climate=%s external=%s meat=%s weights=%s current=%s": (
        "Gemessen: Klima=%s außen=%s Fleisch=%s Gewicht=%s Strom=%s"
    ),
    "Waiting for %s: %s": "Warte auf %t: %s",
    "Reading %s failed: %s": "%t nicht lesbar: %s",
    "No measurement for %.0f s": "Seit %.0f s keine Messung",
    "Control started (%s)": "Regelung gestartet (%t)",
    "Control stopped (%s)": "Regelung angehalten (%t)",
    "Relay %s %s (%s)": "Relais %t %t (%t)",
    "Could not store relay changes %s": "Relaiswechsel ließen sich nicht speichern: %s",
    "Event %s: %s %s": "Ereignis %s: %s %s",
    "Could not store event %s": "Das Ereignis %s ließ sich nicht speichern",
    "Listener %r failed on event %s": "Empfänger %r ist am Ereignis %s gescheitert",
    "Could not store that the control was %s": (
        "Dass die Regelung %t wurde, ließ sich nicht speichern"
    ),
    "Too many alarms at once, %s dropped": "Zu viele Alarme auf einmal, %s verworfen",
    "Buzzer: %s": "Summer: %s",
    "Shutdown requested, but not possible here (simulator)": (
        "Herunterfahren angefordert, hier aber nicht möglich (Simulator)"
    ),
    "UPS battery low: shutting down in %.0f s": "USV-Akku schwach: Herunterfahren in %.0f s",
    "New phases of %r not taken: %s": "Neue Phasen von %r nicht übernommen: %s",
    "Phase %d of %r not applied: %s": "Phase %d von %r nicht übernommen: %s",
    # --- hardware ------------------------------------------------------------------------
    "%s: packets in the format Custom again": "%s: wieder Pakete im Format Custom",
    "No packet from the %s for %.0f s, scanning anew": ("Kein Paket vom %s seit %.0f s, suche neu"),
    "Bluetooth scan for the %s runs again": "Bluetooth-Suche nach dem %s läuft wieder",
    "Bluetooth scan for the %s started": "Bluetooth-Suche nach dem %s gestartet",
    "Bluetooth scan for the %s failed, trying again: %s": (
        "Bluetooth-Suche nach dem %s fehlgeschlagen, neuer Versuch: %s"
    ),
    "Simulator: switch %s, UPS battery %s, power %s, humidifier %s, compressor %s": (
        "Simulator: Schalter %t, USV-Akku %t, Strom %t, Befeuchter %t, Kompressor %s"
    ),
    "Simulator control file %s: %s": "Steuerdatei des Simulators %s: %s",
    "Simulator control file ignored: %s": "Steuerdatei des Simulators ignoriert: %s",
    "Serial port %s lost: %s": "Serielle Schnittstelle %s verloren: %t",
    "Webcam %s busy, trying again in %.1f s": "Webcam %s ist belegt, neuer Versuch in %.1f s",
    "Webcam on %s": "Webcam an %s",
    "No webcam picture: %s": "Kein Bild von der Webcam: %s",
    # --- display -------------------------------------------------------------------------
    "No climate settings, the display cannot change the setpoints": (
        "Keine Klimaeinstellungen, das Display kann die Sollwerte nicht ändern"
    ),
    "Setpoints from the display: %g °C, %g %%, mode %d": (
        "Sollwerte vom Display: %g °C, %g %%, Betriebsart %d"
    ),
    "Setpoints from the display not saved: %s": "Sollwerte vom Display nicht gespeichert: %s",
    "Display: setpoints %r are not numbers, nothing saved": (
        "Display: Sollwerte %r sind keine Zahlen, nichts gespeichert"
    ),
    "Display event %s": "Ereignis vom Display: %s",
    "Button %d touched on page %d": "Taste %d auf Seite %d berührt",
    "Light turned %s on the display": "Licht am Display geschaltet: %t",
    "Light turned on on the display": "Licht am Display eingeschaltet",
    "Light turned off on the display": "Licht am Display ausgeschaltet",
    "Light turned off after 10 minutes": "Licht nach 10 Minuten ausgeschaltet",
    "Drawing the display from the start": "Zeichne das Display von vorn",
    "Display: light timeout not shown: %s": "Display: Ablauf der Lichtzeit nicht gezeigt: %s",
    "Display: %s not handled: %s": "Display: %t nicht verarbeitet: %s",
    "Display found on %s": "Display an %s gefunden",
    "No display on %s (%s), trying again every %.0f s": (
        "Kein Display an %s (%s), neuer Versuch alle %.0f s"
    ),
    "Display does not answer: %s": "Das Display antwortet nicht: %s",
    "Display answers again": "Das Display antwortet wieder",
    "Display answers again, firmware %s": "Das Display antwortet wieder, Firmware %s",
    "Display not found again after the firmware upload: %s": (
        "Display nach dem Übertragen der Firmware nicht wiedergefunden: %s"
    ),
    "The firmware in the display is from another ReifeOS version, showing Pi-Ager's pages "
    "until it is sent again": (
        "Die Firmware im Display ist von einer anderen ReifeOS-Version, bis zum nächsten "
        "Übertragen kommen Pi-Agers Seiten"
    ),
    "Display sleeps: %s": "Display schläft: %s",
    'Display sleeps, "%s" not set': "Display schläft, „%s“ nicht gesetzt",
    "Display %s, firmware %s, serial number %s, flash %s, address %s, %d baud": (
        "Display %s, Firmware %s, Seriennummer %s, Flash %s, Adresse %s, %d Baud"
    ),
    "Firmware upload failed": "Übertragen der Firmware fehlgeschlagen",
    "About to upload %d bytes": "Übertrage %d Bytes",
    "Reconnecting at new baud rate: %d": "Verbinde neu mit %d Baud",
    "Device is ready to accept upload": "Das Display nimmt die Firmware an",
    "Uploaded: %d %%": "Übertragen: %d %%",
    "Successfully uploaded %d bytes": "%d Bytes übertragen",
    "Additional sleep configuration failed: %s": (
        "Weitere Einstellungen zum Schlafen fehlgeschlagen: %s"
    ),
    "Successfully connected to the display": "Mit dem Display verbunden",
    "Connecting: %s, baud: %s": "Verbinde: %s, Baud: %s",
    "Baud %d did not work": "%d Baud haben nicht funktioniert",
    "Baud %s not supported: %s": "%s Baud gibt es hier nicht: %s",
    "No valid reply on %d baud. Closing connection": (
        "Keine gültige Antwort bei %d Baud, schließe die Verbindung"
    ),
    "Wrong reply %r to connect attempt": "Falsche Antwort %r beim Verbinden",
    "Reconnecting to the display": "Verbinde neu mit dem Display",
    "Reconnecting to the display failed": "Neu verbinden mit dem Display fehlgeschlagen",
    "Display start-up handling failed: %s": "Einrichten nach dem Start des Displays scheiterte: %s",
    "Display answered %s, trying once more": "Das Display antwortete %s, noch ein Versuch",
    "Late answer from the display thrown away: %r": "Späte Antwort des Displays verworfen: %r",
    'Display command "%s" timeout': "Das Display hat „%s“ nicht rechtzeitig beantwortet",
    "Event %s": "Ereignis %s",
    "Flushing message: %s": "Verwerfe Nachricht: %s",
    "Handle event: %s": "Verarbeite Ereignis: %s",
    "Other event: 0x%02x": "Anderes Ereignis: 0x%02x",
    "Junk received. Dropped bytes %s": "Unlesbares empfangen, Bytes verworfen: %s",
    "Unknown data received: %s": "Unbekannte Daten empfangen: %s",
    "received: %s": "empfangen: %s",
    "sent: %s": "gesendet: %s",
    # --- API -----------------------------------------------------------------------------
    "API on port %d, documentation: http://%s:%d/api/docs": (
        "API auf Port %d, Beschreibung: http://%s:%d/api/docs"
    ),
    "The API listens now on port %d": "Die API ist jetzt auf Port %d erreichbar",
    "%s %s: database error: %s": "%s %s: Fehler der Datenbank: %s",
    "Login of %s from %s": "Anmeldung von %s, Adresse %s",
    "Wrong password from %s": "Falsches Passwort, Adresse %s",
    "Live connection from another site refused: %s": (
        "Live-Verbindung von einer fremden Seite abgelehnt: %s"
    ),
    "Live connection too slow, closed": "Live-Verbindung zu langsam, getrennt",
    "Live connection took no message for %.0f s, closed": (
        "Live-Verbindung nahm %.0f s lang nichts an, getrennt"
    ),
    "No web interface in %s, only the API is served": (
        "Keine Oberfläche in %s, es gibt nur die API"
    ),
    # --- backup --------------------------------------------------------------------------
    "Backup: copying the database": "Backup: kopiere die Datenbank",
    "Backup: packing %s": "Backup: packe %s",
    "Backup: checking %s": "Backup: prüfe %s",
    "Backup: storing %d bytes on %s": "Backup: speichere %d Bytes auf %s",
    "Backup failed": "Backup gescheitert",
    "Stored backup settings are invalid, using none: %s": (
        "Die gespeicherten Backup-Einstellungen sind ungültig, es gelten keine: %s"
    ),
    "The stored login of the backup's share is invalid, using none": (
        "Die gespeicherte Anmeldung für die Freigabe des Backups ist ungültig, es gilt keine"
    ),
    "Cannot read the login of the backup's share: %s": (
        "Die Anmeldung für die Freigabe des Backups ist nicht lesbar: %s"
    ),
    "Checking %s": "Prüfe %s",
    "Storing backup %s on %s": "Speichere Backup %s auf %s",
    "Backup %s stored, %d bytes, %d old ones deleted": (
        "Backup %s gespeichert, %d Bytes, %d alte gelöscht"
    ),
    "umount failed (%s), unmounting lazily": "umount fehlgeschlagen (%s), hänge verzögert aus",
    "Could not delete the test file %s: %s": "Die Testdatei %s ließ sich nicht löschen: %s",
    "Could not delete the old backup %s: %s": "Das alte Backup %s ließ sich nicht löschen: %s",
    "Listing the backups on %s": "Liste die Backups auf %s auf",
    "Only the newest %d of %d backups listed": "Nur die neuesten %d von %d Backups aufgelistet",
    "Fetching backup %s from %s": "Hole Backup %s von %s",
    "Backup %s fetched, %d bytes": "Backup %s geholt, %d Bytes",
    "Cannot resolve %s: %s": "%s ist im Netz nicht zu finden: %s",
    "Mounting %s at %s failed: %s": "Einhängen von %s über %s fehlgeschlagen: %s",
    # --- restoring a backup --------------------------------------------------------------
    "Not a readable backup: %s": "Kein lesbares Backup: %s",
    "Passing over %r in the backup": "Übergehe %r im Backup",
    "Backup not usable: %s": "Backup nicht brauchbar: %s",
    "Checking the backup failed": "Prüfen des Backups fehlgeschlagen",
    "The database in the backup is not usable: %s": (
        "Die Datenbank im Backup ist nicht brauchbar: %s"
    ),
    "The database in the backup is damaged: %s": "Die Datenbank im Backup ist beschädigt: %s",
    "The access data in the backup are not usable: %s": (
        "Die Zugangsdaten im Backup sind nicht brauchbar: %s"
    ),
    "The configuration in the backup is not usable: %s": (
        "Die Konfiguration im Backup ist nicht brauchbar: %s"
    ),
    "The configuration in the backup has another %s": (
        "Die Konfiguration im Backup hat einen anderen Wert für %s"
    ),
    "Putting back a backup started (unit %s)": "Einspielen eines Backups gestartet (Unit %s)",
    "Restore %s: %s": "Einspielen %s: %s",
    "Restore failed": "Einspielen fehlgeschlagen",
    "Restore failed after stopping the service": (
        "Einspielen nach dem Anhalten des Dienstes fehlgeschlagen"
    ),
    "The database that goes is not in order: %s": (
        "Die bisherige Datenbank ist nicht in Ordnung: %s"
    ),
    "Nothing taken over from the database that goes: %s": (
        "Aus der bisherigen Datenbank wurde nichts übernommen: %s"
    ),
    "Could not note that the restore was taken back: %s": (
        "Dass das Einspielen zurückgenommen ist, ließ sich nicht festhalten: %s"
    ),
    # --- timelapse -----------------------------------------------------------------------
    "Stored timelapse settings are invalid, the defaults apply: %s": (
        "Die gespeicherten Timelapse-Einstellungen sind ungültig, es gelten die Vorgaben: %s"
    ),
    "Timelapse settings: %s": "Timelapse-Einstellungen: %s",
    "Timelapse %r deleted (%d pictures)": "Timelapse %r gelöscht (%d Bilder)",
    "The pictures of %d timelapse(s) are gone: %s": "Die Bilder von %d Timelapse(s) fehlen: %s",
    "No picture for timelapse %r: %s": "Kein Bild für Timelapse %r: %s",
    # --- messages and MQTT ---------------------------------------------------------------
    "Message %s sent on %s": "Nachricht %s verschickt über %t",
    "Message %s not sent on %s (attempt %d of %d): %s": (
        "Nachricht %s nicht verschickt über %t (Versuch %d von %d): %s"
    ),
    "%s is no longer set up, %s not sent": "%t ist nicht mehr eingerichtet, %s nicht verschickt",
    "Sending %s on %s failed": "Verschicken von %s über %t fehlgeschlagen",
    "Too many messages waiting for %s, %s dropped": (
        "Zu viele Nachrichten warten auf %t, %s verworfen"
    ),
    "Test message sent on %s": "Testnachricht verschickt über %t",
    "Test message not sent on %s: %s": "Testnachricht nicht verschickt über %t: %s",
    "Browser push: %s has a new subscription": "Browser-Push: %s ist neu angemeldet",
    "Browser push: %s no longer takes messages, removed": (
        "Browser-Push: %s nimmt keine Nachrichten mehr an, entfernt"
    ),
    "Browsers that are gone stay on the list: %s": (
        "Browser, die es nicht mehr gibt, bleiben in der Liste: %s"
    ),
    "Browser push to %s failed": "Browser-Push an %s fehlgeschlagen",
    "%s failed (exit %s): %s": "%s fehlgeschlagen (Ende mit %s): %s",
    "%s could be read by others (mode %o), now only by the service": (
        "%s war für andere lesbar (Rechte %o), jetzt nur noch für den Dienst"
    ),
    "Writing the access data anew: %s": "Schreibe die Zugangsdaten neu: %s",
    "MQTT: connecting to %s:%d, topics %s/...": "MQTT: verbinde mit %s:%d, Topics %s/...",
    "MQTT: connected to %s": "MQTT: verbunden mit %s",
    "MQTT: connected to %s again": "MQTT: wieder verbunden mit %s",
    "MQTT %s: %s, paho tries again": "MQTT %s: %s, paho versucht es weiter",
    # --- network -------------------------------------------------------------------------
    "Network watch: %s": "Netzwächter: %s",
    "Nobody in the hotspot: trying the known WLANs again": (
        "Niemand im Hotspot: versuche wieder die bekannten WLANs"
    ),
    "Back in a network after the hotspot": "Nach dem Hotspot wieder in einem Netz",
    "Switching the WLAN on": "Schalte das WLAN ein",
    "%s is still unavailable after switching the WLAN on": (
        "%s ist nach dem Einschalten des WLANs weiter nicht verfügbar"
    ),
    "Network (%s): %s": "Netzwerk (%t): %s",
    "Setting the WLAN country to %s": "Stelle das WLAN-Land auf %s",
    "WLAN profile written for %r": "WLAN-Profil für %r geschrieben",
    "WLAN profile %r deleted": "WLAN-Profil %r gelöscht",
    "Hotspot profile written for %r": "Hotspot-Profil für %r geschrieben",
    "%s: %s failed: %s": "%t: %s fehlgeschlagen: %s",
    "Could not keep the WLAN search: %s": "Die WLAN-Suche ließ sich nicht merken: %s",
    "Could not note the result: %s": "Das Ergebnis ließ sich nicht festhalten: %s",
    "%s did not come: %s": "%s kam nicht zustande: %s",
    "No WLAN search before the hotspot: %s": "Keine WLAN-Suche vor dem Hotspot: %s",
    "Could not restore the profile before: %s": (
        "Das vorige Profil ließ sich nicht wiederherstellen: %s"
    ),
    # --- system helper -------------------------------------------------------------------
    "ReifeOS system helper %s ready": "Der ReifeOS-Systemhelfer %s ist bereit",
    "Idle, ending": "Nichts zu tun, beende mich",
    "There is no user %s, only root may use the helper": (
        "Den Benutzer %s gibt es nicht, nur root darf den Systemhelfer benutzen"
    ),
    "Unreadable request: %s": "Unlesbare Anfrage: %s",
    "Refused a request from user id %s": "Anfrage von Benutzer-ID %s abgelehnt",
    "Request failed": "Anfrage gescheitert",
    "Action %s": "Aktion %s",
    "Action %s refused: %s": "Aktion %s abgelehnt: %s",
    "Action %s failed": "Aktion %s gescheitert",
    "Finishing an action failed": "Der Abschluss einer Aktion ist gescheitert",
    "Answer not sendable: %s": "Antwort lässt sich nicht senden: %s",
    "Could not answer: %s": "Antworten nicht möglich: %s",
    "Running %s": "Führe %s aus",
    "[%s] changed: %s": "[%s] geändert: %s",
    "The service did not start with the new parts: %s": (
        "Der Dienst startete mit den neuen Komponenten nicht: %s"
    ),
    "Could not give %s its owner back": "Der Besitzer von %s ließ sich nicht wiederherstellen",
    "Clock set, moved by %+.0f s": "Uhr gestellt, um %+.0f s",
    "Could not switch NTP on again: %s": "NTP ließ sich nicht wieder einschalten: %s",
    "Time zone set to %s": "Zeitzone auf %s gestellt",
    "systemctl %s": "systemctl %s",
    "systemctl %s failed: %s": "systemctl %s fehlgeschlagen: %s",
    # --- uploaded languages --------------------------------------------------------------
    "Uploaded languages not loaded: %s": "Hochgeladene Sprachen nicht geladen: %s",
    "Could not load the uploaded languages": ("Die hochgeladenen Sprachen ließen sich nicht laden"),
    # --- updates -------------------------------------------------------------------------
    "Update to %s started (unit %s)": "Update auf %s gestartet (Unit %s)",
    "Update %s: %s": "Update %s: %s",
    "Update failed": "Update fehlgeschlagen",
    "Update failed after stopping the service": (
        "Update nach dem Anhalten des Dienstes fehlgeschlagen"
    ),
    "Going back: %s failed": "Weg zurück: %s fehlgeschlagen",
    "Removed ReifeOS %s": "ReifeOS %s entfernt",
    "Removed ReifeOS %s to make room": "ReifeOS %s entfernt, um Platz zu schaffen",
    "Removed the unfinished ReifeOS %s": "Das unfertige ReifeOS %s entfernt",
    "Removed %s, which the new version added": "%s entfernt, das kam mit der neuen Version",
    "Removed %s (versions before 0.8.0)": "%s entfernt (Versionen vor 0.8.0)",
    "Could not tidy up the old versions: %s": (
        "Die alten Versionen ließen sich nicht aufräumen: %s"
    ),
    "GitHub gives no checksum for %s, only its size is checked": (
        "GitHub nennt keine Prüfsumme für %s, geprüft wird nur die Größe"
    ),
    "Could not write %s: %s": "%s ließ sich nicht schreiben: %s",
    "%s is not readable: %s": "%s ist nicht lesbar: %s",
    "Looking for a new version: %s": "Suche nach einer neuen Version: %s",
    "Only the text of release %s is shown: %s": "Nur der Text des Releases %s wird gezeigt: %s",
    "No English notes for %s: %s": "Keine englischen Neuerungen zu %s: %s",
}
"""Template of the code to template in German, with the same conversions."""
