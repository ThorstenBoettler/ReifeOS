# Oberfläche

[Technische Dokumentation](README.md) › Oberfläche

ReifeOS hat zwei Oberflächen: die im [Browser](#oberfläche-im-browser) mit allen Funktionen und die auf
dem [Display am Schrank](#display-am-schrank) für das Nötigste. Was man womit tut, erklärt das
[Benutzerhandbuch](../handbuch/README.md). Hier steht, wie sie gebaut sind.

## Oberfläche im Browser

![Übersicht im Browser: links der Schrank mit Werten und Relais, rechts Reifeprogramm und Verlauf](bilder/uebersicht.png)

Die Oberfläche ist eine Single-Page-Anwendung in Vue 3 und TypeScript. Sie liegt im Ordner
[`frontend/`](../../frontend). `npm run build` übersetzt sie zu fertigen Dateien im Python-Paket, der
Dienst liefert sie aus. Auf dem Pi läuft also weder Node.js noch ein eigener Webserver.

| Baustein | Aufgabe |
| --- | --- |
| Vue 3, vue-router, Pinia | Seiten, Navigation, gemeinsamer Zustand |
| vue-i18n | Deutsch, Englisch und hochgeladene Sprachen |
| Reka UI mit eigenem CSS | Dialoge, Menüs und Schalter, die auch mit Tastatur und Screenreader gehen |
| uPlot | Diagramme, auch mit vielen Punkten schnell |
| openapi-fetch | Anfragen an die API, geprüft gegen ihre Beschreibung |
| mediabunny | baut das Timelapse-Video im Browser, nicht auf dem Pi |

### Seiten

Wer eine Seite nicht benutzen darf, sieht sie nicht im Menü. Entscheidend ist trotzdem immer die
[Prüfung im Dienst](sicherheit.md#rollen).

| Seite | Adresse | Rolle |
| --- | --- | --- |
| Übersicht | `/` | Viewer |
| Verlauf | `/history` | Viewer |
| Reifeprogramme | `/programs` | Viewer |
| Waagen | `/scales` | Viewer |
| Webcam | `/webcam` | Viewer |
| Ereignisse | `/events` | Viewer |
| Regelung | `/settings/control` | User |
| Hardware | `/settings/hardware` | Admin |
| Benachrichtigungen | `/settings/notifications` | Admin |
| System | `/settings/system` | Admin |
| Benutzer | `/settings/users` | Admin |

Dazu kommen Anmeldung, Einrichtung nach dem ersten Start, das eigene Konto, „Was ist neu“ und das
Benutzerhandbuch. Ab 900 Pixel Breite steht das Menü links, darunter unten als Leiste; was dort nicht
hineinpasst, liegt unter „Mehr“. Die Liste der Seiten steht in
[`navigation.ts`](../../frontend/src/navigation.ts).

Das [Benutzerhandbuch](../handbuch/README.md) (`/manual`) ist eingebaut: Der Bau macht aus jedem
Kapitel fertiges HTML ([`manual.ts`](../../frontend/scripts/manual.ts)) und nimmt die Bilder mit. Es
passt darum zur installierten Version und ist ohne Internet da. Ist die Oberfläche nicht auf Deutsch,
zeigt sie die [englische Fassung](../handbuch/en/README.md).

### Wie Daten in die Seite kommen

```mermaid
flowchart LR
    subgraph Dienst
        L["WebSocket /api/live"]
        A["HTTP-API"]
    end
    subgraph Browser
        S["Speicher live: Status, Messung, Ereignis"]
        C["API-Client mit Typen aus openapi.json"]
        V["Seiten und Bausteine"]
    end
    L -- "schickt jede Änderung" --> S
    S --> V
    V -- "laden, speichern" --> C
    C <--> A
```

- **Aktuelle Werte** kommen über den WebSocket. Reißt er ab, verbindet sich die Seite nach 1, 2, 5 und
  dann alle 10 Sekunden neu und zeigt solange, dass die Werte alt sind.
- **Alles andere** holt die Seite, wenn sie es braucht.
- **Typen aus der API:** `npm run api` schreibt aus dem Dienst `openapi.json` und daraus die Typen. Ändert
  sich ein Feld im Backend, meldet das Übersetzen der Oberfläche jede Stelle, die nicht mehr passt.

### Sprachen

Deutsch und Englisch stehen in [`locales/`](../../frontend/src/locales). Texte des Dienstes, zum Beispiel
Ereignisse und Fehler, entstehen auf Deutsch und werden beim Ausliefern übersetzt
([`translate_en.py`](../../backend/src/reifeos/translate_en.py)). Jede weitere Sprache kommt als
[Sprachdatei](../sprachdatei.md) dazu. Die Sprache der Oberfläche wählt jeder Browser für sich, die der
Nachrichten und des Protokolls stellt ein Admin ein.

### Auslieferung

- Zu jeder Datei liegt eine gepackte Kopie, damit der Pi beim Ausliefern nicht rechnen muss.
- Dateien unter `/assets/` tragen eine Prüfsumme im Namen und bleiben ein Jahr im Browser. Die
  Startseite selbst fragt er jedes Mal neu an, so ist ein Update sofort da.
- Die Oberfläche lädt nichts aus dem Internet, auch keine Schriften. Sie läuft im Hotspot genauso.
- Über HTTPS lässt sie sich als App installieren und kann Browser-Push empfangen. Ihr Service Worker
  zeigt nur eine Hinweisseite, wenn der Pi nicht erreichbar ist, und speichert keine Daten.

### Reifeprotokoll

Das PDF zu einem Programmlauf erzeugt der Dienst selbst, ohne zusätzliches Programm
([`report/`](../../backend/src/reifeos/report)): Er sammelt die Daten aus der Datenbank, verteilt sie auf
Seiten und schreibt die Datei.

## Display am Schrank

![Vier Seiten des Displays: Start mit Temperatur und Feuchte, Werte, Regelung und eine Warnung in Rot](bilder/display.png)

Am Schrank hängt ein Nextion-Display (NX3224, 2,4 oder 2,8 Zoll, 320 × 240 Punkte) an der seriellen
Schnittstelle. Es hat einen eigenen kleinen Rechner mit eigener Firmware. Welche Seiten es zeigt, hängt
von ihr ab:

| Firmware | Seiten | Modelle |
| --- | --- | --- |
| **ReifeOS** | Start, Werte, Regelung, Mehr, wie im Bild | K und T |
| **Classic Pi-Ager** | die von Pi-Ager gewohnten Seiten | K, T und F |

Der Dienst erkennt die Firmware beim Verbinden von selbst. Aufspielen lässt sie sich unter „Hardware“ →
„Display“; das dauert einige Minuten, die Regelung läuft dabei weiter.

**So entsteht das Bild.** Die ReifeOS-Firmware enthält nur eine leere Seite und Bilder mit allen
Buchstaben und Symbolen. Der Dienst zeichnet daraus jede Seite mit zwei Befehlen: `fill` füllt ein Rechteck,
`xpic` kopiert ein Stück Bild. Er merkt sich, was auf dem Display steht, und schickt nur, was sich
geändert hat. Das Display meldet zurück, wo es berührt wurde. So lässt sich das Aussehen mit einem
normalen Update ändern, ohne das Display neu zu bespielen.

| Verhalten | Wert |
| --- | --- |
| Geschwindigkeit | 115.200 Baud (Classic Pi-Ager: wie am Display eingestellt) |
| Werte erneuern | alle 3 Sekunden |
| dunkel ohne Berührung | einstellbar unter „Mehr“ |
| Licht-Taste | 10 Minuten an, oder bis zum nächsten Druck |
| Störung | überdeckt alle Seiten in Rot, bis sie bestätigt oder vorbei ist |

Das Display fragt nach keinem Passwort: Wer davorsteht, kommt auch an die Ware. Die Texte sind auf
Deutsch.

| Datei | Aufgabe |
| --- | --- |
| [`display.py`](../../backend/src/reifeos/display.py) | Verbindung, Wahl der Seiten, die Seiten von Pi-Ager |
| [`display_pages.py`](../../backend/src/reifeos/display_pages.py) | Aussehen und Bedienung der ReifeOS-Seiten |
| [`display_canvas.py`](../../backend/src/reifeos/display_canvas.py) | Zeichnen, nur was sich geändert hat |
| [`display_firmware.py`](../../backend/src/reifeos/display_firmware.py) | baut die ReifeOS-Firmware aus der von Pi-Ager |
| [`hardware/nextion.py`](../../backend/src/reifeos/hardware/nextion.py) | Protokoll des Displays |
