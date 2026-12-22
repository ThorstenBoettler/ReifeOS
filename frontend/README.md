# ReifeOS-Oberfläche

Die Weboberfläche von ReifeOS: Vue 3 mit TypeScript, gebaut mit Vite. Der Dienst auf dem Pi
liefert sie selbst aus, unter derselben Adresse wie die API
(`http://<name-des-pi>.local:8080/`). Node.js braucht nur der PC, nicht der Pi.

| Teil                              | Wofür                                                           |
| --------------------------------- | --------------------------------------------------------------- |
| Vue 3, vue-router, Pinia          | Seiten, Navigation, Zustand (angemeldet, später Live-Werte)     |
| vue-i18n                          | Deutsch und Englisch, nach Sprache des Browsers                 |
| Reka UI                           | Bausteine ohne eigenes Aussehen (Auswahl, später Dialoge, Tabs) |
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

Die Seiten selbst sind noch leer und sagen, welcher Schritt sie füllt und welche Pi-Ager-Seite
sie ersetzen. Neue Seiten kommen in `src/navigation.ts`; der Router baut daraus seine
Einträge.

## Aufbau

| Datei                         | Inhalt                                                               |
| ----------------------------- | -------------------------------------------------------------------- |
| `src/main.ts`                 | startet die App, schickt bei abgelaufener Sitzung zur Anmeldung      |
| `src/navigation.ts`           | die Seiten: Pfad, Symbol, Gruppe, Tab am Handy, füllender Schritt    |
| `src/router.ts`               | Seiten; alles außer der Anmeldung braucht einen angemeldeten Browser |
| `src/api/client.ts`           | Aufrufe der API, Fehler mit dem Grund des Dienstes                   |
| `src/stores/`                 | Anmeldung, Hell/Dunkel, Version und Hardware des Dienstes            |
| `src/i18n.ts`, `src/locales/` | Sprachen und Texte                                                   |
| `src/components/`             | Rahmen mit Navigation, Logo, Hell/Dunkel-Schalter, Platzhalter       |
| `src/views/`                  | Seiten: Anmeldung, System, „Mehr“, Platzhalter für die übrigen       |
| `src/styles/base.css`         | Farben hell und dunkel, Schrift, Knöpfe, Felder, Flächen             |
| `public/theme.js`             | Hell oder Dunkel vor dem ersten Zeichnen                             |
| `scripts/compress.mjs`        | gzip-Kopien nach dem Bau                                             |
| `e2e/`                        | Playwright-Tests und der Start des Dienstes dafür                    |

Der Dienst schickt die Seiten mit einer Content-Security-Policy: Skripte, Styles und
Verbindungen nur vom Pi selbst. Was davon abweicht, meldet der Browser in den
Playwright-Tests als Fehler. Die Playwright-Tests laufen in zwei Gruppen: erst die
Anmeldung (sie legt das Passwort fest), dann die Seiten (`login.spec.ts`, `pages.spec.ts`).
