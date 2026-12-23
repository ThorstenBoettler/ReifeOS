# ReifeOS-Datei für Reifeprogramme

„Reifeprogramme“ → „Exportieren“ → „ReifeOS-Datei“ speichert ein Programm als JSON-Datei
(UTF-8), „Importieren“ liest sie wieder ein. Sie enthält alles, was zu einem Programm gehört,
und lässt sich mit jedem Texteditor lesen und ändern.

```json
{
  "format": "reifeos-reifeprogramm",
  "version": 1,
  "program": {
    "name": "Salami 28 Tage",
    "description": "Kaliber 60",
    "phases": [
      {
        "comment": "Angären",
        "duration_hours": 24,
        "mode": 4,
        "temperature": 20,
        "humidity": 93,
        "circulation_duration_s": 600,
        "circulation_period_s": 3600,
        "exhaust_duration_s": 600,
        "exhaust_period_s": 28800
      },
      {
        "comment": "Trocknen",
        "duration_hours": 648,
        "temperature": 15,
        "humidity": 80
      }
    ]
  }
}
```

## Programm

| Feld | Bedeutung |
| --- | --- |
| `name` | Name, 1 bis 100 Zeichen, Pflicht |
| `description` | Beschreibung, höchstens 5000 Zeichen |
| `phases` | 1 bis 200 Phasen in ihrer Reihenfolge, Pflicht |

## Phase

Nur `duration_hours` ist Pflicht. Was fehlt oder `null` ist, bleibt wie in der Phase davor.

| Feld | Bedeutung |
| --- | --- |
| `comment` | Name und Notizen; die erste Zeile ist der Name der Phase, höchstens 2000 Zeichen |
| `duration_hours` | Dauer in ganzen Stunden, 1 bis 100000 |
| `mode` | Betriebsart: 0 Kühlen, 1 Kühlen mit Befeuchtung, 2 Heizen mit Befeuchtung, 3 Automatik mit Befeuchtung, 4 Automatik mit Be- und Entfeuchtung |
| `temperature` | Solltemperatur in °C, -11 bis 60 |
| `humidity` | Soll-Luftfeuchte in %, 0 bis 95 |
| `circulation_duration_s` | Umluft: so lange an, in ganzen Sekunden, 0 bis 86400 (0: aus) |
| `circulation_period_s` | Umluft: danach so lange Pause, ebenso (0: dauernd an) |
| `exhaust_duration_s` | Abluft: so lange an, ebenso |
| `exhaust_period_s` | Abluft: danach so lange Pause, ebenso |

## Prüfung beim Import

- Ein Feld im Programm oder in einer Phase, das ReifeOS nicht kennt, lehnt der Import ab. Ein
  Tippfehler würde sonst unbemerkt den Wert der Phase davor behalten.
- Passt ein Wert nicht, nennt ReifeOS die Phase und das Feld. Angelegt wird dann nichts.
- Gibt es den Namen schon, heißt das neue Programm „… (importiert)“.

## Versionen

`version` steigt, sobald ein älteres ReifeOS eine Datei nicht mehr richtig lesen könnte, also
auch bei jedem neuen Feld. Dateien mit älterer Version muss ReifeOS immer lesen können; eine
neuere lehnt es mit dem Hinweis ab, ReifeOS zu aktualisieren. Lesen und Schreiben stehen in
`frontend/src/components/programs/json.ts`.
