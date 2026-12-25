# Sprachdatei: ReifeOS in weiteren Sprachen

Deutsch und Englisch sind eingebaut. Jede andere Sprache kommt über eine Sprachdatei dazu, ohne
GitHub und ohne Update. Die Datei enthält alle Texte, die ReifeOS auf Deutsch und Englisch hat:
Oberfläche, Ereignisse, Fehlermeldungen, Benachrichtigungen und Reifeprotokoll.

## So geht es

1. Als Admin unter „System“ > „Weitere Sprachen“ die neue Sprache wählen und „Vorlage
   herunterladen“. Fehlt eine Sprache in der Liste, irgendeine Vorlage nehmen und in der Datei
   `language` und `name` ändern.
2. In der Datei bei jedem Text `translation` ausfüllen, mit einem Texteditor oder einer KI.
3. „Sprachdatei hochladen“. ReifeOS prüft jeden Text und nennt die, die so nicht gehen.
4. Die Sprache steht danach bei allen Benutzern neben DE und EN zur Wahl, und unter
   „Systemsprache“ auch für Benachrichtigungen.

Es müssen nicht alle Texte auf einmal sein. Was fehlt, erscheint auf Englisch. „Fehlende Texte“
lädt eine Datei nur mit dem herunter, was noch zu übersetzen ist, auch nach einem Update, das neue
oder geänderte Texte mitbringt. „Alle Texte“ lädt die ganze Datei mit den Übersetzungen, zum
Ändern, als Sicherung oder für einen anderen Schrank.

## Aufbau

JSON in UTF-8:

```json
{
  "format": "reifeos-sprache",
  "version": 1,
  "language": "fr",
  "name": "Français",
  "texts": [
    {
      "id": "interface.login.title#a13480ab",
      "de": "Anmelden",
      "en": "Log in",
      "translation": "Se connecter"
    }
  ]
}
```

| Feld | Bedeutung |
| --- | --- |
| `format` | immer `reifeos-sprache`, Pflicht |
| `version` | Version des Formats, zurzeit 1 |
| `language` | Kürzel der Sprache, `fr`, `nl` oder mit Land `pt-BR`, Pflicht. `de` und `en` gehen nicht |
| `name` | wie die Sprache sich selbst nennt, 1 bis 40 Zeichen, Pflicht |
| `reifeos`, `hints` | Version von ReifeOS und Hinweise zum Übersetzen, beim Hochladen ohne Bedeutung |
| `texts` | die Texte. Gelesen werden nur `id` und `translation`, `de` und `en` dürfen fehlen |

Beim Hochladen gilt für jeden Text:

- `translation` ausgefüllt: Die Übersetzung ist neu oder ersetzt die bisherige.
- `translation` leer: Die bisherige Übersetzung wird entfernt, der Text ist wieder englisch.
- Der Text steht nicht in der Datei: Er bleibt, wie er ist. Eine Datei darf also ein Teil sein.
- Die Übersetzung geht so nicht: ReifeOS lässt sie weg und nennt den Grund, die bisherige bleibt.

Eine Datei darf 4 MB groß sein, eine vollständige hat etwa ein halbes. Bis zu 20 Sprachen gehen.

## Beim Übersetzen

- **Platzhalter** wie `{name}` oder `{n}` stehen für Werte und müssen genau so vorkommen, wo sie im
  Satz hingehören. Andere geschweifte Klammern gehen nicht.
- **Einzahl und Mehrzahl** trennt ` | `: `{n} Tag | {n} Tage`. Es bleiben genau so viele Formen wie
  im Deutschen. Hat eine Sprache mehr davon, passt am besten eine, die für alle Zahlen geht.
- **Zahl und Datum:** `format.number` ist die Zahl 1.234,5 und `format.date` der 31.12.2026, so
  geschrieben, wie es in der Sprache üblich ist, zum Beispiel `1 234,5` und `31/12/2026`. Danach
  richten sich Benachrichtigungen, Ereignisse und Reifeprotokoll. In der Oberfläche macht das der
  Browser.
- Der Anfang der `id` sagt, wo ein Text steht: `interface.` Oberfläche, `event` Ereignisse und ihre
  Benachrichtigungen, `service` Fehlermeldungen und Ergebnisse, `report` Reifeprotokoll, `value`
  einzelne Wörter in Aufzählungen geänderter Werte.
- Der Teil nach `#` hängt am deutschen Text. Ändert ein Update ihn, zählt die alte Übersetzung nicht
  mehr und der Text steht wieder unter „Fehlende Texte“.

## Mit einer KI

Die ganze Datei ist für die meisten Chats zu lang. Die KI kann sie in Teilen zurückgeben, jeder
Teil lässt sich für sich hochladen. Was dann noch fehlt, liefert „Fehlende Texte“ für die nächste
Runde. Eine Anweisung, die passt:

> Übersetze die Datei ins Französische. Es sind die Texte der Steuerung eines Reifeschranks für
> Salami und Schinken. Gib JSON zurück mit `format`, `language` und `name` wie in der Datei und
> `texts` mit nur `id` und `translation`. Halte dich an die `hints` in der Datei. Teile die Antwort
> in mehrere Dateien mit je 300 Texten auf.

## Was nicht übersetzt wird

- Das Protokoll des Dienstes unter „Ereignisse“ > „Protokoll“, „Was ist neu“ und das
  Benutzerhandbuch: Sie sind bei einer hochgeladenen Sprache englisch.
- Eigene Namen und Texte, etwa von Programmen, Phasen und Benutzern.
- Das Display am Schrank, die Beschreibung der API und die Kommandozeile.
- Das Reifeprotokoll als PDF hat nur westeuropäische Buchstaben. Andere verlieren dort ihren Akzent
  (aus `ł` wird `l`), in Schriften wie Griechisch und Kyrillisch ist das PDF englisch.
- Die Oberfläche läuft von links nach rechts, für Arabisch oder Hebräisch ist sie nicht gemacht.

Die Übersetzungen liegen in der Datenbank und sind damit in jedem Backup.
