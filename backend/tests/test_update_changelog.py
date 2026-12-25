# SPDX-License-Identifier: GPL-3.0-only
"""What is new between two versions, from the changelog of the repository."""

from pathlib import Path

import pytest

from reifeos.update.changelog import between, main

REPO_CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"
CHANGELOG = """# Was ist neu

Hier steht, was sich ändert.

## 0.11.1 (25.12.2026)

### Geändert

- Nur automatische Backups werden gelöscht, von Hand erstellte
  bleiben liegen.

## 0.11.0 (25.12.2026)

### Neu

- Automatisches Backup

## 0.10.1 (24.12.2026)

### Behoben

- Verbindung prüfen

## 0.10.0 (24.12.2026)

### Neu

- Backup auf SMB

## 0.8.1 (23.12.2026)

- Hotspot
"""


def versions(text: str) -> list[str]:
    return [line.split()[1] for line in text.splitlines() if line.startswith("## ")]


def test_everything_after_the_installed_version_up_to_the_new_one() -> None:
    assert versions(between(CHANGELOG, "0.10.0", "0.11.1")) == ["0.11.1", "0.11.0", "0.10.1"]
    assert versions(between(CHANGELOG, "0.10.0", "0.11.0")) == ["0.11.0", "0.10.1"]
    # 0.9.0 has no section: compared as numbers, not looked up, and 0.10 comes after 0.9
    assert versions(between(CHANGELOG, "0.9.0", "0.10.1")) == ["0.10.1", "0.10.0"]
    assert versions(between(CHANGELOG, "0.1.0", "0.8.1")) == ["0.8.1"]


def test_the_sections_are_kept_as_they_are() -> None:
    assert between(CHANGELOG, "0.10.1", "0.11.1") == (
        "## 0.11.1 (25.12.2026)\n\n### Geändert\n\n"
        "- Nur automatische Backups werden gelöscht, von Hand erstellte\n  bleiben liegen.\n\n"
        "## 0.11.0 (25.12.2026)\n\n### Neu\n\n- Automatisches Backup"
    )
    assert between(CHANGELOG.replace("\n", "\r\n"), "0.11.0", "0.11.1") == between(
        CHANGELOG, "0.11.0", "0.11.1"
    )


def test_nothing_new() -> None:
    assert between(CHANGELOG, "0.11.1", "0.11.1") == ""
    assert between(CHANGELOG, "0.11.1", "0.10.0") == ""
    assert between("", "0.1.0", "0.11.1") == ""


def test_the_changelog_of_the_repository_can_be_read() -> None:
    """0.8.2 and 0.11.0 never got a release of their own."""
    text = between(REPO_CHANGELOG.read_text("utf-8"), "0.8.1", "0.11.1")
    assert versions(text) == ["0.11.1", "0.11.0", "0.10.1", "0.10.0", "0.9.0", "0.8.2"]


def test_the_text_of_a_release(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """As the release workflow calls it, with the release before as ``--after``."""
    path = tmp_path / "CHANGELOG.md"
    path.write_text(CHANGELOG, "utf-8")
    assert main([str(path), "--after", "0.10.1", "--until", "0.11.1"]) == 0
    assert versions(capsys.readouterr().out) == ["0.11.1", "0.11.0"]

    assert main([str(path), "--after", "0.11.1", "--until", "0.11.1"]) == 1
    assert "nichts nach 0.11.1" in capsys.readouterr().err
    assert main([str(path), "--after", "nightly", "--until", "0.11.1"]) == 1
    assert "keine Versionsnummer" in capsys.readouterr().err
