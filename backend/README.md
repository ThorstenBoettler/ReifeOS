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
