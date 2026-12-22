# ReifeOS-Oberfläche

Die Weboberfläche von ReifeOS: Vue 3 mit TypeScript, gebaut mit Vite. Der Dienst auf dem Pi
liefert sie selbst aus, unter derselben Adresse wie die API
(`http://<name-des-pi>.local:8080/`). Node.js braucht nur der PC, nicht der Pi.

| Teil                              | Wofür                                                           |
| --------------------------------- | --------------------------------------------------------------- |
| Vue 3, vue-router, Pinia          | Seiten, Navigation, Zustand (angemeldet, Live-Werte)            |
| vue-i18n                          | Deutsch und Englisch, nach Sprache des Browsers                 |
| Reka UI                           | Bausteine ohne eigenes Aussehen (Auswahl, Dialoge, später Tabs) |
| Lucide (`@lucide/vue`)            | Symbole, dieselben wie in den Mockups                           |
| Archivo (`@fontsource-variable`)  | Schrift der Mockups, liegt im Paket statt bei Google            |
| openapi-fetch, openapi-typescript | Aufrufe der API mit Typen aus ihrer OpenAPI-Beschreibung        |
| Vitest, Vue Test Utils, happy-dom | Tests einzelner Teile ohne Browser                              |
| Playwright                        | Browsertests gegen den echten Dienst mit Simulator              |

Alles, was in die Oberfläche eingebaut wird, steht unter Lizenzen, die zur GPL passen: MIT,
ISC (Lucide), Apache-2.0 (Teile von Reka UI) und die SIL Open Font License für Archivo
(Urheber und Lizenz stehen in den Schriftdateien). [Reka UI](https://reka-ui.com) bringt nur Verhalten und
Zugänglichkeit mit, das Aussehen ist eigenes CSS nach den Mockups (entschieden am
22.12.2026). PrimeVue aus dem Plan scheidet aus: Ab Version 5 steht es unter einer eigenen
Lizenz mit Schlüssel, die nicht zur GPL passt.

## Entwickeln

```sh
npm ci              # einmal, und nach jeder Änderung an package-lock.json
npm run dev         # http://localhost:5173, die API kommt vom Test-Pi
```

Der Entwicklungsserver leitet `/api` (auch den WebSocket `/api/live`) an
`http://reifeos-test.local:8080` weiter. Mit einem Dienst am Mac statt am Pi:
`REIFEOS_API=http://localhost:8080 npm run dev`.

`npm run build` prüft die Typen und baut nach `backend/src/reifeos/web/`, mit einer
gzip-Kopie jeder größeren Datei. Von dort kommt die Oberfläche ins Python-Paket; der
Ordner steht nicht in Git. `backend/deploy/deploy.sh` baut sie vor jedem Aufspielen.

## Prüfen

```sh
npm run lint        # ESLint und Prettier (npm run format korrigiert)
npm test            # Vitest
npm run build       # mit Typprüfung (vue-tsc)
npm run e2e         # Playwright, startet den Dienst mit Simulator und leerer Datenbank
```

`npm run e2e` braucht `uv` (startet den Dienst aus `../backend`), eine gebaute Oberfläche
und einmal `npx playwright install chromium`. Der Dienst läuft dafür auf Port 8099
(`E2E_PORT`).

## Typen der API

`openapi.json` ist die Beschreibung der API, `src/api/schema.d.ts` die TypeScript-Typen
daraus. Nach einer Änderung an der API beides neu erzeugen:

```sh
npm run api
```

Ein Test im Backend meldet, wenn `openapi.json` nicht mehr zur API passt, und die CI, wenn
die Typen nicht zu `openapi.json` passen.

## Design

Farben, Schrift und Abstände kommen aus den Mockups vom 20.12.2026 (Übersicht, Programm-Editor,
Handy). Die Farben stehen als CSS-Variablen in `src/styles/base.css`, einmal für hell
und einmal für dunkel (`<html data-theme="dark">`). Welche gilt, wählt man unten in der
Seitenleiste oder unter „Mehr“: Hell, Dunkel oder Automatisch (wie das Gerät).
`public/theme.js` setzt die Wahl, bevor die Seite das erste Mal gezeichnet wird; so blitzt
eine dunkle Seite beim Laden nicht hell auf.

Ab 900 Pixel Breite gibt es die Seitenleiste wie im Desktop-Mockup, darunter oben eine
Titelzeile und unten fünf Tabs wie im Handy-Mockup. Seiten ohne eigenen Tab (Waagen,
Ereignisse, die Einstellungen) stehen unter „Mehr“. Das Logo ist der Haken aus den Mockups,
ein Platzhalter bis zum neuen Logo.

Seiten ohne Inhalt sagen, welcher Schritt sie füllt und welche Pi-Ager-Seite sie ersetzen.
Neue Seiten kommen in `src/navigation.ts`; der Router baut daraus seine Einträge, mit dem
Inhalt aus `VIEWS` und, falls die Seite eine hat, der Statuszeile oben rechts aus `ACTIONS`
(benannte Ansicht `actions` im Rahmen).

## Live-Werte

`src/stores/live.ts` hält die Verbindung zu `/api/live` (Schritt 3.3) und darin den
letzten Status. Eine Seite, die Live-Werte zeigt, ruft `useLive()` auf; die erste öffnet
die Verbindung, die letzte schließt sie. Bricht sie ab, verbindet der Store sich nach 1, 2,
5 und dann alle 10 Sekunden neu und die Übersicht sagt so lange „Keine Verbindung zum Pi“.
Schließt der Dienst sie mit 4401 (nicht angemeldet), geht es zur Anmeldung. Die Uhrzeit
in der Statuszeile ist die des Pi: Der Store merkt sich den Unterschied zur Uhr des
Browsers.

## Übersicht

Die Übersicht (`src/views/OverviewView.vue`, Teile in `src/components/overview/`) folgt
Mockup 1 und 3:

- **Ab 900 Pixel** die Schrankgrafik (`CabinetGraphic.vue`, SVG auf einem Raster von
  400 × 790) mit Display, Relais an ihrem Platz, Waagen und Kernfühler 1 an den Stangen.
  Licht und UV leuchten in der Zeichnung, die Umluft dreht sich, der Befeuchter dampft.
  Darunter, was keinen Platz in der Zeichnung hat (Kernfühler 2 bis 4, Licht, UV,
  Entfeuchter), und der Außenfühler. Rechts das laufende Reifeprogramm mit vier Phasen.
- **Am Handy** Temperatur und Feuchte, das Programm als Karte mit allen Phasen in einem
  Balken, alle Relais als Kacheln, Waagen und Fühler als Liste.
- **Statuszeile**: Regelung läuft, angehalten, sicherer Zustand oder keine Verbindung,
  dazu Betriebsart, Uhrzeit des Pi und Anhalten (mit Rückfrage) oder Starten.
- **Hinweise** oben: sicherer Zustand, ausgefallene Sensoren, Stromausfall, schwache
  USV-Batterie, keine Verbindung.

- **Sollwerte ändern** (seit 4.5, `SetpointDialog.vue`): Betriebsart, Temperatur und
  Feuchte in einem Dialog, am Handy als Blatt von unten (Mockup 3), siehe unten.

Was die Mockups darüber hinaus zeigen, kommt mit späteren Schritten: Gewichtsverlust und
Ziel der Waagen (4.7) sowie „seit“ und „bis“ an den Relais, wofür die API noch nichts
liefert.

## Verlauf

Die Diagramme (`src/components/history/`, Seite `src/views/HistoryView.vue`) zeichnet
[uPlot](https://github.com/leeoniya/uPlot) (MIT) auf Canvas. Es wird nur mit der Seite
„Verlauf“ und dem Verlaufsfeld der Übersicht nachgeladen (66 kB, gepackt 28 kB).

- **Seite „Verlauf“:** Temperatur und Feuchte mit Sollwert (gestrichelt), Außenfühler
  (dünn) und Abtauen (grau hinterlegt), Gewicht je Waage, Fleischfühler, darunter die
  Relais als Streifen (je dunkler, desto länger waren sie im Abschnitt an). Links der
  neueste Wert, unter dem Mauszeiger der Wert dort. Alle Diagramme zeigen denselben
  Zeitraum und folgen derselben Maus.
- **Übersicht** (ab 900 Pixel): Temperatur, Feuchte und Relais der letzten 24 Stunden.
- **Zeitraum** 1 Std, 24 Std, 7 Tage, 30 Tage. Der Pi mittelt in der Datenbank auf etwa
  einen Wert je Pixel, auch bei 30 Tagen kommen nur so viele Werte, wie das Diagramm breit
  ist (am Handy rund 350, 30 kB).
- **Zoom:** mit der Maus einen Bereich markieren, am Handy mit zwei Fingern auseinander
  ziehen; ein Finger verschiebt. Der gezoomte Ausschnitt wird danach in feinerer Auflösung
  geladen. Doppelklick oder „Ganzer Zeitraum“ geht zurück. Auf und ab wischen bleibt beim
  Scrollen der Seite.
- **Live:** Ohne Zoom kommen neue Werte mit jeder gespeicherten Messung dazu (über die
  Live-Verbindung, höchstens alle 30 Sekunden oder einmal je Abschnitt).
- **Lücken:** Wo der Pi länger nichts gespeichert hat (aus, Fühler weg), bricht die Linie
  ab; ein einzelner Wert dazwischen ist ein Punkt.
- **Flüssig am Handy:** Beim Zoomen zeichnet jedes Diagramm höchstens einmal je Bild, und
  nur die Diagramme, die gerade zu sehen sind.

## Einstellungen und Reifeprogramme

Seit Schritt 4.5. Gemeinsame Teile in `src/components/form/`: Zahlenfeld mit Einheit und
Plus/Minus (Reka NumberField, schreibt „15,5“), Schalter, Auswahl, und die **Leiste für
ungespeicherte Änderungen** (`UnsavedBar.vue`). Sie steht unten am Bildschirm, solange
etwas nicht gespeichert ist, sagt was („Solltemperatur von 15,0 °C auf 15,5 °C“), und
meldet nach dem Speichern Erfolg oder den Grund vom Dienst. Wer die Seite mit
ungespeicherten Änderungen verlässt, wird gefragt. `src/composables/useDraft.ts` hält
den gespeicherten Stand und den Entwurf und baut daraus den JSON-Merge-Patch.

- **Regelung** (`ControlSettingsView.vue`): alles aus Pi-Agers Einstellungsseite, was die
  Regelung betrifft, beschrieben in `src/components/settings/fields.ts` (ein Eintrag je
  Feld mit Grenzen und Einheit; Texte unter `settings.fields` und `settings.hints`).
  Felder, die in der gewählten Betriebsart nichts tun, sind ausgeblendet. Fehlt ein Teil
  (z. B. nach dem ersten Start), richtet ein Knopf ihn mit den Standardwerten ein.
- **Laufendes Programm:** Ändert man Betriebsart, Sollwerte oder Umluft und Abluft,
  sagt die Leiste (und der Dialog „Sollwerte ändern“), wann das Programm sie wieder
  umstellt, und bietet „Auch in Phase X von „Name“ speichern“ an. Das schickt
  `program_phase: true` mit; der Dienst schreibt die Werte dann in einem Zug auch in die
  laufende Phase und ins Programm.
- **Reifeprogramme** (`ProgramsView.vue`, Teile in `src/components/programs/`): Liste
  mit Suche, rechts das Programm mit seinen Phasen (am Handy nacheinander, `?id=`). Eine
  Phase klappt zum Bearbeiten auf; das Menü am Zeilenende verschiebt, dupliziert oder
  entfernt sie. Leere Werte heißen „wie davor“. Starten ab Phase und Stunde (ein
  laufendes Programm wird dafür beendet), Beenden, Duplizieren, Löschen mit Rückfrage.
  Änderungen am laufenden Programm übernimmt der Dienst sofort für die laufende Phase.
- **CSV** (`csv.ts`): Import und Export im Format von Pi-Agers Reifetabelle (Lüfterzeiten
  in Minuten, Kommentar in einfachen Anführungszeichen, Name aus dem Dateinamen), damit
  Dateien in beide Richtungen gehen.

Bewusst weggelassen: das Diagramm der Programm-Sollwerte aus Mockup 2.

## Verwaltung

Seit Schritt 4.6: alles aus Pi-Agers Seiten „Admin“ und „Benachrichtigungen“, verteilt
auf vier Seiten. Dialoge bauen auf `src/components/form/FormDialog.vue` (Formular) und
`ConfirmDialog.vue` (Rückfrage vor Neustart, Tara, Entfernen) auf; `useAction.ts` hält
„läuft gerade“ und das Ergebnis eines Knopfs, `OutcomeLine.vue` zeigt es an.

- **Benachrichtigungen** (`NotificationsView.vue`, Teile in
  `src/components/notifications/`): die fünf Kanäle mit Einrichten, Ändern, Test senden
  und Entfernen. Welche Felder ein Kanal hat, steht in `channels.ts`. Gespeicherte
  Passwörter und Schlüssel schickt der Dienst nur als `***`; das Feld bleibt leer, und
  leer gelassen schickt die Seite `***` zurück, dann behält der Dienst den alten Wert.
  Darunter die Tabelle „Welche Ereignisse wohin“ (`events.ts`, am Handy mit Symbolen
  statt Spalten) und die Tonfolgen des Summers. Diese beiden warten in der Leiste für
  ungespeicherte Änderungen, die Kanäle speichern sofort im Dialog.
- **System** (`SystemView.vue`, Teile in `src/components/system/`): WLAN (suchen,
  verbinden, vergessen), Hotspot, Uhrzeit und Zeitzone, Backup auf NFS, Passwort,
  Neustart und Herunterfahren. Ohne Systemhelfer (am PC mit dem Simulator) sagen die
  Teile das, Passwort und Neustart bleiben bedienbar.
- **Waagen** (`ScalesView.vue`, `src/components/scales/`): je Waage das Gewicht, der
  Verlust seit Programmstart (erster Wert der ersten Stunde aus dem Verlauf), Tara mit
  Rückfrage, Pi-Agers Assistent in drei Schritten und „Werte eintragen“ für Referenzwert
  und Nullpunkt aus Pi-Ager.
- **Hardware** (`HardwareView.vue`, `src/components/hardware/`): welche Teile der Dienst
  nutzt (Abschnitt `[hardware]` der Konfiguration; „Ändern“ öffnet `PartsDialog.vue`, der
  Systemhelfer schreibt die Datei und startet den Dienst neu, `restart.ts` wartet darauf
  und zeigt das Ergebnis), Feuchte-Korrektur
  je Sensor, Fühlertyp je Eingang (nur die Eingänge, die der Dienst liest), was der
  Schalter mit Licht und UV macht, und neue Firmware fürs Nextion-Display.

## Aufbau

| Datei                           | Inhalt                                                               |
| ------------------------------- | -------------------------------------------------------------------- |
| `src/main.ts`                   | startet die App, schickt bei abgelaufener Sitzung zur Anmeldung      |
| `src/navigation.ts`             | die Seiten: Pfad, Symbol, Gruppe, Tab am Handy, füllender Schritt    |
| `src/router.ts`                 | Seiten; alles außer der Anmeldung braucht einen angemeldeten Browser |
| `src/api/client.ts`             | Aufrufe der API, Fehler mit dem Grund des Dienstes                   |
| `src/stores/`                   | Anmeldung, Hell/Dunkel, Version und Hardware, Live-Verbindung        |
| `src/i18n.ts`, `src/locales/`   | Sprachen und Texte                                                   |
| `src/components/`               | Rahmen mit Navigation, Logo, Hell/Dunkel-Schalter, Platzhalter       |
| `src/components/overview/`      | Übersicht: Schrankgrafik, Statuszeile, Programm, Kacheln, Hinweise   |
| `src/components/history/`       | Verlauf: Diagramme mit uPlot, Zoom, Daten aus der API                |
| `src/components/form/`          | Felder, Dialoge, Leiste für ungespeicherte Änderungen                |
| `src/components/notifications/` | Kanäle, Ereignisse je Kanal, Tonfolgen                               |
| `src/components/system/`        | WLAN, Hotspot, Uhrzeit, Backup, Passwort, Neustart                   |
| `src/components/scales/`        | Waage mit Tara, Assistent und Werten von Hand                        |
| `src/components/hardware/`      | Teile im Schrank, Display-Firmware, Entwurf der Hardware-Seite       |
| `src/views/`                    | Seiten: Anmeldung, Übersicht, System, „Mehr“, Platzhalter            |
| `src/styles/base.css`           | Farben hell und dunkel, Schrift, Knöpfe, Felder, Flächen             |
| `public/theme.js`               | Hell oder Dunkel vor dem ersten Zeichnen                             |
| `scripts/compress.mjs`          | gzip-Kopien nach dem Bau                                             |
| `src/testing/`                  | Ersatz für API, WebSocket und uPlot in den Vitest-Tests              |
| `e2e/`                          | Playwright-Tests, der Start des Dienstes und 30 Tage Testverlauf     |

Der Dienst schickt die Seiten mit einer Content-Security-Policy: Skripte, Styles und
Verbindungen nur vom Pi selbst. Was davon abweicht, meldet der Browser in den
Playwright-Tests als Fehler. Die Playwright-Tests laufen in zwei Gruppen: erst die
Anmeldung (sie legt das Passwort fest, `login.spec.ts`), dann die Seiten (`pages.spec.ts`,
`overview.spec.ts`, `history.spec.ts`, `settings.spec.ts`, `programs.spec.ts`,
`admin.spec.ts`). Den Systemhelfer gibt es dort nicht; `admin.spec.ts` ersetzt seine
Antworten mit `page.route`. Vor dem Start legt `e2e/seed-history.py` 30 Tage
erfundenen Verlauf an (ein Wert je Minute, Abtauen alle acht Stunden, eine Pause von zwei
Stunden), damit die Diagramme etwas zum Zeigen und Zoomen haben.
