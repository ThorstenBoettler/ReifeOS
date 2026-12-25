# ReifeOS-Oberfläche

Die Weboberfläche von ReifeOS: Vue 3 mit TypeScript, gebaut mit Vite. Der Dienst auf dem Pi
liefert sie selbst aus, unter derselben Adresse wie die API
(`http://<name-des-pi>.local:8080/`). Node.js braucht nur der PC, nicht der Pi.

| Teil                              | Wofür                                                    |
| --------------------------------- | -------------------------------------------------------- |
| Vue 3, vue-router, Pinia          | Seiten, Navigation, Zustand (angemeldet, Live-Werte)     |
| vue-i18n                          | Sprachen, nach der des Browsers oder nach Wahl           |
| Reka UI                           | Bausteine ohne eigenes Aussehen (Auswahl, Dialoge, Tabs) |
| Lucide (`@lucide/vue`)            | Symbole, dieselben wie in den Mockups                    |
| Archivo (`@fontsource-variable`)  | Schrift der Mockups, liegt im Paket statt bei Google     |
| openapi-fetch, openapi-typescript | Aufrufe der API mit Typen aus ihrer OpenAPI-Beschreibung |
| marked                            | liest beim Bau das Benutzerhandbuch (Markdown)           |
| Vitest, Vue Test Utils, happy-dom | Tests einzelner Teile ohne Browser                       |
| Playwright                        | Browsertests gegen den echten Dienst mit Simulator       |

Alles, was in die Oberfläche eingebaut wird, steht unter Lizenzen, die zur GPL passen: MIT,
ISC (Lucide), Apache-2.0 (Teile von Reka UI) und die SIL Open Font License für Archivo
(Urheber und Lizenz stehen in den Schriftdateien). [Reka UI](https://reka-ui.com) bringt nur Verhalten und
Zugänglichkeit mit, das Aussehen ist eigenes CSS nach den Mockups (entschieden am
22.12.2026). PrimeVue scheidet aus: Ab Version 5 steht es unter einer eigenen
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

Neue Seiten kommen in `src/navigation.ts`; der Router baut daraus seine Einträge, mit dem
Inhalt aus `VIEWS` und, falls die Seite eine hat, der Statuszeile oben rechts aus `ACTIONS`
(benannte Ansicht `actions` im Rahmen).

## Benutzer und Rollen

`src/stores/auth.ts` kennt den angemeldeten Benutzer und seine Rolle (`viewer`, `user`,
`admin`). `auth.may(role)`, `auth.mayOperate` und `auth.isAdmin` sagen, was die Seite anbieten
soll; geprüft wird jede Aktion im Dienst
([Backend-README](../backend/README.md#benutzer-und-rollen)).

- Welche Rolle eine Seite braucht, steht in `src/navigation.ts` (`role`). Ohne sie fehlt der
  Eintrag in der Navigation, und die Adresse führt zur Übersicht.
- Auf den Seiten fehlen die Knöpfe, die man nicht benutzen darf. Ein Viewer liest ein
  Reifeprogramm im selben Editor, nur ohne Eingaben.
- Eine neue Rolle meldet die Live-Verbindung (`account`). Seiten ohne sie merken es an der
  ersten Antwort mit 403 und fragen dann `GET /api/auth`.
- **Benutzer** (`UsersView.vue`, `src/components/users/`) verwaltet ein Admin, **Mein Konto**
  (`AccountView.vue`, `src/components/account/`) hat jeder, mit Passwort und Rolle.
- `src/roles.spec.ts` prüft für jede Rolle, welche Knöpfe die Seiten zeigen. Neue Knöpfe, die
  etwas ändern, gehören dort in die Liste.

## Live-Werte

`src/stores/live.ts` hält die Verbindung zu `/api/live` und darin den letzten Status. Eine
Seite, die Live-Werte zeigt, ruft `useLive()` auf; die erste öffnet die Verbindung, die
letzte schließt sie. Bricht sie ab, verbindet der Store sich nach 1, 2, 5 und dann alle 10
Sekunden neu und die Übersicht sagt so lange „Keine Verbindung zum Pi“. Schließt der Dienst
sie mit 4401 (nicht angemeldet), geht es zur Anmeldung. Die Uhrzeit in der Statuszeile ist
die des Pi: Der Store merkt sich den Unterschied zur Uhr des Browsers.

## Übersicht

Die Übersicht (`src/views/OverviewView.vue`, Teile in `src/components/overview/`) folgt
Mockup 1 und 3:

- **Ab 900 Pixel** die Schrankgrafik (`CabinetGraphic.vue`, SVG auf einem Raster von
  400 × 790) mit Display, Relais an ihrem Platz, Waagen und Kernfühler 1 an den Stangen.
  Licht und UV leuchten in der Zeichnung, die Umluft dreht sich, der Befeuchter dampft.
  Darunter, was keinen Platz in der Zeichnung hat (Kernfühler 2 bis 4, Licht, UV,
  Entfeuchter), und der Außenfühler. Rechts das laufende Reifeprogramm mit vier Phasen.
  Temperatur und Feuchte sind die neueste Messung, wie im Verlauf daneben. Pi-Agers
  Monitor zeigte das Mittel der letzten 40 Minuten; das zeigt weiter das Display, und
  die Grenzwerte gelten dafür.
- **Am Handy** Temperatur und Feuchte, das Programm als Karte mit allen Phasen in einem
  Balken, alle Relais als Kacheln, Waagen und Fühler als Liste.
- **Statuszeile**: Regelung läuft, angehalten, sicherer Zustand oder keine Verbindung,
  dazu Betriebsart, Uhrzeit des Pi und Anhalten (mit Rückfrage) oder Starten.
- **Hinweise** oben: sicherer Zustand, ausgefallene Sensoren, Stromausfall, schwache
  USV-Batterie, keine Verbindung.

- **Sollwerte ändern** (`SetpointDialog.vue`): Betriebsart, Temperatur und Feuchte in einem
  Dialog, am Handy als Blatt von unten (Mockup 3), siehe unten.

Den Gewichtsverlust seit Programmstart zeigt die Seite „Waagen“. Ein Ziel für den
Gewichtsverlust und „seit“ und „bis“ an den Relais aus den Mockups kennen weder Pi-Ager noch
die API; sie bleiben vorerst weg.

## Verlauf

Die Diagramme (`src/components/history/`, Seite `src/views/HistoryView.vue`) zeichnet
[uPlot](https://github.com/leeoniya/uPlot) (MIT) auf Canvas. Es wird nur mit der Seite
„Verlauf“ und dem Verlaufsfeld der Übersicht nachgeladen (66 kB, gepackt 28 kB).

- **Seite „Verlauf“:** Temperatur und Feuchte mit Sollwert, Außenfühler und Abtauen (grau
  hinterlegt), Gewicht je Waage, Fleischfühler, darunter die Relais als Streifen (je
  dunkler, desto länger waren sie im Abschnitt an). Links der neueste Wert, unter dem
  Mauszeiger der Wert dort. Alle Diagramme zeigen denselben Zeitraum und folgen derselben
  Maus.
- **Farben:** Alle Linien sind durchgezogen, jeder Messwert hat seine eigene Farbe
  (`--temp`, `--temp-outside`, `--probe-1` … in `src/styles/base.css`, hell und dunkel);
  der Sollwert ist schwarz, im dunklen Design weiß. Die Farben eines Diagramms sind auch
  bei Rot-Grün-Schwäche zu unterscheiden, bei neuen darauf achten.
- **Ein- und ausblenden:** Neben jedem Diagramm steht je Messwert ein Kästchen in der Farbe
  seiner Linie. Ohne Haken verschwindet die Linie, und die Achse passt sich den übrigen an;
  sind alle aus, bleibt nur die Liste. Der Browser merkt sich die Auswahl
  (`src/stores/hiddenSeries.ts`), sie gilt auch für die Übersicht.
- **Übersicht** (ab 900 Pixel): Temperatur, Feuchte und Relais der letzten 24 Stunden.
- **Zeitraum** 1 Std, 24 Std, 7 Tage, 30 Tage. Der Pi mittelt in der Datenbank auf etwa
  einen Wert je Pixel, auch bei 30 Tagen kommen nur so viele Werte, wie das Diagramm breit
  ist (am Handy rund 350, 30 kB).
- **Zoom:** mit der Maus einen Bereich markieren, am Handy mit zwei Fingern auseinander
  ziehen; ein Finger verschiebt. Der gezoomte Ausschnitt wird danach in feinerer Auflösung
  geladen. Doppelklick oder „Ganzer Zeitraum“ geht zurück. Auf und ab wischen bleibt beim
  Scrollen der Seite.
- **Live:** Ohne Zoom kommen neue Werte mit jeder gespeicherten Messung dazu (über die
  Live-Verbindung, höchstens alle 30 Sekunden oder einmal je Abschnitt). Die Zahlen neben
  den Diagrammen sind dann die aus dem Live-Status, wie in der Übersicht; unter dem Cursor
  und beim Zoomen die des Diagramms.
- **Lücken:** Wo der Pi länger nichts gespeichert hat (aus, Fühler weg), bricht die Linie
  ab; ein einzelner Wert dazwischen ist ein Punkt.
- **Flüssig am Handy:** Beim Zoomen zeichnet jedes Diagramm höchstens einmal je Bild, und
  nur die Diagramme, die gerade zu sehen sind.

## Einstellungen und Reifeprogramme

Gemeinsame Teile in `src/components/form/`: Zahlenfeld mit Einheit und Plus/Minus (Reka
NumberField, schreibt „15,5“), Schalter, Auswahl, und die **Leiste für ungespeicherte
Änderungen** (`UnsavedBar.vue`). Sie steht unten am Bildschirm, solange etwas nicht
gespeichert ist, sagt was („Solltemperatur von 15,0 °C auf 15,5 °C“), und meldet nach dem
Speichern Erfolg oder den Grund vom Dienst. Wer die Seite mit ungespeicherten Änderungen
verlässt, wird gefragt. `src/composables/useDraft.ts` hält den gespeicherten Stand und den
Entwurf und baut daraus den JSON-Merge-Patch.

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
- **Reifeprogramme** (`ProgramsView.vue`, Teile in `src/components/programs/`): zwei Tabs.
  „Programme“ (`ProgramsPanel.vue`) ist die Liste mit Suche, rechts das Programm mit seinen Phasen (am Handy nacheinander, `?id=`). Eine
  Phase klappt zum Bearbeiten auf; das Menü am Zeilenende verschiebt, dupliziert oder
  entfernt sie. Leere Werte heißen „wie davor“. Starten ab Phase und Stunde (ein
  laufendes Programm wird dafür beendet), Beenden, Duplizieren, Löschen mit Rückfrage.
  Änderungen am laufenden Programm übernimmt der Dienst sofort für die laufende Phase.
- **Reifeprotokolle** (`RunList.vue`, seit 0.3.0, `/programs?tab=reports`): alle Läufe, der
  neueste oben, jeder mit einem Knopf für sein PDF vom Dienst. Der Pi braucht dafür einige
  Sekunden, so lange steht „Wird erstellt …“ am Knopf. Den Dateinamen gibt der Dienst vor.
  Das PDF ist in der Sprache, in der die Oberfläche gerade steht (seit 0.16.0).
- **Dateien:** Exportiert wird als ReifeOS-Datei (`json.ts`, seit 0.4.0, mit allem, was zum
  Programm gehört, beschrieben in
  [`docs/reifeprogramm-datei.md`](../docs/reifeprogramm-datei.md)) oder als CSV (`csv.ts`) im
  Format von Pi-Agers Reifetabelle (Lüfterzeiten in Minuten, Kommentar in einfachen
  Anführungszeichen, Name aus dem Dateinamen). „Importieren“ nimmt beides und unterscheidet
  nach dem Inhalt. Beide Formate liest und schreibt der Browser; der Dienst bekommt das
  Programm über `POST /api/programs` wie aus dem Editor.

Bewusst weggelassen: das Diagramm der Programm-Sollwerte aus Mockup 2.

## Verwaltung

Alles aus Pi-Agers Seiten „Admin“ und „Benachrichtigungen“, verteilt auf vier Seiten.
Dialoge bauen auf `src/components/form/FormDialog.vue` (Formular) und `ConfirmDialog.vue`
(Rückfrage vor Neustart, Tara, Entfernen) auf; `useAction.ts` hält „läuft gerade“ und das
Ergebnis eines Knopfs, `OutcomeLine.vue` zeigt es an.

- **Benachrichtigungen** (`NotificationsView.vue`, Teile in
  `src/components/notifications/`): die Kanäle mit Einrichten, Ändern, Test senden
  und Entfernen. Welche Felder ein Kanal hat, steht in `channels.ts`. Gespeicherte
  Passwörter und Schlüssel schickt der Dienst nur als `***`; das Feld bleibt leer, und
  leer gelassen schickt die Seite `***` zurück, dann behält der Dienst den alten Wert.
  Darunter die Tabelle „Welche Ereignisse wohin“ (`events.ts`, am Handy mit Symbolen
  statt Spalten) und die Tonfolgen des Summers. Diese beiden warten
  in der Leiste für ungespeicherte Änderungen, die Kanäle speichern sofort im Dialog. Browser-Push hat statt
  Zugangsdaten eine Liste von Geräten (`PushDialog.vue`): Jedes schaltet sich selbst ein, und
  `push.ts` prüft, ob der Browser das kann (HTTPS, am iPhone nur als App).
- **System** (`SystemView.vue`, Teile in `src/components/system/`): WLAN (suchen,
  verbinden, vergessen), Hotspot, Uhrzeit und Zeitzone, Systemsprache für Nachrichten und
  Protokoll (`LanguagePanel.vue`, gilt sofort), weitere Sprachen als Datei
  (`LanguagesPanel.vue`), Backup auf eine
  NFS- oder SMB-Freigabe (das Passwort wie bei den Kanälen, nie wieder angezeigt; nach dem
  Speichern prüft die Seite gleich die Verbindung), auf Wunsch automatisch alle paar Tage,
  Neustart und Herunterfahren. Ohne Systemhelfer (am PC mit dem Simulator) sagen die Teile das, der Neustart bleibt bedienbar.
- **Waagen** (`ScalesView.vue`, `src/components/scales/`): je Waage das Gewicht, der
  Verlust seit Programmstart (erster Wert der ersten Stunde aus dem Verlauf), Tara mit
  Rückfrage, Pi-Agers Assistent in drei Schritten und „Werte eintragen“ für Referenzwert
  und Nullpunkt aus Pi-Ager.
- **Hardware** (`HardwareView.vue`, `src/components/hardware/`): welche Teile der Dienst
  nutzt (Abschnitt `[hardware]` der Konfiguration; „Ändern“ öffnet `PartsDialog.vue`, der
  Systemhelfer schreibt die Datei und startet den Dienst neu, `restart.ts` wartet darauf
  und zeigt das Ergebnis), Feuchte-Korrektur
  je Sensor, Fühlertyp je Eingang (nur die Eingänge, die der Dienst liest), was der
  Schalter mit Licht und UV macht, und neue Firmware fürs Nextion-Display, mit dem Aussehen
  von ReifeOS oder unverändert.

## Ereignisse, Webcam, Was ist neu

Jede Seite von Pi-Ager hat ein Gegenstück:

| Pi-Ager                                 | ReifeOS                                              |
| --------------------------------------- | ---------------------------------------------------- |
| Monitor                                 | Übersicht                                            |
| Diagramme                               | Verlauf                                              |
| Einstellungen (mit den Werten von Hand) | Regelung, Sollwerte ändern in der Übersicht          |
| Reifetabelle bearbeiten                 | Reifeprogramme                                       |
| Waagen-Assistent                        | Waagen                                               |
| Admin                                   | System, Hardware                                     |
| Benachrichtigungen                      | Benachrichtigungen                                   |
| Logs                                    | Ereignisse (Tabs „Ereignisse“ und „Protokoll“)       |
| Webcam                                  | Webcam                                               |
| Changelog                               | Was ist neu                                          |
| phpLiteAdmin, phpinfo                   | bewusst keins: Die Datenbank schreibt nur der Dienst |

- **Ereignisse** (`EventsView.vue`, Teile in `src/components/events/`): zwei Tabs. „Ereignisse“
  (`EventList.vue`) listet Alarme, Warnungen und Meldungen, die neuesten oben, 100 auf einmal
  und „Ältere laden“. Neue kommen live über `/api/live` dazu. Jede lässt sich als gesehen
  markieren, oder alle auf einmal; „Als CSV“ lädt alle als Datei. „Protokoll“
  (`LogPanel.vue`) zeigt die letzten Zeilen aus dem Journal des Dienstes oder des
  Systemhelfers, auf Wunsch nur Warnungen und Fehler, und speichert sie als Textdatei. Das
  ersetzt Pi-Agers Seite „Logs“ und den Blick per SSH. Der Tab steht in der Adresse
  (`/events?tab=log`, `src/components/PageTabs.vue`). Auf Englisch zeigt die Seite
  `message_en` statt `message` und lädt die CSV-Datei mit `lang=en`; die englischen Texte
  schreibt der Dienst (siehe „Texte auf Englisch“ in `backend/README.md`). Das Protokoll
  bleibt Deutsch.
- **Webcam** (`WebcamView.vue`): zwei Tabs. „Livebild“ (`src/components/webcam/LivePanel.vue`)
  zeigt ein Bild auf Knopfdruck oder alle 30 Sekunden (nur,
  solange die Seite sichtbar ist), speichern als JPEG, und daneben das Licht im Schrank wie
  auf Pi-Agers Webcam-Seite: von Hand an oder zurück zur Zeitsteuerung. Ohne Webcam verweist
  die Seite auf „Hardware“. „Timelapse“ steht im nächsten Abschnitt.
- **Was ist neu** (`ChangelogView.vue`, `src/components/changelog.ts`): die `CHANGELOG.md`
  aus dem Repository, auf Englisch die `CHANGELOG.en.md`, beim Bau eingebaut. Gelesen werden nur Überschriften, Absätze, Listen,
  `Code` und **fett**; HTML aus der Datei kommt nicht auf die Seite. Zu erreichen über die
  Versionsnummer unten in der Seitenleiste, unter „System“ und unter „Mehr“.
- **Benutzerhandbuch** (`ManualView.vue`, Teile in `src/components/manual/`): das
  [Benutzerhandbuch](../docs/handbuch/README.md) aus dem Repository, unter `/manual` und
  `/manual/nutzer/waagen`. `scripts/manual.ts` macht beim Bau aus jedem Kapitel ein Modul mit
  fertigem HTML und übernimmt die Bilder. Im Browser gibt es darum keinen Markdown-Leser, jedes
  Kapitel lädt erst beim Öffnen, und das Handbuch ist ohne Internet da. Links zwischen Kapiteln
  bleiben in der App. Links auf andere Dateien des Repositorys führen zu GitHub und öffnen wie alle
  fremden Seiten ein eigenes Fenster, denn die App auf dem Handy hat keinen Zurück-Knopf. Die Liste
  der Kapitel kommt aus den Tabellen der ersten Seite. Zu erreichen ist es für jede Rolle über die
  Seitenleiste, „Mehr“ und „System“. Auf Deutsch zeigt es die Kapitel aus `docs/handbuch/`, sonst,
  auch in hochgeladenen Sprachen, die englischen aus `docs/handbuch/en/`. Die Dateien heißen in
  beiden Ordnern gleich, ein Kapitel hat darum in jeder Sprache dieselbe Adresse.
- **Sprache** (`LanguageSwitch.vue`): Deutsch oder Englisch, neben Hell/Dunkel in der
  Seitenleiste und unter „Mehr“. Ohne Wahl gilt die Sprache des Browsers. Die Wahl steht im
  Browser (`localStorage`). Pi-Agers gettext-Übersetzungen gehören zu seinen PHP-Seiten und
  passen nicht zu den neuen; die Texte sind darum neu geschrieben, Deutsch und Englisch in
  `src/locales/`, und ein Test prüft, dass beide dieselben Schlüssel haben. Was der Dienst
  schreibt (Ereignisse, Fehler, Ergebnisse), schickt er in beiden Sprachen; `useServiceText.ts`
  und für Fehler `useErrorText.ts` nehmen den Text, der zur Seite passt.
- **Weitere Sprachen** ([`docs/sprachdatei.md`](../docs/sprachdatei.md)): `npm run build` schreibt
  alle Texte aus `src/locales/` nach `texts.json` (`vite.config.ts`), daraus macht der Dienst die
  Sprachdatei. Beim Öffnen fragt `stores/languages.ts` nach den hochgeladenen Sprachen und holt
  die Texte der gewählten; was fehlt, ist englisch. Eine Übersetzung ist einfacher Text, Zeichen
  mit Bedeutung für vue-i18n (`@`, `|`, `{`) maskiert `locales/texts.ts`. Zwischen Deutsch und
  Englisch wechselt die Seite sofort, für eine hochgeladene Sprache lädt sie neu, weil auch die
  Texte des Dienstes auf der Seite dann von dort kommen.

## Timelapse

Seit 0.5.0 gibt es auf der Seite „Webcam“ den Tab „Timelapse“ (`/webcam?tab=timelapse`, Teile
in `src/components/timelapse/`). Die Bilder nimmt der Dienst auf (siehe `backend/README.md`),
hier lässt sich die Aufnahme starten und beenden, der Abstand einstellen, und jede Timelapse
ansehen, als Video speichern oder löschen.

Das Video entsteht im Browser (`video.ts`), damit der Pi Zero 2 W seine Zeit für die Regelung
behält. Dafür gibt es zwei Wege:

| Adresse                      | Weg                                                                                                                                                               | Dauer                         |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------- |
| `https://…` oder `localhost` | WebCodecs, H.264 in MP4; die Datei schreibt [Mediabunny](https://mediabunny.dev) (MPL-2.0), das erst beim ersten Video geladen wird                               | so schnell die Bilder kommen  |
| `http://…`                   | Browser verstecken WebCodecs hier. Die Bilder laufen darum über ein Canvas, das `MediaRecorder` aufnimmt, als MP4 oder, wenn der Browser das nicht kann, als WebM | so lange, wie das Video läuft |

`frames.ts` holt die Bilder: 12 voraus, 3 zur gleichen Zeit, und gibt sie gleich wieder frei,
denn entpackt braucht jedes über 1 MB. Fehlt eins oder ist es kaputt, wird es ausgelassen;
eine kurze Lücke im WLAN bricht das Video nicht ab. Der Player im Fenster malt dasselbe wie
später das Video, mit Tag und Uhrzeit in der Ecke, wenn gewünscht. Das letzte Bild bleibt 1,5
Sekunden stehen. „Teilen“ (Fotos, WhatsApp) gibt es am Handy nur über HTTPS.

## App auf dem Handy

ReifeOS lässt sich wie eine App auf den Startbildschirm legen. Dafür gibt es
`public/manifest.webmanifest` (Name, Farben, Start unter `/`, ohne Browserleiste), Symbole
in `public/icons/` und `apple-touch-icon` für iPhone und iPad. Das Symbol für iPhone und
iPad schreibt der Bau als `data:`-URI direkt in `index.html` (`inlineTouchIcon` in
`vite.config.ts`): Seit iOS 27 lädt „Zum Home-Bildschirm“ das Symbol mit einem eigenen
Lader, der es von keiner Adresse bekommt, egal was der Server antwortet. Die Symbole erzeugt
`node scripts/icons.mjs` aus dem Logo (Playwright zeichnet sie; nur nach einer Änderung am
Logo nötig).

- Über **HTTPS** (etwa mit Nginx Proxy Manager vor dem Pi, siehe
  [Backend-README](../backend/README.md#über-https-mit-einem-reverse-proxy)) installiert
  Android sie als echte App, und `public/sw.js` registriert sich: Er hält nur die Seite
  `offline.html` bereit, die erscheint, wenn der Pi nicht erreichbar ist, und zeigt die
  Nachrichten des [Browser-Push](../backend/README.md#browser-push) an, auch bei geschlossener
  App. Daten speichert er nicht, denn die Werte sollen live vom Pi kommen.
- Über **http** im Heimnetz geht auf Android nur „Zum Startbildschirm hinzufügen“ (eine
  Verknüpfung, die im Browser öffnet), am iPhone „Zum Home-Bildschirm“. Einen Service Worker
  gibt es dort nicht, Browser erlauben ihn nur über HTTPS.

## Aufbau

| Datei                           | Inhalt                                                               |
| ------------------------------- | -------------------------------------------------------------------- |
| `src/main.ts`                   | startet die App, schickt bei abgelaufener Sitzung zur Anmeldung      |
| `src/navigation.ts`             | die Seiten: Pfad, Symbol, Gruppe, Tab am Handy, nötige Rolle         |
| `src/router.ts`                 | Seiten; alles außer der Anmeldung braucht einen angemeldeten Browser |
| `src/api/client.ts`             | Aufrufe der API, Fehler mit dem Grund des Dienstes                   |
| `src/stores/`                   | Anmeldung, Hell/Dunkel, Version und Hardware, Live-Verbindung        |
| `src/i18n.ts`, `src/locales/`   | Sprachen und Texte                                                   |
| `src/components/`               | Rahmen mit Navigation, Logo, Hell/Dunkel, Sprache, Changelog-Leser   |
| `src/components/overview/`      | Übersicht: Schrankgrafik, Statuszeile, Programm, Kacheln, Hinweise   |
| `src/components/history/`       | Verlauf: Diagramme mit uPlot, Zoom, Daten aus der API                |
| `src/components/form/`          | Felder, Dialoge, Leiste für ungespeicherte Änderungen                |
| `src/components/notifications/` | Kanäle, Browser-Push, Ereignisse je Kanal, Tonfolgen                 |
| `src/components/system/`        | WLAN, Hotspot, Uhrzeit, Sprachen, Backup, Neustart                   |
| `src/components/account/`       | das eigene Passwort                                                  |
| `src/components/users/`         | Benutzer anlegen und ändern                                          |
| `src/components/scales/`        | Waage mit Tara, Assistent und Werten von Hand                        |
| `src/components/hardware/`      | Verbaute Komponenten, Display-Firmware, Entwurf der Hardware-Seite   |
| `src/components/events/`        | Ereignisliste, Protokoll, Dateien speichern                          |
| `src/components/programs/`      | Programme mit Editor, Import und Export, Reifeprotokolle             |
| `src/views/`                    | die Seiten, eine Datei je Seite                                      |
| `src/styles/base.css`           | Farben hell und dunkel, Schrift, Knöpfe, Felder, Flächen             |
| `public/theme.js`               | Hell oder Dunkel vor dem ersten Zeichnen                             |
| `public/manifest.webmanifest`   | App auf dem Handy, mit `icons/`, `sw.js` und `offline.html`          |
| `scripts/icons.mjs`             | Symbole der App aus dem Logo                                         |
| `scripts/compress.mjs`          | gzip-Kopien nach dem Bau                                             |
| `scripts/display-sheets.mjs`    | Buchstaben und Symbole fürs Display (`npm run display`)              |
| `scripts/report-fonts.py`       | Schrift fürs Reifeprotokoll als PDF (`npm run report-fonts`)         |
| `src/testing/`                  | Ersatz für API, WebSocket und uPlot in den Vitest-Tests              |
| `e2e/`                          | Playwright-Tests, der Start des Dienstes und 30 Tage Testverlauf     |

Der Dienst schickt die Seiten mit einer Content-Security-Policy: Skripte, Styles und
Verbindungen nur vom Pi selbst. Was davon abweicht, meldet der Browser in den
Playwright-Tests als Fehler. Die Playwright-Tests laufen in zwei Gruppen: erst die
Anmeldung (sie legt das Passwort fest, `login.spec.ts`), dann die Seiten (`pages.spec.ts`,
`overview.spec.ts`, `history.spec.ts`, `settings.spec.ts`, `programs.spec.ts`,
`reports.spec.ts`, `admin.spec.ts`, `more.spec.ts`, `timelapse.spec.ts`, `users.spec.ts`).
Sie melden sich nur mit dem Passwort an, darum löscht `users.spec.ts` seine Benutzer wieder. Den Systemhelfer gibt es dort nicht; `admin.spec.ts` und
`more.spec.ts` ersetzen seine Antworten mit `page.route`. Service Worker sind in den
Browsertests aus, sonst läge zwischen Test und Dienst ein Zwischenspeicher. Vor dem Start legt `e2e/seed-history.py` 30 Tage
erfundenen Verlauf an (ein Wert je Minute, Abtauen alle acht Stunden, eine Pause von zwei
Stunden), damit die Diagramme etwas zum Zeigen und Zoomen haben.
