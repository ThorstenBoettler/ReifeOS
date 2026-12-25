# Sicherheit und Rechte

[Technische Dokumentation](README.md) › Sicherheit und Rechte

ReifeOS ist für das Heimnetz gebaut. Trotzdem soll weder ein Gast im WLAN den Schrank verstellen noch ein
Fehler im Dienst den ganzen Pi öffnen. Dafür gibt es drei Linien: die Anmeldung, die Rollen und die
Trennung vom Betriebssystem.

## Rollen

| Rolle | Darf |
| --- | --- |
| **Viewer** | alles ansehen, was auf Übersicht, Verlauf, Programmen, Waagen, Webcam und Ereignissen steht, und das eigene Passwort ändern |
| **User** | dazu den Schrank bedienen: Regelung und Sollwerte, Programme, Licht, Tara, Zielgewicht, Timelapse, Ereignisse quittieren |
| **Admin** | alles, auch Hardware, Kalibrierung, Benachrichtigungen, System, Backup, Updates und Benutzer |

Der Dienst prüft die Rolle bei jeder Anfrage, die Oberfläche blendet nur passend aus. Welche Rolle ein
Endpunkt braucht, steht in [`api/permissions.py`](../../backend/src/reifeos/api/permissions.py) und in der
[Liste der Endpunkte](schnittstellen.md#alle-endpunkte). Ein neuer Endpunkt, den dort niemand einträgt,
ist automatisch nur für Admins.

- Beim ersten Start gibt es kein Passwort. Bis eines gesetzt ist, lässt die API nichts anderes zu. Der
  erste Benutzer heißt `admin`.
- Der letzte Admin lässt sich weder löschen noch herabstufen. Die eigene Rolle kann nur ein anderer Admin
  ändern.
- Das Display am Schrank fragt nach keiner Anmeldung.

## Anmeldung

```mermaid
sequenceDiagram
    participant B as Browser
    participant D as Dienst
    participant DB as Datenbank
    B->>D: Name und Passwort
    D->>D: zu viele Fehlversuche von dieser Adresse?
    D->>DB: Hash zum Namen holen
    D->>D: Argon2id prüfen, auch bei unbekanntem Namen
    D->>DB: SHA-256 des neuen Tokens speichern
    D-->>B: Cookie reifeos_session mit dem Token
    B->>D: weitere Anfragen mit Cookie
    D->>DB: Sitzung und Rolle nachsehen
    D-->>B: Antwort, 401 oder 403
```

| Schutz | Umsetzung |
| --- | --- |
| Passwörter | Argon2id mit 19 MiB Speicher und 2 Durchläufen, mindestens 8 Zeichen, kein voreingestelltes Passwort |
| Sitzung | 32 zufällige Bytes im Cookie, in der Datenbank steht nur der Hash; endet nach 30 Tagen ohne Benutzung (`session_days`) |
| Cookie | `HttpOnly`, `SameSite=Strict`, über HTTPS auch `Secure` |
| Durchprobieren | nach 5 falschen Passwörtern 1 Minute Pause, danach jedes Mal doppelt so lange, höchstens 15 Minuten |
| Namen erraten | gleiche Antwort und gleiche Dauer bei falschem Namen und falschem Passwort |
| Neues Passwort | meldet den Benutzer in allen anderen Browsern ab |
| Fremde Webseiten | der WebSocket prüft die Herkunft, das Cookie geht an keine andere Seite |
| Eingeschleuste Skripte | eine Content Security Policy erlaubt nur Dateien vom Pi selbst |

Wer sein Passwort vergessen hat, bekommt von einem Admin ein neues oder setzt es auf dem Pi:
`sudo -u reifeos reifeos password`.

## Trennung vom Betriebssystem

Der Dienst läuft als Benutzer `reifeos` ohne Anmeldung, ohne sudo und mit fast nur lesbarem Dateisystem.
Für das wenige, das root braucht, gibt es den Systemhelfer.

```mermaid
flowchart LR
    B["Browser"] -- "HTTP, Rolle Admin" --> D["reifeos.service<br/>Benutzer reifeos"]
    D -- "Unix-Socket, feste Aktionen" --> H["reifeos-helper.service<br/>root, nur bei Bedarf"]
    H --> N["NetworkManager: WLAN, Hotspot"]
    H --> T["Uhrzeit, Neustart, Ausschalten"]
    H --> F["Backup auf NFS oder SMB"]
    H --> K["Konfiguration schreiben, Protokoll lesen"]
    H --> U["Update und Wiederherstellen starten"]
```

| | Dienst | Systemhelfer |
| --- | --- | --- |
| Benutzer | `reifeos` mit den Gruppen `gpio`, `i2c`, `spi`, `dialout`, `video` | root mit wenigen Rechten (`CAP_SYS_ADMIN`, `CAP_NET_ADMIN`, `CAP_NET_BIND_SERVICE`) |
| Läuft | immer | startet mit der ersten Anfrage, endet 60 Sekunden nach der letzten |
| Schreiben darf er | `/var/lib/reifeos` | dazu die Konfiguration, WLAN-Profile und die Startpartition |
| Netz | HTTP auf Port 8080 | nur der Socket `/run/reifeos-helper.sock` |

- **Feste Aktionen.** Der Helfer kennt eine Liste von Aktionen wie `wifi.connect` oder `backup.store`,
  aber keine, die einen Befehl entgegennimmt. Die Liste steht in
  [`helper/`](../../backend/src/reifeos/helper).
- **Prüfung auf beiden Seiten.** Der Helfer prüft jeden Wert selbst noch einmal und fragt den Kernel, wer
  am anderen Ende des Sockets sitzt.
- **Eine Änderung zur Zeit.** Eine zweite wartet kurz und wird sonst abgelehnt.
- **Dateien statt Pfade.** Muss er eine Datei des Dienstes lesen, bekommt er sie geöffnet überreicht. So
  kann ihn niemand auf eine andere Datei lenken.
- **Ausschalten vom Schrank.** Meldet die USV eine leere Batterie, legt der Dienst nur eine Datei an; eine
  eigene systemd-Unit fährt den Pi dann herunter. Das klappt auch, wenn der Helfer nicht läuft.

## Zugangsdaten

Passwörter und Schlüssel für E-Mail, Pushover, Telegram, WhatsApp, MQTT, Browser-Push und die
SMB-Freigabe stehen in `/var/lib/reifeos/credentials.json`, die nur der Dienst lesen darf. Die API gibt sie
nie zurück, sie zeigt `***`. Wer dieses `***` zurückschickt, behält den gespeicherten Wert.

Ein **Backup enthält diese Datei**, sonst wäre nach dem Einspielen jeder Kanal neu einzurichten. Es
gehört also an einen Ort, an den nicht jeder kommt.

## HTTPS und Zugriff von außen

ReifeOS selbst spricht HTTP. Wer von außen zugreifen will, stellt einen Reverse-Proxy mit HTTPS davor und
trägt dessen Adresse als `trusted_proxies` ein. Dann gelten Fehlversuche für den echten Absender, und das
Cookie bekommt `Secure`. Eine Anleitung steht im
[Backend](../../backend/README.md#über-https-mit-einem-reverse-proxy). Den Port 8080 direkt ins
Internet zu öffnen, ist keine gute Idee: Das Passwort ginge unverschlüsselt durchs Netz.

## Einrichtungs-Hotspot

Findet ein frischer Pi kein Netz, öffnet er 90 Sekunden nach dem Start das WLAN „ReifeOS-Einrichtung“ ohne
Passwort. Er tut das nur, solange noch kein Passwort für die Oberfläche gesetzt ist. Danach gibt es nur noch
den eigenen Hotspot mit Passwort, siehe [Betrieb](betrieb.md#netz-und-hotspot).
