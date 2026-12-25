# Schnittstellen

[Technische Dokumentation](README.md) › Schnittstellen

ReifeOS spricht nach außen über vier Wege:

| Weg | Wofür | Abschnitt |
| --- | --- | --- |
| HTTP-API unter `/api/…` | alles, was die Oberfläche kann, auch für eigene Skripte | [HTTP-API](#http-api) |
| WebSocket `/api/live` | der aktuelle Stand, sobald er sich ändert | [Live-Daten](#live-daten) |
| MQTT | Messwerte und Ereignisse für ioBroker, Home Assistant und andere | [MQTT](#mqtt) |
| Benachrichtigungen | E-Mail, Pushover, Telegram, WhatsApp, Browser-Push | [Benachrichtigungen](#benachrichtigungen) |

Dazu kommen Dateien zum Weitergeben: das [Reifeprogramm](../reifeprogramm-datei.md) und die
[Sprachdatei](../sprachdatei.md).

## HTTP-API

Der Dienst antwortet auf Port 8080 (`[api] port`). Zwei Seiten beschreiben jeden Endpunkt mit allen
Feldern, sie entstehen aus dem Code und stimmen darum immer:

- `http://<Pi>:8080/api/docs` zum Lesen und Ausprobieren. Die Seite lädt ihre Darstellung aus dem
  Internet, das Gerät mit dem Browser muss also online sein.
- `http://<Pi>:8080/api/openapi.json` für Programme. Dieselbe Datei liegt im Repo unter
  [`frontend/openapi.json`](../../frontend/openapi.json), aus ihr entstehen die Typen der Oberfläche.

### Anmelden

`POST /api/auth/login` mit Name und Passwort setzt das Cookie `reifeos_session`. Jede weitere Anfrage
schickt es mit. Solange es nur einen Benutzer gibt, genügt das Passwort. Welche Rolle ein Endpunkt braucht,
steht in den [Tabellen unten](#alle-endpunkte), was die Rollen bedeuten, unter
[Sicherheit](sicherheit.md#rollen).

```bash
curl -c cookies.txt -H 'Content-Type: application/json' \
  -d '{"name": "admin", "password": "…"}' http://reifeos.local:8080/api/auth/login
curl -b cookies.txt http://reifeos.local:8080/api/status
```

### Antworten bei Fehlern

| Code | Bedeutung |
| ---: | --- |
| 401 | nicht angemeldet, oder die Sitzung ist abgelaufen |
| 403 | die Rolle reicht nicht |
| 404 | gibt es nicht |
| 409 | geht gerade nicht, zum Beispiel ein zweites Programm starten |
| 422 | ein Wert ist ungültig; es wurde nichts gespeichert |
| 429 | zu viele falsche Passwörter, `Retry-After` nennt die Wartezeit |
| 500 | die Datenbank meldet einen Fehler; es wurde nichts geändert |
| 502 | das Betriebssystem oder ein anderer Server hat abgelehnt, der Grund steht dabei |
| 503 | ein Teil fehlt hier, zum Beispiel der Systemhelfer am PC oder die Webcam |

Der Grund steht als Text in der Antwort: `{"detail": "…", "detail_en": "…"}`. Bei 422 kann `detail` auch
eine Liste sein, ein Eintrag je ungültigem Wert mit `msg` und `msg_en`.

### Sprache der Texte

Texte des Dienstes kommen auf Deutsch, das Feld daneben mit der Endung `_en` enthält die englische
Fassung. Nutzt der Browser eine hochgeladene Sprache, nennt er sie im Cookie `reifeos_language`, und die
`_en`-Felder enthalten dann diese.

### Einstellungen ändern

`PATCH /api/settings` ändert nur, was in der Anfrage steht. Alles wird geprüft und zusammen gespeichert,
oder gar nichts. Listen wie die Abweichungstabelle ersetzt man als Ganzes.

```bash
curl -b cookies.txt -X PATCH -H 'Content-Type: application/json' \
  -d '{"climate": {"setpoint_temperature": 13}}' http://reifeos.local:8080/api/settings
```

Mit `"program_phase": true` gilt der neue Sollwert auch für die laufende Phase des Programms.

### Verlauf abfragen

`GET /api/history/measurements` und `GET /api/history/relays` nehmen `start` und `end` in
Unix-Sekunden und `points`. Mehr als `points` Werte je Reihe schickt der Dienst nicht, er fasst den
Zeitraum zu Mittelwerten zusammen. So bleibt auch ein Jahr klein genug für ein Handy.

## Alle Endpunkte

Die Rolle ist die niedrigste, die reicht: Was ein Viewer darf, dürfen User und Admin auch.

### Anmeldung

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/auth` | ohne Anmeldung | Ist ein Passwort gesetzt, und wer ist hier angemeldet? |
| `POST /api/auth/login` | ohne Anmeldung | Anmelden |
| `POST /api/auth/logout` | Viewer | Abmelden |
| `PUT /api/auth/password` | Viewer | Eigenes Passwort ändern |
| `POST /api/auth/setup` | ohne Anmeldung | Passwort beim ersten Start setzen und anmelden |

### Benutzer

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/users` | Admin | Alle Benutzer |
| `POST /api/users` | Admin | Benutzer anlegen |
| `PATCH /api/users/{user_id}` | Admin | Namen, Rolle oder Passwort eines Benutzers ändern |
| `DELETE /api/users/{user_id}` | Admin | Benutzer löschen |

### Betrieb

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `PUT /api/control` | User | Regelung starten oder anhalten |
| `PUT /api/control/light` | User | Licht von Hand einschalten oder der Zeitsteuerung zurückgeben |
| `GET /api/live/view` | Viewer | Seite zum Ausprobieren der Live-Daten |
| `GET /api/status` | Viewer | Messwerte, Relais, Störungen und laufendes Programm |

### Einstellungen

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/settings` | Viewer | Alle Einstellungen der Regelung, wie sie gelten |
| `PATCH /api/settings` | User | Einstellungen ändern |

### Reifeprogramme

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/program-run` | Viewer | Das laufende Reifeprogramm, sonst das zuletzt beendete |
| `POST /api/program-run` | User | Reifeprogramm starten |
| `DELETE /api/program-run` | User | Laufendes Reifeprogramm anhalten |
| `GET /api/program-runs` | Viewer | Alle Reifeprozesse, der neueste zuerst |
| `GET /api/program-runs/{run_id}/report` | Viewer | Reifeprotokoll als PDF |
| `GET /api/programs` | Viewer | Alle Reifeprogramme |
| `POST /api/programs` | User | Reifeprogramm anlegen |
| `GET /api/programs/{program_id}` | Viewer | Ein Reifeprogramm |
| `PUT /api/programs/{program_id}` | User | Reifeprogramm ändern (Name, Beschreibung, alle Phasen) |
| `DELETE /api/programs/{program_id}` | User | Reifeprogramm löschen |

### Kalibrierung

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/calibrations` | Viewer | Alle Kalibrierungen |
| `PUT /api/calibrations/humidity/{sensor}` | Admin | Feuchte eines Klimasensors korrigieren |
| `GET /api/calibrations/probe-types` | Viewer | Die Fühlertypen (wie Pi-Ager) |
| `PUT /api/calibrations/probes/{channel}` | Admin | Fühlertyp eines Kanals einstellen |
| `PUT /api/calibrations/scales/{number}` | Admin | Referenzwert und Nullpunkt einer Waage eintragen |
| `POST /api/calibrations/scales/{number}/calibrate` | Admin | Waage kalibrieren, zweiter Schritt: mit bekanntem Gewicht |
| `POST /api/calibrations/scales/{number}/tare` | User | Waage tarieren: was jetzt draufliegt, gilt als 0 g |

### Zielgewicht

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/weight-goals` | Viewer | Zielgewichte und wann sie voraussichtlich erreicht sind |
| `PUT /api/weight-goals/{number}` | User | Zielgewicht einer Waage eintragen |
| `DELETE /api/weight-goals/{number}` | User | Zielgewicht einer Waage entfernen |
| `GET /api/weight-goals/{number}/start` | Viewer | Seit wann das Stück auf der Waage hängt und was es da wog |

### Verlauf

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/events` | Viewer | Ereignisse, die neuesten zuerst |
| `POST /api/events/acknowledge` | User | Alle Ereignisse als gesehen markieren |
| `GET /api/events/export` | Viewer | Alle Ereignisse als CSV-Datei, die neuesten zuerst |
| `POST /api/events/{event_id}/acknowledge` | User | Ereignis als gesehen markieren |
| `GET /api/history/measurements` | Viewer | Messwerte für Diagramme, ausgedünnt |
| `GET /api/history/relays` | Viewer | Relais für Diagramme: Anteil eingeschaltet |

### Webcam

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/camera` | Viewer | Ein aktuelles Bild der Webcam |
| `GET /api/timelapses` | Viewer | Alle Timelapses, die laufende Aufnahme und die Einstellungen |
| `POST /api/timelapses` | User | Timelapse jetzt beginnen |
| `PUT /api/timelapses/settings` | User | Abstand der Bilder und Aufnahme mit jedem Reifeprogramm |
| `DELETE /api/timelapses/{timelapse_id}` | User | Timelapse mit allen Bildern löschen |
| `GET /api/timelapses/{timelapse_id}/pictures` | Viewer | Wann die Bilder einer Timelapse entstanden sind, das älteste zuerst |
| `GET /api/timelapses/{timelapse_id}/pictures/{number}` | Viewer | Ein Bild einer Timelapse (JPEG) |
| `POST /api/timelapses/{timelapse_id}/stop` | User | Aufnahme beenden |

### Benachrichtigungen

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/notifications` | Admin | Eingerichtete Kanäle, ohne Passwörter |
| `PUT /api/notifications/email` | Admin | E-Mail einrichten oder ändern |
| `PUT /api/notifications/mqtt` | Admin | MQTT einrichten oder ändern |
| `PUT /api/notifications/openwa` | Admin | WhatsApp (OpenWA) einrichten oder ändern |
| `PUT /api/notifications/pushover` | Admin | Pushover einrichten oder ändern |
| `PUT /api/notifications/telegram` | Admin | Telegram einrichten oder ändern |
| `POST /api/notifications/webpush/devices` | Admin | Browser-Push auf einem Gerät einschalten |
| `PUT /api/notifications/webpush/devices/{device_id}` | Viewer | Neue Adresse eines Geräts eintragen |
| `DELETE /api/notifications/webpush/devices/{device_id}` | Admin | Browser-Push auf einem Gerät ausschalten |
| `POST /api/notifications/webpush/key` | Admin | Schlüssel für Browser-Push holen |
| `DELETE /api/notifications/{channel}` | Admin | Kanal entfernen |
| `POST /api/notifications/{channel}/test` | Admin | Testnachricht schicken |

### Sprachen

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/languages` | ohne Anmeldung | Alle hochgeladenen Sprachen |
| `PUT /api/languages` | Admin | Sprachdatei hochladen |
| `DELETE /api/languages/{code}` | Admin | Hochgeladene Sprache löschen |
| `GET /api/languages/{code}/file` | Admin | Sprachdatei herunterladen, für eine neue Sprache die leere Vorlage |
| `GET /api/languages/{code}/interface` | ohne Anmeldung | Die übersetzten Texte der Oberfläche |

### System

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/system` | Viewer | Version, Hardware und Start des Dienstes |
| `GET /api/system/backup` | Admin | Einstellungen und letztes Backup |
| `POST /api/system/backup` | Admin | Backup jetzt machen |
| `PUT /api/system/backup` | Admin | Backup einrichten |
| `POST /api/system/backup/check` | Admin | Freigabe ausprobieren |
| `PUT /api/system/demo` | Admin | Demo-Modus ein- oder ausschalten; ReifeOS startet danach neu |
| `GET /api/system/hardware` | Admin | Welche Hardware der Dienst nutzt (Abschnitt [hardware] der Konfiguration) |
| `PUT /api/system/hardware` | Admin | Verbaute Komponenten ändern; ReifeOS startet danach neu |
| `GET /api/system/hardware/change` | Admin | Ergebnis der letzten Änderung der Komponenten seit dem Start des Pi |
| `GET /api/system/log` | Admin | Die neuesten Zeilen aus dem Protokoll des Dienstes oder des Systemhelfers |
| `GET /api/system/network` | Admin | WLAN, Hotspot und Netzwerk |
| `PUT /api/system/network/hotspot` | Admin | Hotspot einrichten oder ändern |
| `POST /api/system/network/hotspot/start` | Admin | Hotspot einschalten |
| `POST /api/system/network/hotspot/stop` | Admin | Hotspot ausschalten |
| `POST /api/system/network/scan` | Admin | Nach WLANs suchen |
| `PUT /api/system/network/wifi` | Admin | Mit einem WLAN verbinden |
| `DELETE /api/system/network/wifi/{name}` | Admin | Ein gespeichertes WLAN vergessen |
| `POST /api/system/poweroff` | Admin | Pi herunterfahren |
| `POST /api/system/reboot` | Admin | Pi neu starten |
| `GET /api/system/restore` | Admin | Geladenes Backup und das letzte Einspielen |
| `POST /api/system/restore` | Admin | Das geladene Backup einspielen |
| `DELETE /api/system/restore` | Admin | Das geladene Backup verwerfen |
| `POST /api/system/restore/fetch` | Admin | Ein Backup vom NAS laden und prüfen |
| `GET /api/system/restore/files` | Admin | Backups auf dem NAS |
| `PUT /api/system/restore/upload` | Admin | Eine Backup-Datei hochladen und prüfen |
| `GET /api/system/time` | Admin | Uhrzeit und Zeitzone des Pi |
| `PUT /api/system/time` | Admin | Uhr stellen |
| `PUT /api/system/time/zone` | Admin | Zeitzone einstellen |
| `GET /api/system/time/zones` | Admin | Die Zeitzonen, die der Pi kennt |
| `GET /api/system/update` | Admin | Laufende Version, neueste auf GitHub, letztes Update |
| `POST /api/system/update` | Admin | Eine neue Version installieren |
| `POST /api/system/update/check` | Admin | Jetzt auf GitHub nach einer neuen Version sehen |

### Display

| Endpunkt | Rolle | Aufgabe |
| --- | --- | --- |
| `GET /api/display/firmware` | Admin | Display und Stand des Firmware-Uploads |
| `POST /api/display/firmware` | Admin | Passende Firmware aufs Display spielen |
| `PUT /api/display/firmware` | Admin | Eigene Firmware-Datei aufs Display spielen |

## Live-Daten

Der WebSocket `/api/live` schickt JSON-Nachrichten der Form `{"type": "…", "data": …}`. Der Browser
selbst schickt nichts. Jede Rolle darf zusehen.

| `type` | Wann | `data` |
| --- | --- | --- |
| `status` | sofort nach dem Verbinden, danach bei jeder Änderung | wie `GET /api/status` |
| `event` | bei jedem neuen Ereignis | ein Eintrag wie in `GET /api/events` |
| `measurement` | jede Minute, wenn die Messwerte gespeichert sind | eine Zeile für das Diagramm |
| `account` | sofort nach dem Verbinden und bei neuem Namen oder neuer Rolle | wer hier angemeldet ist |

```mermaid
sequenceDiagram
    participant B as Browser
    participant D as Dienst
    participant K as Kern
    B->>D: Verbindung zu /api/live mit Cookie
    D->>D: Sitzung und Herkunft prüfen
    D-->>B: account
    D-->>B: status
    loop solange die Seite offen ist
        K->>D: neue Messung, Relais oder Einstellung
        D-->>B: status, nur wenn sich etwas geändert hat
        K->>D: neues Ereignis
        D-->>B: event
    end
    Note over D,B: Sitzung zu Ende: Code 4401,<br/>der Browser zeigt die Anmeldung
```

Der Kern wartet nie auf einen Browser. Wer eine Nachricht nicht innerhalb von 10 Sekunden abnimmt oder
mehr als 100 Nachrichten zurückliegt, wird getrennt und verbindet sich neu.

| Code | Bedeutung |
| ---: | --- |
| 4401 | nicht angemeldet, oder die Sitzung ist zu Ende |
| 1012 | der Dienst startet neu |
| 1013 | zu langsam, oder mehr als 20 Verbindungen; später wieder versuchen |

Eine fremde Webseite kann sich nicht verbinden, sie bekommt 403. `GET /api/live/view` ist eine einfache
Seite, die die Nachrichten zum Mitlesen zeigt.

## MQTT

Die Zugangsdaten zum Broker stehen unter „Benachrichtigungen“. Der Anfang aller Themen (`<Thema>`) ist
einstellbar, ohne Angabe ist es der Hostname des Pi. ReifeOS sendet nur, Befehle nimmt es über MQTT nicht
an.

| Thema | Inhalt |
| --- | --- |
| `<Thema>/status/<Name>` | ein Wert je Thema, alle 10 Sekunden (einstellbar) |
| `<Thema>/status/event` | Art eines Ereignisses, zum Beispiel `power_failed` |
| `<Thema>/event` | das ganze Ereignis als JSON mit `kind`, `severity`, `message`, `data`, `time` |
| `<Thema>/status/online` | `1` verbunden, `0` getrennt; bleibt beim Broker gespeichert |

Die Namen der Werte sind dieselben wie bei Pi-Ager. Wer von dort umsteigt, muss sein Smart Home nicht
umbauen.

| Name | Wert |
| --- | --- |
| `status_piager` | `1`, wenn die Regelung läuft |
| `temperature_avg`, `humidity_avg`, `humidity_abs_avg` | Klima im Schrank, auch absolute Feuchte |
| `sensor_extern_temperature`, `sensor_extern_humidity`, `sensor_extern_humidity_abs` | Außensensor |
| `temperature_meat1` bis `temperature_meat4` | Fleischfühler |
| `scale1`, `scale2` | Gewicht in Gramm |
| `status_cooling_compressor`, `status_heater`, `status_humidifier`, `status_dehumidifier`, `status_circulating_air`, `status_exhaust_air`, `status_light`, `status_uv` | Relais, `1` an, `0` aus |
| `pi_switch_state` | Schalter am Schrank, `on` oder `off` |
| `power_monitor_state` | `powergood` oder `powerfail` |
| `UPS_battery_state` | `ok` oder `low` |

Ein Wert ohne Sensor fehlt. Ist der Broker nicht erreichbar, hebt der Dienst bis zu 100 Ereignisse auf
und schickt sie danach. Messwerte schickt er nicht nach, sie stehen im Verlauf.

## Benachrichtigungen

Welches Ereignis an welchen Kanal geht, stellt ein Admin unter „Benachrichtigungen“ ein.

| Kanal | Weg |
| --- | --- |
| E-Mail | der eigene SMTP-Server, über SSL (Port 465) oder STARTTLS (Port 587) |
| Pushover, Telegram | HTTPS an den jeweiligen Dienst |
| WhatsApp | ein eigener OpenWA-Server im Heimnetz oder im Internet |
| Browser-Push | an jedes Gerät, das sich angemeldet hat; braucht HTTPS |
| MQTT | siehe oben |

```mermaid
flowchart LR
    E["Ereignis im Kern"] --> DB[("events")]
    E --> R{"Kanäle für diese Art"}
    R --> W["Warteschlange je Kanal, höchstens 20"]
    W --> S["Senden"]
    S -- "klappt" --> F["fertig"]
    S -- "scheitert" --> N["nach 30 Sekunden und nach 5 Minuten noch einmal"]
    N -- "wieder nicht" --> X["Ereignis notification_failed"]
```

Jeder Kanal hat seine eigene Warteschlange. Ein Mailserver, der nicht antwortet, hält also weder die
Regelung noch die anderen Kanäle auf. Der Text kommt in der Systemsprache.
