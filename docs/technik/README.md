# ReifeOS: technische Dokumentation

Wie ReifeOS aufgebaut ist und warum. Sie richtet sich an alle, die am Code arbeiten, den Schrank
verdrahten oder verstehen wollen, was auf dem Pi läuft. Wie man ReifeOS bedient, steht im
[Benutzerhandbuch](../handbuch/README.md).

## Überblick

ReifeOS steuert einen Reifeschrank mit einem Raspberry Pi. Ein einziger Dienst misst alle zehn
Sekunden, regelt Temperatur und Feuchte, schaltet die Relais, speichert den Verlauf und liefert die
Oberfläche für den Browser aus.

![Architektur: oben Browser, Nachrichtendienste, MQTT-Broker, GitHub und NAS, in der Mitte der Raspberry Pi mit Dienst, Systemhelfer und Dateien, unten die Hardware im Schrank](bilder/architektur.svg)

| Baustein | Aufgabe |
| --- | --- |
| **Dienst `reifeos`** | Kern, Regelung, Datenbank, API, Oberfläche und Benachrichtigungen in einem Python-Prozess. Er läuft ohne Root-Rechte. |
| **Systemhelfer `reifeos-helper`** | Erledigt als root, was der Dienst nicht darf: WLAN, Uhr, Neustart, NAS einhängen, Konfiguration schreiben, Update und Einspielen starten. Er kennt nur eine feste Liste von Aktionen. |
| **Oberfläche** | Vue-App im Browser. Sie holt alles über die API und bekommt Änderungen live über einen WebSocket. |
| **Datenbank** | Eine SQLite-Datei mit Einstellungen, Programmen, Messwerten, Ereignissen und Benutzern. |
| **Hardware-Schnittstellen** | Beschreiben Sensoren, Relais, Waagen, Display und Webcam. Dahinter stecken die Treiber für den Pi oder ein simulierter Schrank. |

## Kapitel

| Kapitel | Inhalt |
| --- | --- |
| [Dienst](dienst.md) | Prozess, Aufgaben, Ablauf einer Messrunde, sicherer Zustand, was bei Fehlern passiert |
| [Regelung](regelung.md) | Betriebsarten, Schaltpunkte, Feuchte, Abtauen, Timer, Reifeprogramme, Überwachung |
| [Hardware](hardware.md) | Anschlussbelegung mit Bild, Sensoren, Waagen, Display, Webcam, Simulator |
| [Datenbank](datenbank.md) | Datenbankmodell mit Bild, alle Tabellen und Spalten, Einstellungen, Migrationen |
| [Schnittstellen](schnittstellen.md) | alle Endpunkte der API mit Rolle, Live-Daten, MQTT, Benachrichtigungen |
| [Oberfläche](oberflaeche.md) | Vue-App, Seiten, Live-Werte, Sprachen, Display am Schrank |
| [Sicherheit](sicherheit.md) | Rechte auf dem Pi, Systemhelfer, Anmeldung, Rollen, Zugangsdaten |
| [Betrieb](betrieb.md) | Dateien auf dem Pi, Konfiguration, systemd, Image, Update, Backup, Hotspot |

## Leitlinien

- **Der Schrank geht vor.** Messen und Regeln hängen von nichts ab, was ausfallen kann: weder von der
  Datenbank noch vom Netz, vom Browser oder von einem Mailserver. Stürzt eine Aufgabe ab, laufen die
  anderen weiter.
- **Im Zweifel aus.** Ohne gültige Messwerte schaltet der Kern alle Relais ab und meldet es.
- **Gleiche Entscheidungen wie Pi-Ager.** Die Regelung ist aus
  [Pi-Ager](https://github.com/Tronje-the-Falconer/Pi-Ager) übernommen. Tests vergleichen sie mit dem
  Originalcode, jede bewusste Abweichung ist begründet.
- **Gleiche Verdrahtung wie Pi-Ager.** Ein vorhandener Schrank braucht keine Umbauten.
- **Sparsam.** Der Pi Zero 2 W hat 512 MB Arbeitsspeicher. Der Dienst braucht davon rund 70 MB, alles
  Größere geht direkt auf die SD-Karte.
- **So wenig Rechte wie möglich.** Was root braucht, liegt in einem eigenen kleinen Programm.

## Technik

| Bereich | Eingesetzt |
| --- | --- |
| Dienst | Python 3.13, asyncio, FastAPI mit uvicorn, Pydantic, SQLite |
| Hardware | libgpiod für die GPIOs, der Kernel für I2C, SPI, UART und Webcam, BlueZ über bleak |
| Nachrichten | paho-mqtt, Browser-Push mit cryptography, sonst die Standardbibliothek |
| Oberfläche | Vue 3, TypeScript, Vite, Pinia, vue-router, vue-i18n, Reka UI, uPlot |
| System | Raspberry Pi OS Lite 64 Bit (Debian 13), systemd, NetworkManager |
| Entwicklung | uv, ruff, mypy, pytest, Vitest, Playwright, GitHub Actions |

## Aufbau des Repositorys

| Ordner | Inhalt |
| --- | --- |
| [`backend/src/reifeos/`](../../backend/src/reifeos) | der Dienst, der Systemhelfer und der Befehl `reifeos` ([Module im Einzelnen](../../backend/README.md#aufbau)) |
| [`backend/tests/`](../../backend/tests) | Tests, darunter Pi-Agers Originalcode als Vergleich (`piager_*_reference.py`) |
| [`backend/deploy/`](../../backend/deploy) | Installation, systemd-Units und die Vorlage der Konfiguration |
| [`frontend/src/`](../../frontend/src) | die Oberfläche ([README](../../frontend/README.md)) |
| [`image/`](../../image) | Bau des SD-Karten-Images ([README](../../image/README.md)) |
| [`docs/`](..) | Einrichtung, Entwicklung, Prüfanleitungen und diese Dokumentation |

## Diese Dokumentation aktuell halten

Wer etwas am Aufbau ändert, ändert im selben Pull Request das passende Kapitel.
[`backend/tests/test_docs_technik.py`](../../backend/tests/test_docs_technik.py) meldet, wenn

- eine Tabelle oder Spalte der Datenbank im Kapitel [Datenbank](datenbank.md) fehlt oder das Bild des
  Datenbankmodells nicht mehr zum Schema passt,
- ein Endpunkt der API im Kapitel [Schnittstellen](schnittstellen.md) fehlt oder dort eine falsche
  Rolle steht,
- ein GPIO im Kapitel [Hardware](hardware.md) nicht zum Code passt,
- ein Link ins Leere geht.

Das Bild des Datenbankmodells zeichnet `uv run python tests/schema_picture.py` im Ordner `backend/`.
Die anderen Bilder in [`bilder/`](bilder) sind SVG-Dateien, die sich in jedem Editor ändern lassen. Die
übrigen Schaubilder stehen als [Mermaid](https://mermaid.js.org)-Text in den Kapiteln, GitHub
zeichnet sie selbst.
