# Arbeitsweise

ReifeOS wächst in kleinen, prüfbaren Änderungen. Diese Regeln gelten für jede.

## Eine Änderung, ein Pull Request

- Jede Änderung bekommt einen eigenen Branch mit einem kurzen, sprechenden Namen.
- Sie wird erst nach `main` zusammengeführt, wenn die CI grün ist und geprüft ist, dass
  sie tut, was sie soll.
- Commit-Nachrichten und Pull Requests auf Deutsch, Code, Kommentare und Bezeichner
  auf Englisch.

## Versionen

Seit 0.1.0 (23.12.2026, alle Grundfunktionen drin) bekommt jede Änderung, die man am Pi
sieht oder merkt, eine eigene Versionsnummer. Der Dienst meldet sie beim Start, die
Oberfläche zeigt sie in der Seitenleiste und unter „Was ist neu“.

- **Fehlerbehebung:** die letzte Stelle hoch, 1.0.0 → 1.0.1.
- **Neue Funktion:** die mittlere Stelle hoch und die letzte auf 0, 1.0.3 → 1.1.0.
- **1.0.0** (26.12.2026) ist die erste vollständige Version, mit Gesamtdokumentation und
  Benutzerhandbuch.
- Nur Tests, Doku, CI oder Werkzeuge für die Entwicklung: keine neue Nummer.

Der Pull Request setzt die Nummer selbst und schreibt ganz oben in
[`CHANGELOG.md`](../CHANGELOG.md) einen Abschnitt mit Datum. Er ist für den Betreiber
geschrieben, nicht für Entwickler: was er merkt, in einfachen Worten.

```markdown
## 1.0.1 (TT.MM.JJJJ)

### Behoben

- Die Webcam liefert auch beim zweiten Bild gleich hintereinander ein Bild.
```

Die Abschnitte heißen je nach Inhalt „Neu“, „Geändert“ und „Behoben“.

Denselben Abschnitt bekommt [`CHANGELOG.en.md`](../CHANGELOG.en.md) auf Englisch, denn die
Oberfläche zeigt „Was ist neu“ in ihrer Sprache: dieselbe Überschrift mit Nummer und Datum,
darunter „New“, „Changed“ und „Fixed“ mit gleich vielen Einträgen. Seiten, Knöpfe und Felder
heißen darin so wie in der englischen Oberfläche (`frontend/src/locales/en.ts`).

Die Nummer steht an drei Stellen, die diese Befehle setzen (mit der neuen Nummer):

```sh
cd backend && uv version 1.0.1                             # pyproject.toml und uv.lock
cd ../frontend && npm version 1.0.1 --no-git-tag-version   # package.json und package-lock.json
npm run api                                                # openapi.json
```

`backend/tests/test_version.py` prüft, dass alle Stellen und der neueste Abschnitt im
Changelog dieselbe Nummer haben und dass der englische Changelog zum deutschen passt. Laufen
zwei Pull Requests gleichzeitig, holt der, der als zweiter gemergt wird, `main` herein und
nimmt die nächste freie Nummer; sein Abschnitt kommt über den des anderen.

## Release

Eine Version kommt zu den Pis, wenn sie auf GitHub als Release erscheint. Das passiert nicht
bei jedem Merge, sondern erst, wenn Thorsten es freigibt (das Repository ist öffentlich, ein
Release ist sofort für alle sichtbar und jeder Pi bietet es zum Update an).

1. Der Pull Request mit der neuen Nummer ist gemergt, `main` ist grün.
2. Tag setzen und pushen (mit der Nummer aus `CHANGELOG.md`):

   ```sh
   git switch main && git pull
   git tag -a v1.0.0 -m "ReifeOS 1.0.0"
   git push origin v1.0.0
   ```

3. Der Workflow *Release* (`.github/workflows/release.yml`) prüft, dass Tag, `pyproject.toml`,
   `package.json` und `CHANGELOG.md` dieselbe Nummer haben, baut die Update-Datei
   `reifeos-1.0.0-update.tar.gz` und legt den Release an. Sein Text sind die Abschnitte aus dem
   Changelog seit dem vorigen Release, also auch die der Versionen, die keinen bekommen haben.
   Danach baut er das SD-Karten-Image (etwa 10 Minuten) und legt es mit Prüfsumme und der Datei
   für den Raspberry Pi Imager dazu. Die Imager-Datei zeigt auf den Download im Release, sie
   funktioniert also nur, solange der Release besteht.
4. Die Pis sehen den Release beim nächsten täglichen Nachsehen oder sofort mit „Nach Updates
   suchen“.

Ein Release lässt sich auf GitHub löschen, ein Pi, der schon aktualisiert hat, bleibt aber auf
der Version. Einen Fehler behebt darum immer eine neue Nummer, nie ein neu gesetzter Tag.

Ändert ein Pull Request `release.yml` oder das Format der Update-Datei, läuft der Workflow zur
Probe mit und legt Update-Datei und Release-Text als Artefakt ab, ohne Release.

### Was das Update von jeder neuen Version braucht

Ein Update läuft mit dem Code der **alten** Version (`backend/src/reifeos/update/job.py`), die
neue muss also zu dem passen, was ältere Versionen von ihr erwarten. Diese Stellen dürfen sich
nur so ändern, dass ältere Versionen sie weiter benutzen können:

- Die Update-Datei: `reifeos-<v>/manifest.json` (Format 1) mit Wheel, `requirements.txt` und
  `deploy/` (`reifeos/update/bundle.py`).
- `deploy/install.sh --prepare` (legt nur `/opt/reifeos/versions/<v>` an, der alte Dienst läuft
  weiter) und `deploy/install.sh --activate` (Systemdateien, Konfiguration, schaltet
  `/opt/reifeos/current` um, startet nichts).
- `reifeos --version`, `reifeos config` (prüft die Konfiguration), `reifeos database backup`,
  `reifeos database migrate` und `reifeos database restore`.
- Der Dienst antwortet nach dem Start auf `GET /api/auth` mit 200.
- `CHANGELOG.md` liegt im Hauptordner und hat je Version eine Überschrift
  `## X.Y.Z (TT.MM.JJJJ)`. Ab 0.11.2 liest der Pi sie am Tag der neuen Version und zeigt vor dem
  Update alles seit der laufenden. Ab 0.13.0 liest er genauso die `CHANGELOG.en.md` für die
  englische Oberfläche.

Neue Migrationen müssen auf einer Datenbank der Vorversion laufen. Zurück geht es nur mit der
Sicherung, die das Update vorher anlegt (`<data_dir>/update/before-<v>.sqlite3`).

## Erst Simulation, dann Hardware

Jede Funktion läuft zuerst gegen den simulierten Schrank am PC, danach auf dem
Test-Pi. Der Pi im Schrank kommt erst beim [Testlauf](testlauf-schrank.md) und bei der
Umstellung dran.

## Prüfungen lokal

Im Ordner `backend/`, dieselben Prüfungen wie in der CI:

```sh
uv run ruff format          # formatieren
uv run ruff check --fix     # Lint
uv run mypy                 # Typprüfung (strict)
uv run pytest               # Tests
```

Im Ordner `frontend/` (Oberfläche):

```sh
npm run format              # formatieren (Prettier, ESLint)
npm run lint                # Lint und Formatierung prüfen
npm test                    # Vitest
npm run build               # Typprüfung (vue-tsc) und Bau nach backend/src/reifeos/web
npm run e2e                 # Playwright gegen den echten Dienst mit Simulator (nach build)
```

Ändert sich die API, danach `npm run api` im Ordner `frontend/`: Das schreibt die
OpenAPI-Beschreibung nach `frontend/openapi.json` und erzeugt daraus die TypeScript-Typen
(`src/api/schema.d.ts`). Ein Test des Backends meldet, wenn `openapi.json` veraltet ist.

Buchstaben, Symbole und Tasten des Displays am Schrank zeichnet `npm run display` im Ordner
`frontend/` mit der Schrift und den Symbolen der Oberfläche, nach
`backend/src/reifeos/display_data/`. Das ist nur nötig, wenn sich dort etwas ändern soll.
Dann in `frontend/scripts/display-sheets.mjs` auch `VERSION` erhöhen: Die Bilder stecken in
der Firmware des Displays und müssen neu aufgespielt werden. Alles andere am Aussehen
(`display_pages.py`) braucht keine neue Firmware.

Die Schrift im Reifeprotokoll (PDF) schneidet `npm run report-fonts` im Ordner `frontend/`
aus der Schrift der Oberfläche zu, nach `backend/src/reifeos/report/fonts/`. Das ist nur
nötig, wenn Archivo neuer wird oder ein Zeichen fehlt.

Wer die Skripte in `backend/deploy/` oder `image/` ändert, prüft sie zusätzlich mit
`shellcheck -x backend/deploy/*.sh image/*.sh` (am Mac: `brew install shellcheck`), und
im Ordner `backend/` mit `uv run ruff format ../image` und `uv run ruff check ../image`
(mypy und pytest nehmen `image/` von selbst mit).

## Texte in zwei Sprachen

Die Oberfläche gibt es auf Deutsch und Englisch. Ihre eigenen Texte stehen in
`frontend/src/locales/de.ts` und `en.ts`. Was der Dienst schreibt, also Ereignisse,
Fehlermeldungen und Benachrichtigungen, schreibt er auf Deutsch, das Englische dazu steht in
`backend/src/reifeos/translate_en.py`:

- Wer einen solchen Text neu schreibt oder ändert, trägt dort den englischen nach.
  `backend/tests/test_translate.py` nennt jeden, der fehlt.
- Der bisherige deutsche Text bleibt mit seiner Übersetzung stehen: In der Datenbank liegen
  noch Ereignisse mit dem alten Wortlaut.
- Fehler der API laufen über `problem()` oder eine Ausnahme, dann kommt `detail_en` von selbst
  dazu. Ein neues Feld mit einem Text des Dienstes bekommt eines mit `_en` daneben (die Klasse
  `Said` in `api/common.py` macht das für `message`), und die Oberfläche wählt mit
  `useServiceText()`.
- Die Texte des Reifeprotokolls stehen in `report/words.py`: Im Aufbau der Seiten steht
  `words("Phasen")`, in `ENGLISH` das Englische dazu. Auch hier nennt ein Test, was fehlt.
- Datenbank und Kommandozeile bleiben Deutsch.
- Benachrichtigungen und das Protokoll des Dienstes kommen in der Systemsprache
  (`system.language`). Im Code steht eine Zeile fürs Protokoll auf Englisch
  (`logger.info("Relay %s %s (%s)", …)`), das Deutsche dazu in `backend/src/reifeos/logtexts.py`
  mit denselben Platzhaltern in derselben Reihenfolge. `backend/tests/test_logtexts.py` nennt
  jede Zeile, die fehlt. Zeilen aus Bibliotheken und Tracebacks bleiben, wie sie sind.
- Weitere Sprachen lädt ein Admin als [Sprachdatei](sprachdatei.md) hoch. Neue Texte stehen von
  selbst in der Vorlage, dafür ist nichts zu tun. Ein geänderter deutscher Text gilt dort als neuer
  Text: Seine Übersetzungen fehlen, bis jemand sie nachträgt, also nicht ohne Grund umformulieren.
- Die Felder mit `_en` sind bei einer hochgeladenen Sprache in dieser. Im Code der API macht das
  `translated()` (`api/page_language.py`), in der Oberfläche heißt es darum immer
  `locale === 'de' ? deutsch : anderes`, nie `locale === 'en'`.

## Code aus Pi-Ager übernehmen

Pi-Ager steht unter der GPL v3, ReifeOS deshalb auch (`GPL-3.0-only`, weil Pi-Ager
keine spätere Version erlaubt). Jede Datei mit übernommenem Code bekommt diesen Kopf:

```python
# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/<pfad>.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
```

Die Originalfunktion dient im Test als Referenz: Bei gleichen Eingaben muss die neue
Funktion dieselben Entscheidungen treffen. Abweichungen sind nur erlaubt, wenn sie
einen Fehler beheben, und werden im Test begründet. Größere Teile des Originals liegen
unverändert in `backend/tests/piager_reference.py` (Regelung, Timer, Abtauen und
Stromprüfung aus `pi_ager_loop.py`), `backend/tests/piager_agingtable_reference.py`
(Reifetabellen aus `pi_ager_cl_agingtable.py`),
`backend/tests/piager_monitoring_reference.py` (Grenzwerte, Befeuchterprüfung, USV,
Netzwächter aus `pi_ager_loop.py` und der Schalter aus `pi_ager_cl_switch_control.py`),
`backend/tests/piager_mcp3204_reference.py` (Wandler und Umrechnung der
Fleischfühler und des Stromsensors aus `mcp3204.py` und `pi_ager_mcp3204.py`),
`backend/tests/piager_hx711_reference.py` (Waagen aus `pi_ager_cl_sensor_hx711.py` und
`pi_ager_cl_scale.py`), `backend/tests/piager_nextion_reference.py` (Protokoll aus
`pi_ager_nextion/`, Seiten und Tasten aus `pi_ager_cl_nextion.py`) und
`backend/tests/piager_mithermometer_reference.py` (MiThermometer aus
`ATC_MiThermometer/ATC_xxxxxx.py` und `pi_ager_cl_sensor_MiThermometer.py`), nur mit
Ersatz für Datenbank, Uhr, GPIO, SPI, serielle Schnittstelle und Bluetooth drumherum;
ruff lässt diese Dateien deshalb aus.

Neue Dateien ohne Pi-Ager-Code tragen nur die erste Zeile.

## Datenbank

- SQLite im WAL-Modus, Datei `reifeos.sqlite3` im Datenverzeichnis
  (`/var/lib/reifeos` auf dem Pi).
- Geschrieben wird nur über `Database.write(funktion)`: Die Funktion läuft komplett in
  einer Transaktion auf der einzigen schreibenden Verbindung. Wirft sie eine Ausnahme,
  wird alles zurückgerollt und die Ausnahme kommt beim Aufrufer an.
- Jede Schemaänderung ist eine neue Datei `backend/src/reifeos/db/migrations/NNNN_name.sql`.
  Eine zusammengeführte Migration wird nie mehr geändert. Der Dienst spielt fehlende
  Migrationen beim Start ein; eine Datenbank mit neuerem Schema lehnt er ab.

## Benutzerhandbuch

Das [Benutzerhandbuch](handbuch/README.md) erklärt die Bedienung, getrennt nach Nutzern und
Admins. Es gibt es auf Deutsch und in `docs/handbuch/en/` auf [Englisch](handbuch/en/README.md).
Eine Änderung, die man in der Oberfläche oder am Display merkt, ändert im selben Pull Request auch
das Kapitel dazu, in beiden Sprachen.

- Die Dateien heißen in beiden Sprachen gleich, auch die Bilder. Ein Kapitel hat darin gleich viele
  Überschriften, Tabellen und Bilder, und Links bleiben in der eigenen Sprache.
- Seiten, Knöpfe und Felder heißen wie in `frontend/src/locales/de.ts`, in „Anführungszeichen“, auf
  Englisch wie in `en.ts`, in “quotation marks”.
- Bilder liegen als WebP in `docs/handbuch/bilder/` und `docs/handbuch/en/bilder/`, höchstens
  1600 Pixel breit. Sie zeigen die Oberfläche in der Sprache des Kapitels und einen simulierten
  Schrank mit erfundenen Namen, Adressen und Werten, nie einen echten. Nur das Bild vom Display ist
  für beide dasselbe, denn das Display spricht nur Deutsch.
- Technik gehört in die READMEs und die übrige Dokumentation, nicht ins Handbuch.
- Der Bau der Oberfläche nimmt das Handbuch mit auf (`frontend/README.md`). Ein neues Kapitel
  gehört darum in die Tabelle auf der ersten Seite, Links auf Kapitel und Bilder sind relativ, und
  an HTML geht nur `<img>` mit `src`, `alt` und `width`. Die Tests melden, was nicht passt.
