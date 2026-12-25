# ReifeOS

Steuerung für Reifeschränke (Raspberry Pi Zero 2 W, Test-Pi: Pi 4 mit `total_mem=512`).
Neues Projekt auf Basis der Logik von Pi-Ager (github.com/Tronje-the-Falconer/Pi-Ager,
Referenz-Commit `9caf293`). Pi-Ager selbst wird nicht verändert.

- Regeln für Branches, Pull Requests, Tests und den Herkunftskopf: `docs/entwicklung.md`.
- Versionen: Jede Änderung, die man am Pi merkt, zählt die Version hoch (Fehler 1.0.x,
  Funktion 1.x.0) und bekommt einen Abschnitt in `CHANGELOG.md` und auf Englisch in
  `CHANGELOG.en.md`; Befehle in `docs/entwicklung.md`, Abschnitt „Versionen“.
- Backend: `backend/`, Python 3.13, uv, asyncio. Prüfungen: `uv run ruff format`,
  `uv run ruff check`, `uv run mypy`, `uv run pytest` (alle müssen grün sein).
- Sprache: Doku, Commits und PRs Deutsch; Code, Kommentare und Bezeichner Englisch.
- Hardware-Belegung wie Pi-Ager: Klimasensor auf I2C-Bus 3 (GPIO 17/27), Fleischfühler
  auf SPI1 (CS GPIO 16), Display auf UART. GPIO 2/3 und 7 bis 11 sind Relais/Waage.
- Speicher ist knapp (512 MB): keine schweren Abhängigkeiten, nichts im Speicher puffern,
  was in die Datenbank gehört.
