# SPDX-License-Identifier: GPL-3.0-only
"""New versions from the GitHub releases (step 5.2), without the network."""

import hashlib
import io
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from email.message import Message
from pathlib import Path
from typing import IO, Any

import pytest

from reifeos.update.releases import (
    Asset,
    ReleaseError,
    Releases,
    parse_release,
    valid_repository,
)

REPO = "ThorstenBoettler/ReifeOS"
BUNDLE = b"bundle bytes" * 100
DIGEST = hashlib.sha256(BUNDLE).hexdigest()


def release(version: str = "0.8.1", **asset: Any) -> dict[str, Any]:
    entry = {
        "name": f"reifeos-{version}-update.tar.gz",
        "size": len(BUNDLE),
        "state": "uploaded",
        "digest": f"sha256:{DIGEST}",
        "browser_download_url": f"https://github.com/{REPO}/releases/download/v{version}/"
        f"reifeos-{version}-update.tar.gz",
    }
    entry.update(asset)
    return {
        "tag_name": f"v{version}",
        "name": f"ReifeOS {version}",
        "published_at": "2026-12-24T10:00:00Z",
        "html_url": f"https://github.com/{REPO}/releases/tag/v{version}",
        "body": "## 0.8.1\n\n- Neu",
        "assets": [
            {"name": "reifeos-0.8.1-raspios-arm64.img.xz", "size": 1, "browser_download_url": "x"},
            entry,
        ],
    }


class FakeGitHub:
    """Answers like api.github.com and its downloads; records what was asked."""

    def __init__(self, answers: dict[str, bytes | int]) -> None:
        self.answers = answers
        self.requests: list[urllib.request.Request] = []

    def __call__(
        self, request: urllib.request.Request, timeout: float
    ) -> AbstractContextManager[IO[bytes]]:
        self.requests.append(request)
        answer = self.answers[request.full_url]
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "error", Message(), None)
        return io.BytesIO(answer)


def github(**answers: bytes | int | dict[str, Any]) -> FakeGitHub:
    encoded = {
        url: json.dumps(value).encode() if isinstance(value, dict) else value
        for url, value in answers.items()
    }
    return FakeGitHub(encoded)


LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"


def changelog_url(version: str, file: str = "CHANGELOG.md") -> str:
    return f"https://api.github.com/repos/{REPO}/contents/{file}?ref=v{version}"


def test_the_newest_release_with_its_update_file() -> None:
    fake = github(**{LATEST: release()})
    found = Releases(REPO, opener=fake).latest()
    assert found.version == "0.8.1"
    assert found.url.endswith("/releases/tag/v0.8.1")
    assert found.asset == Asset(
        "reifeos-0.8.1-update.tar.gz",
        len(BUNDLE),
        f"https://github.com/{REPO}/releases/download/v0.8.1/reifeos-0.8.1-update.tar.gz",
        DIGEST,
    )
    [request] = fake.requests
    assert request.get_header("User-agent", "").startswith("ReifeOS/")
    assert request.get_header("Accept") == "application/vnd.github+json"
    assert request.get_header("Authorization") is None  # anonymous


def test_a_release_without_update_file() -> None:
    data = release()
    data["assets"] = data["assets"][:1]
    assert parse_release(data).asset is None
    still_uploading = release(state="starter")
    assert parse_release(still_uploading).asset is None


def test_the_notes_end_before_the_install_hints() -> None:
    body = "### Behoben\r\n\r\n- Abtauen\r\n\r\n---\r\n\r\n**Update eines laufenden ReifeOS**"
    assert parse_release({**release(), "body": body}).notes == "### Behoben\r\n\r\n- Abtauen"
    assert parse_release({**release(), "body": None}).notes == ""


def test_a_tag_that_is_no_version_is_refused() -> None:
    with pytest.raises(ReleaseError, match="keine gültige Nummer"):
        parse_release({**release(), "tag_name": "nightly"})


def test_a_given_version() -> None:
    url = f"https://api.github.com/repos/{REPO}/releases/tags/v0.8.0"
    found = Releases(REPO, opener=github(**{url: release("0.8.0")})).tagged("0.8.0")
    assert found.version == "0.8.0"
    with pytest.raises(ReleaseError, match="gibt es auf GitHub nicht"):
        Releases(REPO, opener=github(**{url: 404})).tagged("0.8.0")


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (404, "noch keine Version veröffentlicht"),
        (403, "keine weiteren Anfragen"),
        (500, "Fehler 500"),
        (b"<html>", "unerwartet"),
    ],
)
def test_github_problems_are_explained(answer: bytes | int, message: str) -> None:
    with pytest.raises(ReleaseError, match=message):
        Releases(REPO, opener=github(**{LATEST: answer})).latest()


def test_the_changelog_of_a_version() -> None:
    text = "# Was ist neu\n\n## 0.8.1 (24.12.2026)\n\n- Abtauen läuft kürzer\n"
    fake = github(**{changelog_url("0.8.1"): text.encode()})
    assert Releases(REPO, opener=fake).changelog("0.8.1") == text
    [request] = fake.requests
    assert request.get_header("Accept") == "application/vnd.github.raw+json"
    assert request.get_header("Authorization") is None  # anonymous

    fake = github(**{changelog_url("0.8.1", "CHANGELOG.en.md"): b"# What's new\n"})
    assert Releases(REPO, opener=fake).changelog("0.8.1", "CHANGELOG.en.md") == "# What's new\n"


def test_a_changelog_that_cannot_be_read() -> None:
    url = changelog_url("0.8.1")
    with pytest.raises(ReleaseError, match=r"CHANGELOG\.md von ReifeOS 0\.8\.1 gibt es"):
        Releases(REPO, opener=github(**{url: 404})).changelog("0.8.1")
    with pytest.raises(ReleaseError, match="nicht lesbar"):
        Releases(REPO, opener=github(**{url: b"\xff\xfe"})).changelog("0.8.1")
    with pytest.raises(ReleaseError, match="keine Versionsnummer"):
        Releases(REPO, opener=github()).changelog("main")


def test_without_network() -> None:
    def offline(request: urllib.request.Request, timeout: float) -> IO[bytes]:
        raise urllib.error.URLError("Name or service not known")

    with pytest.raises(ReleaseError, match="nicht erreichbar: Name or service not known"):
        Releases(REPO, opener=offline).latest()


def test_only_github_repositories() -> None:
    assert valid_repository(REPO)
    for name in ("ReifeOS", "a/b/c", "../x", "owner/..", "owner/name?x=1"):
        assert not valid_repository(name), name
        with pytest.raises(ReleaseError):
            Releases(name)


def asset(**changes: Any) -> Asset:
    values: dict[str, Any] = {
        "name": "reifeos-0.8.1-update.tar.gz",
        "size": len(BUNDLE),
        "url": "https://github.com/x/download",
        "sha256": DIGEST,
    }
    values.update(changes)
    return Asset(**values)


def downloading(data: bytes) -> Callable[..., AbstractContextManager[IO[bytes]]]:
    return lambda request, timeout: io.BytesIO(data)


def test_download_checks_size_and_checksum(tmp_path: Path) -> None:
    target = tmp_path / "bundle.tar.gz"
    Releases(REPO, opener=downloading(BUNDLE)).download(asset(), target)
    assert target.read_bytes() == BUNDLE

    with pytest.raises(ReleaseError, match="Prüfsumme"):
        Releases(REPO, opener=downloading(BUNDLE[:-1] + b"X")).download(asset(), target)
    with pytest.raises(ReleaseError, match="unvollständig"):
        Releases(REPO, opener=downloading(BUNDLE[:-10])).download(asset(), target)
    with pytest.raises(ReleaseError, match="größer als angekündigt"):
        Releases(REPO, opener=downloading(BUNDLE + b"more")).download(asset(), target)


def test_download_without_checksum_still_checks_the_size(tmp_path: Path) -> None:
    target = tmp_path / "bundle.tar.gz"
    Releases(REPO, opener=downloading(BUNDLE)).download(asset(sha256=None), target)
    assert target.read_bytes() == BUNDLE


def test_an_oversized_asset_is_not_loaded(tmp_path: Path) -> None:
    def never(request: urllib.request.Request, timeout: float) -> AbstractContextManager[IO[bytes]]:
        raise AssertionError("loaded")

    with pytest.raises(ReleaseError, match="zu groß"):
        Releases(REPO, opener=never).download(asset(size=10**9), tmp_path / "x", max_bytes=10**6)
