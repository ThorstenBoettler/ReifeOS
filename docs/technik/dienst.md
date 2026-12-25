# Dienst

[Technische Dokumentation](README.md) › Dienst

Der Dienst ist ein einziger Python-Prozess mit einer asyncio-Ereignisschleife. systemd startet ihn als
`reifeos --config /etc/reifeos/reifeos.toml run`. Alles, was dauert, läuft in eigenen Threads oder
Prozessen: Datenbank, Sensoren, Passwort-Hashes, Mailversand. Die Schleife selbst bleibt frei, und
bleibt sie doch einmal 30 Sekunden hängen, startet systemd den Dienst neu.

## Schichten

| Schicht | Ordner | Aufgabe |
| --- | --- | --- |
| Kern | [`core/`](../../backend/src/reifeos/core) | misst, fragt die Regelung, schaltet, speichert, kennt den sicheren Zustand |
| Regelung | [`control/`](../../backend/src/reifeos/control) | entscheidet, welche Relais an sind; die Rechenfunktionen darin kennen weder Hardware noch Datenbank |
| Hardware | [`hardware/`](../../backend/src/reifeos/hardware) | Schnittstellen, Treiber für den Pi und der simulierte Schrank |
| Datenbank | [`db/`](../../backend/src/reifeos/db) | Zugriff auf SQLite, Migrationen, Funktionen je Tabelle |
| Fassade | [`cabinet.py`](../../backend/src/reifeos/cabinet.py) | alles, was Display und API vom Schrank sehen und ändern dürfen |
| Schnittstellen | [`api/`](../../backend/src/reifeos/api), [`notify/`](../../backend/src/reifeos/notify), [`display.py`](../../backend/src/reifeos/display.py) | Browser, Nachrichten und MQTT, Display am Schrank |
| Betrieb | [`update/`](../../backend/src/reifeos/update), [`restore/`](../../backend/src/reifeos/restore), [`backup.py`](../../backend/src/reifeos/backup.py), [`netwatch.py`](../../backend/src/reifeos/netwatch.py) | Updates, Backup und Einspielen, Hotspot |

[`service.py`](../../backend/src/reifeos/service.py) baut beim Start alles zusammen. Relais
schaltet nur der Kern: Die Regelung sagt ihm, welche an sein sollen, und Browser und Display gehen
immer über die Fassade.

## Aufgaben

Jede Aufgabe ist eine Endlosschleife unter der Aufsicht des
[Supervisors](../../backend/src/reifeos/core/supervisor.py). Stürzt eine ab, startet er nur diese neu:
nach 1, 2, 4 Sekunden und so weiter bis höchstens 60. Das Ereignis `task_crashed` nennt den Grund.

| Aufgabe | Takt | was sie tut |
| --- | --- | --- |
| `measure` | alle 10 s | liest einen Sensor nach dem anderen, jeder darf höchstens 5 s brauchen |
| `control` | nach jeder Messrunde | fragt die Regelung, schaltet Relais, danach die Überwachung |
| `inputs` | alle 0,4 s | liest Schalter, USV und Netzwächter |
| `store` | alle 60 s | schreibt die letzten Messwerte in die Datenbank |
| `program` | alle 10 s | führt das Reifeprogramm |
| `alarms` | bei Ereignissen | spielt den Summer, fährt bei schwachem USV-Akku herunter |
| `control_state` | alle 10 s | übernimmt Start und Stopp vom Befehl `reifeos control` |
| `weight_goals` | alle 10 min | meldet, wenn eine Waage ihr Zielgewicht erreicht |
| `notify` | bei Ereignissen | verschickt Nachrichten und hält die Verbindung zum MQTT-Broker |
| `display` | laufend | zeichnet die Seiten auf dem Display und liest seine Tasten |
| `timelapse` | im eingestellten Abstand | schaltet das Licht an, nimmt ein Bild auf und legt es ab |
| `mithermometer` | laufend | empfängt den Bluetooth-Sensor |
| `network` | alle 15 s | öffnet den Hotspot, wenn das Netz fehlt |
| `update` | einmal am Tag | sieht auf GitHub nach einer neuen Version |
| `backup` | alle 30 s | macht das automatische Backup, wenn es fällig ist (zum ersten Mal 5 min nach dem Start) |
| `restore` | nach dem Start | meldet, wie das Einspielen eines Backups ausging |
| `api` | laufend | uvicorn mit API und Oberfläche |

Aufgaben für Teile, die es im Schrank nicht gibt, startet der Dienst gar nicht. Die Takte von Messen,
Speichern und Eingängen stehen unter `[core]` in der [Konfiguration](betrieb.md#konfiguration).

## Eine Messrunde

```mermaid
sequenceDiagram
    participant M as measure
    participant C as control
    participant R as Regelung
    participant H as Hardware
    participant D as Datenbank
    participant B as Browser

    loop alle 10 Sekunden
        M->>H: alle Sensoren lesen
        H-->>M: Werte oder Fehler
        M->>C: Runde ist fertig
        C->>R: Welche Relais sollen an sein?
        R-->>C: Wunsch für jedes Relais
        C->>H: geänderte Relais schalten
        C->>D: Relaiswechsel und Ereignisse
        C->>C: Überwachung: Grenzwerte, Befeuchter, USV
        C-->>B: neuer Status über den WebSocket
    end
    Note over D: store schreibt einmal pro Minute die Messwerte
```

Zwischen Regelung und Relais liegt noch eine Regel für den Schalter am Schrank: Er kann das Licht
einschalten und das UV-Licht ausschalten, egal was die Regelung will. Ebenso halten die Licht-Taste
und die Aufnahme eines Timelapse-Bilds das Licht an.

## Zustände

```mermaid
stateDiagram-v2
    [*] --> Regelt: Dienst startet, alle Relais aus
    Regelt --> Angehalten: Stopp im Browser, am Display oder per Befehl
    Angehalten --> Regelt: Start
    Regelt --> Sicher: Klimasensor ausgefallen oder keine Messung mehr
    Angehalten --> Sicher: Klimasensor ausgefallen oder keine Messung mehr
    Sicher --> Regelt: Sensor liefert wieder
    Sicher --> Angehalten: Sensor liefert wieder, war angehalten

    Sicher: Sicherer Zustand
```

| Zustand | Relais | was weiterläuft |
| --- | --- | --- |
| **Regelt** | nach Regelung, Timern und Programm | alles |
| **Angehalten** | aus, Licht-Taste und Schalter wirken weiter | Messen, Speichern, Überwachung von Schalter, USV und Strom |
| **Sicherer Zustand** | alle aus, auch das Licht | Messen, Speichern, Überwachung von Schalter, USV und Strom |

Ob die Regelung läuft oder angehalten ist, steht in der Datenbank und gilt auch nach einem Neustart.
Anhalten beendet ein laufendes Reifeprogramm und ein laufendes Abtauen.

### Sicherer Zustand

Zwei Gründe führen dorthin, das Ereignis `safe_state_entered` nennt sie:

- `climate_sensor_failed`: Der Klimasensor im Schrank ist dreimal hintereinander ausgefallen, durch
  einen Fehler oder weil er zu lange brauchte. Nach einem oder zwei Ausfällen bleiben die Relais so,
  wie sie sind.
- `measurements_stale`: Es kommt gar keine Messrunde mehr an. Die Grenze ist dreimal der Messabstand
  plus die Zeit, die alle Sensoren zusammen brauchen dürfen, mit einem Klimasensor also 35 Sekunden.

Sobald der Grund weg ist, regelt der Kern von selbst weiter und meldet `safe_state_left`.

## Was passiert, wenn etwas ausfällt?

| Ausfall | Folge |
| --- | --- |
| Klimasensor | nach drei Fehlern sicherer Zustand und Alarm |
| Außensensor, Fleischfühler, Waage | Warnung, der Schrank regelt ohne den Wert weiter |
| Datenbank nicht beschreibbar | Der Schrank regelt weiter, der Verlauf bekommt eine Lücke. |
| Netz, Broker oder Mailserver weg | Der Schrank regelt weiter, Nachrichten versucht der Dienst noch zweimal. |
| eine Aufgabe stürzt ab | nur sie startet neu, Ereignis `task_crashed` |
| Ereignisschleife hängt | systemd startet den Dienst nach 30 s neu |
| Dienst stürzt ab | systemd startet ihn nach 5 s neu, alle Relais beginnen mit „aus“ |
| Pi hängt ganz | Der Hardware-Wächter startet ihn nach 15 s neu, die Firmware hält die Relais aus. |
| Strom fällt aus | Einstellungen und Programmstand liegen in der Datenbank, der Schrank macht weiter. |
| Konfiguration ist fehlerhaft | Der Dienst endet mit Exit-Code 2 und startet nicht von selbst neu. |

## Ereignisse und Live-Feed

Alles, was der Betreiber wissen soll, ist ein **Ereignis**: mit Art (`power_failed`), Schwere (`info`,
`warning`, `alarm`), einem deutschen Text und Daten als JSON.
[`EventLog`](../../backend/src/reifeos/core/events.py) speichert es und gibt es an alle weiter, die
zuhören: den Summer, die Benachrichtigungen, MQTT und den Live-Feed.

Der [Live-Feed](../../backend/src/reifeos/core/feed.py) versorgt die offenen Browser. Jeder hat eine
eigene Warteschlange mit höchstens 100 Einträgen. Ein langsames Handy hält also weder den Schrank noch
andere Browser auf, sondern wird getrennt und verbindet sich neu.

## Eine Einstellung ändern

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant F as Fassade
    participant D as Datenbank
    participant C as Kern

    B->>A: PATCH /api/settings
    A->>A: Sitzung und Rolle prüfen
    A->>F: Änderung
    F->>F: alle Werte prüfen
    alt ein Wert ist ungültig
        F-->>B: 422 mit Feld und Grund, nichts geändert
    else alles in Ordnung
        F->>D: alle Werte in einer Transaktion
        D-->>F: gespeichert
        F->>C: gilt ab der nächsten Messrunde
        F-->>B: 200 mit den neuen Einstellungen
        C-->>B: neuer Status an alle offenen Browser
    end
```

Erst wenn die Datenbank gespeichert hat, benutzt die Regelung die neuen Werte. Eine Sperre sorgt
dafür, dass sich ein Browser und das Reifeprogramm nicht gegenseitig überschreiben.

## Start und Ende

1. Datenbank öffnen, fehlende Migrationen einspielen.
2. Hardware nach der Konfiguration anlegen.
3. Einstellungen laden und Regelung, Reifeprogramm, Überwachung, Nachrichten und API aufbauen.
4. systemd melden, dass der Dienst bereit ist, alle Relais ausschalten und die Aufgaben starten.

Beim Beenden schaltet der Kern alle Relais aus, sichert den Stand des Reifeprogramms und schreibt das
Ereignis `service_stopped`. Nach einem Neustart läuft das Programm an derselben Stelle weiter. Der
Kompressor bleibt nach jedem Start erst einmal für die eingestellte Einschaltverzögerung aus, denn er
könnte bis kurz vorher gelaufen sein.

## Befehle

Der Befehl `reifeos` ist derselbe Code wie der Dienst. Er liest und ändert über dieselben Funktionen.
Die Befehle für Hardware greifen direkt auf die Anschlüsse zu, dafür darf der Dienst nicht laufen.

| Befehle | wofür |
| --- | --- |
| `run` | der Dienst selbst |
| `config`, `climate`, `settings`, `program`, `control`, `events` | Konfiguration, Einstellungen und Ereignisse ansehen und ändern |
| `password` | das Passwort eines Benutzers setzen, etwa wenn es vergessen ist |
| `sensor`, `probes`, `scale`, `relay`, `inputs`, `buzzer`, `display`, `camera` | Hardware prüfen und einstellen |
| `simulate` | den simulierten Schrank steuern, etwa einen Stromausfall auslösen |
| `update`, `database`, `restore` | Update, Sicherung der Datenbank, Einspielen |
| `import-piager`, `compare-piager` | Daten aus Pi-Ager übernehmen und vergleichen |

`reifeos --help` und `reifeos <befehl> --help` erklären jeden Befehl.
