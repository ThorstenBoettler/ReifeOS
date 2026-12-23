# SPDX-License-Identifier: GPL-3.0-only
"""One version number everywhere (rule in ``docs/entwicklung.md``, "Versionen").

Since 0.1.0 every change that someone can see on the Pi counts the version up: the
service reports it at the start, the interface in the sidebar and under "Was ist neu".
"""

import json
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).parents[2]
VERSION_HEADING = re.compile(r"^## (\d+\.\d+\.\d+) \((\d{2})\.(\d{2})\.(\d{4})\)$")


def _backend_version() -> str:
    pyproject = tomllib.loads((REPO / "backend" / "pyproject.toml").read_text("utf-8"))
    version = pyproject["project"]["version"]
    assert isinstance(version, str)
    return version


def _json(path: str) -> dict[str, object]:
    data = json.loads((REPO / path).read_text("utf-8"))
    assert isinstance(data, dict)
    return data


def _changelog_sections() -> list[tuple[str, list[str]]]:
    """``(heading, lines below it)`` for every ``## `` section of the changelog."""
    sections: list[tuple[str, list[str]]] = []
    for line in (REPO / "CHANGELOG.md").read_text("utf-8").splitlines():
        if line.startswith("## "):
            sections.append((line, []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def test_the_version_is_a_release() -> None:
    """No ``.dev0`` and the like: each change gets its own number (0.1.1, 0.2.0, ...)."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", _backend_version())


def test_backend_and_interface_have_the_same_version() -> None:
    """Set with ``uv version`` (backend) and ``npm version`` (frontend)."""
    version = _backend_version()
    package = _json("frontend/package.json")
    assert package["version"] == version
    lock = _json("frontend/package-lock.json")
    assert lock["version"] == version
    packages = lock["packages"]
    assert isinstance(packages, dict)
    assert packages[""]["version"] == version


def test_the_changelog_says_what_the_version_brings() -> None:
    """The newest section is the version, with its date and at least one line."""
    sections = _changelog_sections()
    assert sections, "CHANGELOG.md hat keinen Abschnitt '## <version> (<datum>)'"
    heading, lines = sections[0]
    match = VERSION_HEADING.fullmatch(heading)
    assert match is not None, f"Erwartet '## X.Y.Z (TT.MM.JJJJ)', steht da: {heading!r}"
    assert match[1] == _backend_version()
    assert any(line.strip() for line in lines), f"Unter {heading!r} steht noch nichts"


def test_every_version_appears_once_and_newest_first() -> None:
    versions = []
    for heading, _ in _changelog_sections():
        match = VERSION_HEADING.fullmatch(heading)
        assert match is not None, heading
        versions.append(tuple(int(part) for part in match[1].split(".")))
    assert versions == sorted(set(versions), reverse=True)
