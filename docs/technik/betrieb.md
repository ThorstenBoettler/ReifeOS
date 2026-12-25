# Installation und Betrieb

[Technische Dokumentation](README.md) › Installation und Betrieb

## Wie ReifeOS auf den Pi kommt

| Weg | Für wen | Anleitung |
| --- | --- | --- |
| SD-Karten-Image | neuer Schrank: Karte beschreiben, einstecken, im Browser einrichten | [Image](../../image/README.md) |
| Update im Browser | laufender Schrank | [unten](#update) |
| `deploy.sh pi@<host>` vom PC | Entwicklung am Test-Pi | [Einrichtung](../einrichtung.md) |

Alle drei Wege enden im selben Skript, [`deploy/install.sh`](../../backend/deploy/install.sh). Es legt den
Benutzer, die Ordner und die Units an und installiert die Version in einen eigenen Ordner.

## Wo was liegt

| Pfad | Inhalt |
| --- | --- |
| `/opt/reifeos/versions/<Version>/` | eine installierte Version mit eigener Python-Umgebung |
| `/opt/reifeos/current` | Verweis auf die laufende Version |
| `/usr/local/bin/reifeos` | der Befehl `reifeos` |
| `/etc/reifeos/reifeos.toml` | [Konfiguration](#konfiguration), daneben eine Kopie von vor der letzten Änderung |
| `/var/lib/reifeos/reifeos.sqlite3` | [Datenbank](datenbank.md) |
| `/var/lib/reifeos/credentials.json` | [Zugangsdaten](sicherheit.md#zugangsdaten) |
| `/var/lib/reifeos/timelapse/` | Bilder der Timelapses |
| `/var/lib/reifeos/update/` | Datenbank von vor dem letzten Update |
| `/var/lib/reifeos/restore/` | Stand von vor dem letzten Einspielen eines Backups |
| `/var/lib/reifeos/demo/` | eigene Daten des Demo-Modus |
| `/var/lib/reifeos-update/` | Ergebnis des letzten Updates, gehört root |

## Dienste

| Unit | Aufgabe |
| --- | --- |
| `reifeos.service` | der Dienst selbst, startet mit dem Pi |
| `reifeos-helper.socket`, `reifeos-helper.service` | [Systemhelfer](sicherheit.md#trennung-vom-betriebssystem), läuft nur bei Bedarf |
| `reifeos-poweroff.path`, `reifeos-poweroff.service` | fährt den Pi herunter, wenn der Dienst es anfordert |
| `reifeos-portal.service` | leitet im Hotspot Port 80 auf 8080, damit die Einrichtung von selbst aufgeht |
| `reifeos-update`, `reifeos-restore` | gibt es nur, während ein Update oder ein Backup eingespielt wird |

Drei Stufen fangen Hänger ab:

1. Stürzt der Dienst ab, startet systemd ihn nach 5 Sekunden neu. Als Erstes sind dann alle Relais aus.
2. Meldet er sich 30 Sekunden lang nicht, gilt er als hängend und wird neu gestartet.
3. Hängt der ganze Pi, startet ihn nach 15 Sekunden sein Hardware-Watchdog neu.

Nur bei einem Fehler in der Konfiguration startet der Dienst nicht wieder, denn der ginge nicht von selbst
weg.

## Konfiguration

`/etc/reifeos/reifeos.toml` sagt, was am Pi angeschlossen ist. Alles, was man im Alltag ändert, steht
dagegen in der [Datenbank](datenbank.md#settings). Den Teil `[hardware]` ändert ein Admin im Browser unter
„Hardware“, den Rest mit einem Editor. Danach startet der Dienst neu.

| Abschnitt | Inhalt |
| --- | --- |
| *(oben)* | `data_dir`, `log_level` |
| `[hardware]` | echter Schrank oder Simulator, Demo-Modus, Klimasensoren, Fleischfühler, Waagen, Stromsensor, Display, Webcam |
| `[simulator]` | Raumklima, Zeitraffer, Rauschen, simulierte Fehler |
| `[api]` | Adresse, Port, Dauer der Anmeldung, Reverse-Proxy |
| `[network]` | Hotspot, wenn das Netz fehlt |
| `[update]` | Repository, tägliche Suche nach neuen Versionen |
| `[core]` | Takt für Messen, Speichern und Eingänge, ab wann ein Sensor als ausgefallen gilt |

Jeder Wert ist in der Vorlage [`deploy/reifeos.toml`](../../backend/deploy/reifeos.toml) erklärt. Er lässt
sich auch als Umgebungsvariable setzen, zum Beispiel `REIFEOS_HARDWARE__BACKEND=simulator`. Was wirklich
gilt, zeigt `reifeos config`.

## Update

Der Dienst fragt einmal am Tag bei GitHub nach einer neueren Version und meldet sie. Installiert wird sie
erst, wenn ein Admin es unter „System“ anstößt oder `sudo reifeos update install` aufruft.

```mermaid
flowchart TD
    A["Release von GitHub laden,<br/>Prüfsumme vergleichen"] --> B["neben der laufenden Version installieren,<br/>Konfiguration mit der neuen prüfen"]
    B --> C["Dienst anhalten, Datenbank sichern"]
    C --> D["Datenbank auf den neuen Stand bringen,<br/>auf die neue Version umschalten"]
    D --> E["Dienst starten"]
    E --> F{"antwortet und läuft<br/>30 Sekunden ohne Neustart?"}
    F -- ja --> G["fertig, Ereignis update_finished"]
    F -- nein --> H["alte Version und alte Datenbank zurück,<br/>Ereignis update_rolled_back"]
    A -- "Fehler" --> X["abbrechen, nichts geändert"]
    B -- "Fehler" --> X
    C -- "Fehler" --> H
    D -- "Fehler" --> H
```

Bis zum Anhalten regelt die alte Version weiter. Ohne Regelung ist der Schrank nur ein bis zwei Minuten.
Welche Regeln jede neue Version einhalten muss, damit das klappt, steht unter
[Arbeitsweise](../entwicklung.md#was-das-update-von-jeder-neuen-version-braucht).

## Backup und Wiederherstellen

Ein Backup ist eine Datei `<Name>_JJJJ-MM-TT-HHMMSS.tar.gz` auf einer NFS- oder SMB-Freigabe, zum Beispiel
auf einem NAS. Automatische enden auf `_auto.tar.gz`.

| Inhalt | |
| --- | --- |
| `reifeos.sqlite3` | geprüfte Kopie der Datenbank, die Regelung läuft dabei weiter |
| `reifeos.toml` | Konfiguration |
| `credentials.json` | Zugangsdaten |
| `manifest.json` | Version, Stand der Datenbank, Hostname, Zeit |

Die Bilder der Timelapses sind nicht dabei.

- **Erst prüfen, dann packen.** Eine falsche Freigabe oder ein falsches Passwort fällt sofort auf.
- **Automatisch** alle paar Tage zu einer festen Uhrzeit. Aufgeräumt werden nur automatische Backups, von
  Hand angelegte bleiben immer.
- **Einspielen** im Browser, von der Freigabe oder als hochgeladene Datei. ReifeOS prüft das Backup,
  während die Regelung läuft, und fragt dann nach. Startet der Dienst damit nicht, kommt der Stand von
  vorher zurück.
- **Nicht aus dem Backup** kommen Timelapses, Anmeldungen und der Zeitplan der Backups, denn sie gehören
  zu diesem Pi.
- **Rückgängig** geht bis zum nächsten Einspielen: Dienst anhalten,
  `sudo -u reifeos reifeos restore undo`, Dienst starten.

## Netz und Hotspot

NetworkManager verwaltet die WLANs, ReifeOS steuert ihn über den Systemhelfer. Der Dienst sieht alle 15
Sekunden nach, ob der Pi ein Netz hat.

```mermaid
stateDiagram-v2
    state "im WLAN oder am Kabel" as Netz
    state "ohne Netz" as Ohne
    state "Einrichtungs-Hotspot, offen" as Einrichtung
    state "eigener Hotspot, mit Passwort" as Notfall
    [*] --> Netz
    [*] --> Ohne
    Netz --> Ohne: Verbindung weg
    Ohne --> Netz: WLAN gefunden
    Ohne --> Einrichtung: nach 90 s, solange kein Passwort gesetzt ist
    Ohne --> Notfall: nach 10 min, wenn einer eingerichtet ist
    Einrichtung --> Netz: WLAN gewählt
    Einrichtung --> Ohne: 5 min leer, bekanntes WLAN neu versuchen
    Notfall --> Ohne: 5 min leer, bekanntes WLAN neu versuchen
```

Kommt das WLAN bei so einem Versuch nicht binnen zwei Minuten, geht der Hotspot sofort wieder auf. Im
Hotspot hat der Pi die Adresse `10.42.0.1`. Abschalten lässt sich das Verhalten mit
`[network] auto_hotspot = false`.

## Protokoll und Fehlersuche

| Frage | Befehl |
| --- | --- |
| Läuft der Dienst? | `systemctl status reifeos` |
| Was schreibt er? | `journalctl -u reifeos -f`, im Browser unter „Ereignisse“ → „Protokoll“ |
| Welche Konfiguration gilt? | `reifeos config` |
| Was ist zuletzt passiert? | `sudo -u reifeos reifeos events` |
| Misst der Klimasensor? | `reifeos sensor --watch` |
| Messen die Fleischfühler? | `sudo -u reifeos reifeos probes --watch` |
| Schaltet ein Relais? | `reifeos relay test` |
| Welche Version läuft, was sagt das letzte Update? | `reifeos update status` |

Befehle, die direkt auf Relais, Waagen, Schalter oder Display zugreifen, brauchen einen angehaltenen Dienst
(`sudo systemctl stop reifeos`). Alle Befehle zeigt `reifeos --help`, Beispiele stehen im
[Backend](../../backend/README.md).

Das Protokoll liegt auf der SD-Karte und überlebt einen Neustart, mit höchstens 64 MB. Mit
`log_level = "DEBUG"` steht auch der Verkehr mit dem Display darin.

## Speicher

Der Pi Zero 2 W hat 512 MB für alles. Der Dienst belegt etwa 60 bis 70 MB. Damit das so bleibt, gilt:

- Was in die Datenbank gehört, wird nicht im Speicher gesammelt. Der Verlauf wird beim Lesen
  zusammengefasst.
- Selten Gebrauchtes wie der MQTT-Client wird erst geladen, wenn es eingerichtet ist.
- Große Dateien wie Backups gehen in Stücken durch.
- Das Video eines Timelapse entsteht im Browser.

## Von der Änderung zum Release

```mermaid
flowchart LR
    P["Pull Request"] --> C["CI: Backend, Oberfläche, Skripte"]
    C --> M["main"]
    M -- "Tag v…" --> R["Release-Workflow"]
    R --> U["Update-Datei mit Prüfsumme"]
    R --> I["SD-Karten-Image"]
    U --> G["GitHub-Release"]
    I --> G
    G -- "einmal am Tag" --> S["Schrank meldet die neue Version"]
```

| Prüfung | Was |
| --- | --- |
| Backend | `ruff format`, `ruff check`, `mypy`, `pytest` |
| Oberfläche | ESLint, Prettier, Typen, Vitest, Playwright gegen den echten Dienst mit Simulator |
| Skripte | `shellcheck` |

Regeln für Branches, Versionen und Tests stehen unter [Arbeitsweise](../entwicklung.md).
