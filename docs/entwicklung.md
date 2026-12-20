# Arbeitsweise

ReifeOS entsteht in kleinen, prüfbaren Schritten nach dem
[Umsetzungsplan](https://claude.ai/artifact/AspehAtUregmk2J7GwqYJJ). Diese Regeln
gelten für jeden Schritt.

## Ein Schritt, ein Pull Request

- Jeder Schritt bekommt einen Branch `schritt/<nummer>-<kurzname>`, zum Beispiel
  `schritt/1.3-datenmodell`.
- Er wird erst nach `main` zusammengeführt, wenn die CI grün ist und das
  „Fertig, wenn“ aus dem Plan erfüllt ist.
- Commit-Nachrichten und Pull Requests auf Deutsch, Code, Kommentare und Bezeichner
  auf Englisch.

## Erst Simulation, dann Hardware

Jede Funktion läuft zuerst gegen den simulierten Schrank am PC, danach auf dem
Test-Pi. Der Pi im Schrank kommt erst beim Testlauf (4.8) und bei der Umstellung
(5.3) dran.

## Prüfungen lokal

Im Ordner `backend/`, dieselben Prüfungen wie in der CI:

```sh
uv run ruff format          # formatieren
uv run ruff check --fix     # Lint
uv run mypy                 # Typprüfung (strict)
uv run pytest               # Tests
```

## Code aus Pi-Ager übernehmen

Pi-Ager steht unter der GPL v3, ReifeOS deshalb auch (`GPL-3.0-only`, weil Pi-Ager
keine spätere Version erlaubt). Jede Datei mit übernommenem Code bekommt diesen Kopf:

```python
# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/<pfad>.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
```

Die Originalfunktion dient im Test als Referenz: Bei gleichen Eingaben muss die neue
Funktion dieselben Entscheidungen treffen. Abweichungen sind nur erlaubt, wenn sie
einen Fehler beheben, und werden im Test begründet.

Neue Dateien ohne Pi-Ager-Code tragen nur die erste Zeile.
