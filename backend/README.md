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

- Konfiguration: `/etc/reifeos/reifeos.toml` (Vorlage: [`deploy/reifeos.toml`](deploy/reifeos.toml))
- Dienst: [`deploy/reifeos.service`](deploy/reifeos.service), läuft als Benutzer `reifeos`,
  wird nach einem Absturz und bei hängender Ereignisschleife (Watchdog, 30 s) neu gestartet
- Logs: `journalctl -u reifeos` (nur Warnungen und Fehler: `journalctl -u reifeos -p warning`)

## Aufbau

| Modul | Aufgabe |
| --- | --- |
| `config.py` | Konfiguration aus TOML-Datei und `REIFEOS_*`-Variablen |
| `service.py` | Dienst: Signale, systemd-Meldungen, Watchdog, startet den Kern |
| `core/` | Kern mit drei überwachten Aufgaben: Messen, Regeln, Speichern; sicherer Zustand bei Sensorausfall |
| `hardware/` | Schnittstellen zur Hardware und der simulierte Schrank |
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
Import ändert nichts. Die Pi-Ager-Einstellungen liegen unverändert unter `piager.*` und
werden in Phase 2 den ReifeOS-Einstellungen zugeordnet.
