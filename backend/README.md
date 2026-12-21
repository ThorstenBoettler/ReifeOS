# ReifeOS-Backend

Kerndienst von ReifeOS in Python 3.13. Übersicht, Lizenz und Herkunft stehen in der
[README im Hauptordner](../README.md).

```sh
uv sync                     # Umgebung anlegen
uv run reifeos --version
uv run reifeos -c reifeos.dev.toml run     # Dienst mit Simulator starten, Ende mit Ctrl+C
uv run reifeos -c reifeos.dev.toml config  # wirksame Konfiguration anzeigen
uv run pytest               # Tests
uv run ruff check           # Lint
uv run ruff format          # Formatieren
uv run mypy                 # Typprüfung
```

## Betrieb auf dem Pi

Voraussetzung ist Raspberry Pi OS Lite 64 Bit auf Basis von Debian 13 (Trixie), eingerichtet
wie in [Einrichtung, Schritt 0.2](../docs/einrichtung.md). Den aktuellen Stand vom PC auf
den Test-Pi spielen (aus dem Hauptordner des Repositorys):

```sh
backend/deploy/deploy.sh <benutzer>@reifeos-test.local
```

Das Skript baut das Paket, kopiert es mit [`deploy/install.sh`](deploy/install.sh) per SSH
auf den Pi und führt dort die Installation aus. Beim ersten Mal legt sie den
Systembenutzer `reifeos` an (kein Login, nur in den Gruppen `gpio`, `i2c`, `spi` und
`dialout`), die Python-Umgebung unter `/opt/reifeos/venv`, die Konfiguration und den Dienst.
Jedes weitere Mal aktualisiert sie Paket und Dienst; eine vorhandene Konfiguration bleibt
unverändert. Ist `reifeos` auf dem Pi schon ein normaler Login-Benutzer, bricht sie ab,
ohne etwas zu ändern. Danach wird der Dienst neu gestartet und geprüft, ob er läuft. Die
Abhängigkeiten kommen in genau den Versionen aus `uv.lock` (per Hash geprüft) von PyPI,
der Pi braucht dafür Internet.

- Konfiguration: `/etc/reifeos/reifeos.toml` (Vorlage: [`deploy/reifeos.toml`](deploy/reifeos.toml))
- Dienst: [`deploy/reifeos.service`](deploy/reifeos.service), läuft als Benutzer `reifeos`,
  wird nach einem Absturz und bei hängender Ereignisschleife (Watchdog, 30 s) neu gestartet
- Logs: `journalctl -u reifeos` (nur Warnungen und Fehler: `journalctl -u reifeos -p warning`)

## Relais von Hand schalten

Auf dem Pi, zum Verdrahten und Prüfen (Anleitung: [Prüfen am Test-Pi](../docs/test-am-pi.md)).
Jeder Befehl beginnt und endet mit allen Relais aus, auch bei Ctrl+C.

```sh
reifeos relay list                    # Belegung: Relais, GPIO, Pin der Stiftleiste
reifeos relay test [--for 2]          # jedes Relais nacheinander kurz an
reifeos relay on cooling [--for 10]   # einzelne Relais an, bis Ctrl+C oder Ablauf
```

Die Pins sind die von Pi-Ager. Angesteuert wird über libgpiod (Paket `gpiod`, nur unter
Linux), der Benutzer braucht dafür nur die Gruppe `gpio`. Läuft der Dienst mit echter
Hardware (`backend = "raspberry_pi"`), belegt er die Relais; dann vorher
`sudo systemctl stop reifeos`.

## Klimasensoren ablesen

```sh
reifeos sensor              # eingestellte Sensoren einmal ablesen
reifeos sensor --watch [2]  # alle 2 s, bis Ctrl+C
```

Unterstützt sind SHT3x, SHT85, SHT4x, AHT1x, AHT2x und AHT30 am I2C-Bus 3, wie bei
Pi-Ager. Welcher Sensor an welcher Adresse sitzt, steht unter `[hardware]` in der
Konfiguration (`sensor_type`, `sensor_address`, `external_sensor_type` ...). Der Befehl
liest direkt am Bus, auch wenn der Dienst noch mit dem Simulator läuft. Zugriff über
`/dev/i2c-3`, der Benutzer braucht die Gruppe `i2c`.

## Regelung

Der Dienst regelt Temperatur und Feuchte wie Pi-Ager: fünf Betriebsarten (Kühlen,
Kühlen mit Befeuchtung, Heizen mit Befeuchtung, Automatik mit Befeuchtung, Automatik mit
Be- und Entfeuchtung), Hysteresen, Offsets und Verzögerungen nach Solltemperatur aus den
Pi-Ager-Tabellen, die Befeuchter-Sperre nach der Kühlung, der Nachlauf des Entfeuchters
und der Vergleich der absoluten Feuchte innen und außen vor dem Einschalten der Abluft.
Die Umluft läuft mit Kühlung, Heizung und Befeuchter. Die Feuchte-Offsets der
Klimasensoren rechnet der Kern auf jede Messung auf.

Dazu kommt die Zeitsteuerung, ebenfalls wie bei Pi-Ager (seit Schritt 2.4):

- Umluft und Abluft laufen im Takt: `on_s` Sekunden an, `off_s` Sekunden Pause.
  `off_s = 0` heißt immer an, `on_s = 0` immer aus. Der Takt kommt zur Regelung dazu.
- UV-Licht und Licht: aus, im Takt (beginnt beim Start mit „an“) oder täglich ab einer
  Uhrzeit für eine Dauer.
- Das UV-Licht lässt sich pausieren (Pi-Agers Knopf „UV-Licht aus“), und auf Wunsch läuft
  die Umluft mit, solange es an ist.

Und der Schutz des Kompressors, auch wie bei Pi-Ager (seit Schritt 2.5):

- **Einschaltverzögerung:** Hat die Regelung den Kompressor ausgeschaltet, bleibt er
  `compressor_delay_s` Sekunden aus (Pi-Ager `delay_cooler`, üblich 60 s), damit sich der
  Druck im Kältekreis ausgleicht.
- **Abtauen:** Liegt der Sollwert unter `temperature_limit`, taut der Schrank alle
  `cycle_hours` Stunden ab: Kühlung aus, Heizung an, Umluft nach Einstellung, bis es
  `temperature_offset` Grad wärmer ist als der Sollwert. Solange regelt die Regelung
  Kühlung, Heizung und Umluft nicht, auch der Umluft-Timer hat Pause. Beginn und Ende
  stehen als Ereignis `defrost_started` und `defrost_stopped` im Log.
- **Stromprüfung:** Mit einem Stromsensor an der Zuleitung des Kompressors (Pi-Ager: LEM
  HO 6-P als Fleischfühler 4) merkt der Dienst, wenn der Kompressor nicht dem Relais
  folgt. Ist die Kühlung drei Durchläufe lang an und fließt höchstens `threshold_a`
  Ampere, meldet er den Alarm `compressor_not_running` (Kühlung ausgefallen); ist sie
  drei Durchläufe aus und es fließt mehr, `compressor_not_stopping` (Relais klebt).
  Der Alarm wiederholt sich alle `repeat_min` Minuten. Den Sensor schaltet
  `current_sensor = true` unter `[hardware]` ein; sein Treiber am Raspberry Pi kommt mit
  Schritt 2.8, im Simulator gibt es ihn schon. `compressor_fault = "no_start"` oder
  `"no_stop"` unter `[simulator]` lässt den simulierten Kompressor ausfallen.

Die Einstellungen kommen aus dem Pi-Ager-Import (ab Schritt 3.2 auch aus der Oberfläche)
und werden beim Start des Dienstes gelesen. Ohne Einstellungen bleiben alle Relais aus,
und das Log meldet `control_inactive`. Was der Dienst damit macht und wie man einzelne
Werte ändert, bis es die Oberfläche gibt:

```sh
sudo -u reifeos reifeos climate          # Betriebsart, Sollwerte, Schaltpunkte, Timer, Abtauen
sudo -u reifeos reifeos settings show    # die Einstellungen als JSON
sudo -u reifeos reifeos settings set timers '{"exhaust": {"on_s": 60, "off_s": 120}}'
sudo systemctl restart reifeos           # übernimmt die Änderung
```

`settings set` ändert nur die genannten Werte (`climate`, `timers`, `defrost` oder
`compressor_check`), prüft sie wie jede andere Änderung und speichert sie als eigene
ReifeOS-Einstellung, die Vorrang vor dem Pi-Ager-Import hat. Die Zeiten der Timer stehen
in Sekunden, wie bei Pi-Ager.

Auf einem Pi ohne Sensoren lässt sich die Regelung trotzdem an den echten Relais
beobachten: mit `backend = "simulator"` und `gpio_relays = true` unter `[simulator]`
schaltet der Simulator die Relais am GPIO mit.

Die Tests vergleichen die Schaltentscheidungen in jeder Betriebsart, mit laufenden
Timern, beim Abtauen und bei ausgefallenem Kompressor mit Pi-Agers Originalcode, der
dafür unverändert in `tests/piager_reference.py` liegt, samt den gemeldeten Ereignissen.
Bewusst anders als bei Pi-Ager:

- Offsets und Verzögerungen werden für jeden Sollwert neu aus den drei Tabellen
  berechnet, auch die des Entfeuchters. Pi-Ager rechnet diese nur beim Speichern der
  Einstellungsseite um, nicht beim Phasenwechsel einer Reifetabelle, und rundet dort die
  Offsets auf eine Nachkommastelle.
- Pi-Ager 4.0 hat keine Tabellen, nur einzelne Werte. Sie werden zu Tabellen mit einer
  Zeile, die für jeden Sollwert gilt.
- Fällt eine Messung aus, bleiben die Relais, wie sie sind. Nach drei Ausfällen in Folge
  geht der Schrank in den sicheren Zustand, alle Relais aus. Pi-Ager lässt sie stehen.
- Die Takte laufen auf der monotonen Uhr, ein Stellen der Uhrzeit (etwa beim ersten
  Zeitabgleich nach dem Start, der Pi hat keine Batterie-Uhr) verschiebt sie nicht. Nur
  „täglich ab“ richtet sich nach der Uhrzeit. Pi-Ager nimmt für alles die Uhrzeit.
- Die Umluft folgt dem UV-Licht im selben Durchlauf. Bei Pi-Ager setzt ein eigener Thread
  das UV-Relais bis zu 0,4 s später, die Umluft zieht dann einen Durchlauf später nach.
- Wie bei Pi-Ager prüfen die Timer die Zeit einmal pro Messrunde (alle 10 s). Eine Pause
  der Lüfter dauert deshalb eine Runde länger als eingestellt, der Lauf danach eine Runde
  kürzer. Ein Lichtfenster „täglich ab“, das über Mitternacht geht, wird nach einem
  Neustart nach Mitternacht erst am Abend wieder eingeschaltet.
- Die Einschaltverzögerung läuft auch, wenn der Kompressor ohne die Regelung aus war:
  nach dem Start des Dienstes (er kann bis kurz vorher gelaufen sein, etwa vor einem
  `systemctl restart`) und nach dem sicheren Zustand. Pi-Ager startet sie nur, wenn
  seine Regelung den Kompressor ausschaltet.
- Abtauen und Stromprüfung nehmen die Werte der laufenden Messrunde. Bei Pi-Ager sehen
  beide die der vorigen Runde (das Abtauen läuft vor dem Lesen der Sensoren, der Strom
  kommt aus der Datenbank, bevor die Runde ihn neu schreibt). Ein Abtauen endet dadurch
  eine Runde (10 s) früher.
- Pi-Agers Hauptschalter „Pi-Ager aus“, der ein laufendes Abtauen beendet, gibt es in
  ReifeOS noch nicht.
- Noch nicht dabei: der Schalter am Schrank (Schritt 2.7) und das Licht von Hand für
  zehn Minuten (Display und API, Schritte 2.10 und 3.2).

## Aufbau

| Modul | Aufgabe |
| --- | --- |
| `config.py` | Konfiguration aus TOML-Datei und `REIFEOS_*`-Variablen |
| `service.py` | Dienst: Signale, systemd-Meldungen, Watchdog, startet den Kern |
| `core/` | Kern mit drei überwachten Aufgaben: Messen, Regeln, Speichern; sicherer Zustand bei Sensorausfall |
| `control/` | Regelung, Timer, Abtauen und Stromprüfung aus Pi-Ager als reine Funktionen (`climate.py`, `timers.py`, `defrost.py`, `compressor_check.py`), ihre Einstellungen und deren Übernahme aus Pi-Ager (`settings.py`), die Strategie für den Kern, `reifeos climate` und `reifeos settings` |
| `hardware/` | Schnittstellen zur Hardware, der simulierte Schrank, die Relais am GPIO (`gpio.py`) und die Klimasensoren am I2C-Bus (`climate.py`, `i2c.py`) |
| `relaytest.py` | `reifeos relay`: Relais von Hand schalten |
| `sensortest.py` | `reifeos sensor`: Klimasensoren ablesen |
| `db/` | SQLite-Zugriff, Migrationen und die Tabellenfunktionen |

**Sicherer Zustand:** Fällt der Klimasensor des Schranks dreimal in Folge aus (Fehler
oder Zeitüberschreitung) oder kommen keine Messungen mehr an, schaltet der Kern alle
Relais aus, meldet einen Alarm und regelt erst wieder, wenn der Sensor liefert. Der
Dienst läuft dabei weiter.

## Import aus Pi-Ager

Übernimmt Reifeprogramme, Einstellungen, Kalibrierungen und den Verlauf aus einer Kopie
der Pi-Ager-Datenbank (wie man sie zieht: [Einrichtung, Schritt 0.3](../docs/einrichtung.md)).
Die Kopie wird nur gelesen. Zugangsdaten (Mail, Pushover, Telegram, MQTT, NFS) werden
bewusst nicht übernommen.

```sh
# am PC, in eine Entwicklungsdatenbank
uv run reifeos -c reifeos.dev.toml import-piager ~/ReifeOS-Daten/pi-ager-2026-12-21.sqlite3

# auf dem Pi: Dienst vorher stoppen
sudo systemctl stop reifeos
sudo -u reifeos /opt/reifeos/venv/bin/reifeos -c /etc/reifeos/reifeos.toml import-piager kopie.sqlite3
sudo systemctl start reifeos
```

Der Verlauf wird nur in eine Datenbank ohne eigenen Verlauf übernommen; sonst mit
`--no-history` nur Programme, Einstellungen und Kalibrierungen. Ein fehlgeschlagener
Import ändert nichts. Die Pi-Ager-Einstellungen liegen unverändert unter `piager.*`.
Was ReifeOS davon schon nutzt, ordnet der Import gleich den eigenen Einstellungen zu,
seit Schritt 2.3 die Regelung und die Feuchte-Offsets der Klimasensoren, seit Schritt 2.4
die Timer, seit Schritt 2.5 Einschaltverzögerung, Abtauen und Stromprüfung. Ob das UV-Licht pausiert ist, steht bei Pi-Ager nicht in den Einstellungen,
sondern in `current_values` (`status_uv_manual`); der Import nimmt diesen Wert mit. Fehlt
er, etwa in einem Import von vor Schritt 2.4, bleibt das UV-Licht aus.
