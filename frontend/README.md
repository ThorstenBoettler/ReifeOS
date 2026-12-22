# ReifeOS-Oberfläche

Die Weboberfläche von ReifeOS: Vue 3 mit TypeScript, gebaut mit Vite. Der Dienst auf dem Pi
liefert sie selbst aus, unter derselben Adresse wie die API
(`http://<name-des-pi>.local:8080/`). Node.js braucht nur der PC, nicht der Pi.

| Teil                              | Wofür                                                       |
| --------------------------------- | ----------------------------------------------------------- |
| Vue 3, vue-router, Pinia          | Seiten, Navigation, Zustand (angemeldet, später Live-Werte) |
| vue-i18n                          | Deutsch und Englisch, nach Sprache des Browsers             |
| openapi-fetch, openapi-typescript | Aufrufe der API mit Typen aus ihrer OpenAPI-Beschreibung    |
| Vitest, Vue Test Utils, happy-dom | Tests einzelner Teile ohne Browser                          |
| Playwright                        | Browsertests gegen den echten Dienst mit Simulator          |

Alle Pakete, die in die Oberfläche eingebaut werden, stehen unter freien Lizenzen (MIT).
Die Bausteine (Dialoge, Auswahllisten, Meldungen) kommen ab Schritt 4.2 von
[Reka UI](https://reka-ui.com), ohne eigenes Aussehen; das Aussehen ist eigenes CSS nach den
Mockups (entschieden am 22.12.2026). PrimeVue aus dem Plan scheidet aus: Ab Version 5 steht
es unter einer eigenen Lizenz mit Schlüssel, die nicht zur GPL passt.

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

## Aufbau

| Datei                         | Inhalt                                                                   |
| ----------------------------- | ------------------------------------------------------------------------ |
| `src/main.ts`                 | startet die App, schickt bei abgelaufener Sitzung zur Anmeldung          |
| `src/router.ts`               | Seiten; alles außer der Anmeldung braucht einen angemeldeten Browser     |
| `src/api/client.ts`           | Aufrufe der API, Fehler mit dem Grund des Dienstes                       |
| `src/stores/auth.ts`          | Passwort gesetzt? Angemeldet? Einrichten, Anmelden, Abmelden             |
| `src/i18n.ts`, `src/locales/` | Sprachen und Texte                                                       |
| `src/views/`                  | Seiten: Anmeldung, Übersicht (vorerst nur Systeminfo)                    |
| `src/styles/base.css`         | Farben der Mockups, hell und dunkel nach System; das Design folgt in 4.2 |
| `scripts/compress.mjs`        | gzip-Kopien nach dem Bau                                                 |
| `e2e/`                        | Playwright-Tests und der Start des Dienstes dafür                        |

Der Dienst schickt die Seiten mit einer Content-Security-Policy: Skripte, Styles und
Verbindungen nur vom Pi selbst. Was davon abweicht, meldet der Browser in den
Playwright-Tests als Fehler.
