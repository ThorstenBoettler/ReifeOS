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

Die Einstellungen kommen aus dem Pi-Ager-Import (ab Schritt 3.2 auch aus der Oberfläche)
und werden beim Start des Dienstes gelesen. Ohne Einstellungen bleiben alle Relais aus,
und das Log meldet `control_inactive`. Was der Dienst damit macht:

```sh
sudo -u reifeos reifeos climate   # Betriebsart, Sollwerte und alle Schaltpunkte
```

Die Tests vergleichen die Schaltentscheidungen in jeder Betriebsart mit Pi-Agers
Originalcode, der dafür unverändert in `tests/piager_reference.py` liegt. Bewusst anders
als bei Pi-Ager:

- Offsets und Verzögerungen werden für jeden Sollwert neu aus den drei Tabellen
  berechnet, auch die des Entfeuchters. Pi-Ager rechnet diese nur beim Speichern der
  Einstellungsseite um, nicht beim Phasenwechsel einer Reifetabelle, und rundet dort die
  Offsets auf eine Nachkommastelle.
- Pi-Ager 4.0 hat keine Tabellen, nur einzelne Werte. Sie werden zu Tabellen mit einer
  Zeile, die für jeden Sollwert gilt.
- Fällt eine Messung aus, bleiben die Relais, wie sie sind. Nach drei Ausfällen in Folge
  geht der Schrank in den sicheren Zustand, alle Relais aus. Pi-Ager lässt sie stehen.
- Noch nicht dabei: die Zeitsteuerung von Umluft, Abluft, Licht und UV (Schritt 2.4, bis
  dahin bleiben Licht und UV aus) sowie die Einschaltverzögerung des Kompressors und das
  Abtauen (Schritt 2.5).

## Aufbau

| Modul | Aufgabe |
| --- | --- |
| `config.py` | Konfiguration aus TOML-Datei und `REIFEOS_*`-Variablen |
| `service.py` | Dienst: Signale, systemd-Meldungen, Watchdog, startet den Kern |
| `core/` | Kern mit drei überwachten Aufgaben: Messen, Regeln, Speichern; sicherer Zustand bei Sensorausfall |
| `control/` | Regelung aus Pi-Ager als reine Funktionen (`climate.py`), ihre Einstellungen und deren Übernahme aus Pi-Ager (`settings.py`), die Strategie für den Kern und `reifeos climate` |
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
seit Schritt 2.3 die Regelung und die Feuchte-Offsets der Klimasensoren.
