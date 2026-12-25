# ReifeOS

Steuerung für selbstgebaute Reifeschränke auf dem Raspberry Pi: Kühlung, Heizung,
Be- und Entfeuchtung, Umluft, Abluft, Licht und UV, dazu Waagen, Kernfühler,
Display und Webcam.

> **Stand:** 1.0.0 ist die erste vollständige Version. Der Testlauf an einem echten Schrank ist
> bestanden, dort regelt ReifeOS seit dem 23.12.2026. Wer von Pi-Ager umsteigt, nimmt eine zweite
> SD-Karte: Die Karte mit Pi-Ager bleibt der
> [Weg zurück](docs/handbuch/admin/umstieg-von-pi-ager.md#zurück-zu-pi-ager).

## Benutzerhandbuch

Installation, Bedienung und alle Einstellungen erklärt das
**[Benutzerhandbuch](docs/handbuch/README.md)**, mit Bildern und getrennt nach Nutzern und
Admins. Es gibt es auch auf Englisch: **[User manual](docs/handbuch/en/README.md)**.

![Die Übersicht: Schrank mit Messwerten, Reifeprogramm und Verlauf](docs/handbuch/bilder/uebersicht.webp)

## Grundlage: Pi-Ager

ReifeOS ist ein eigenständiges, neu aufgebautes Projekt. Die bewährte Logik für
Regelung, Abtauen, Reifetabellen und die Hardware-Treiber stammt aus
[Pi-Ager](https://github.com/Tronje-the-Falconer/Pi-Ager). Pi-Ager ist ein privates
Projekt von Fleischliebhabern für Fleischliebhaber, entstanden im
[Forum des Grillsportvereins](https://www.grillsportverein.de/forum/threads/reifeschranksteuerung-per-raspberry-pi-tutorial.231649/).
Vielen Dank an alle Pi-Ager-Autorinnen und -Autoren, insbesondere Tommy_J, Tronje
the Falconer, Flatmike, GSV-Ha-Ma, GSV-DerBurgermeister, phylax2020, Marfinho und
GSV-Steinbacher.

Jede Datei, die Code aus Pi-Ager enthält, nennt im Dateikopf die Herkunft
(Datei und Commit `9caf293` von Pi-Ager).

## Lizenz

ReifeOS steht wie Pi-Ager unter der
[GNU General Public License v3](LICENSE) (`GPL-3.0-only`).

Ausnahme: Pi-Agers Firmware-Dateien für das Nextion-Display enthalten auch das Programm des
Herstellers. Was das für die Weitergabe heißt, steht
[bei den Dateien](backend/src/reifeos/display_data/pi-ager/README.md).

**Bitte beachten:** Die Pi-Ager-Autoren wünschen ausdrücklich, dass die Software
nicht in fertigen Kühlschränken zum Verkauf oder anderweitig kommerziell
eingesetzt wird. ReifeOS übernimmt diesen Wunsch: Bitte setze auch ReifeOS nicht
kommerziell ein.

## Aufbau

| Ordner      | Inhalt                                                       |
| ----------- | ------------------------------------------------------------ |
| `backend/`  | Kerndienst in Python 3.13 (asyncio, FastAPI)                 |
| `frontend/` | Weboberfläche mit Vue 3 und TypeScript                       |
| `image/`    | Fertiges SD-Karten-Image ([image/README.md](image/README.md)) |
| `docs/`     | Einrichtung, Entwicklung und Bedienung                       |

Wie das alles zusammenspielt, mit Architekturbild und Datenbankmodell: [Technische Dokumentation](docs/technik/README.md).

## Entwicklung

- [Einrichtung von PC und Test-Pi](docs/einrichtung.md)
- [Arbeitsweise und Regeln](docs/entwicklung.md)
- [Prüfen am Test-Pi](docs/test-am-pi.md)
- [Vergleichstest mit Pi-Ager](docs/vergleichstest.md)
- [Testlauf am Schrank](docs/testlauf-schrank.md)
- [ReifeOS-Datei für Reifeprogramme](docs/reifeprogramm-datei.md)
- [Sprachdatei: ReifeOS in weiteren Sprachen](docs/sprachdatei.md)

Kurzfassung:

```sh
cd backend && uv sync && uv run pytest
cd ../frontend && npm ci && npm test
```
