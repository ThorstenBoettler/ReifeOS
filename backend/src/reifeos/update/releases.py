# SPDX-License-Identifier: GPL-3.0-only
"""New versions from the GitHub releases of the public repository (step 5.2).

Anonymous requests to the GitHub API: no token on the Pi. GitHub allows 60 of them per
hour and address, the service asks once a day. Each release carries its update file
(:mod:`.bundle`) as an asset; GitHub gives its SHA-256 (``digest``), which the download
checks besides the size.
"""

import hashlib
import json
import logging
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Final

from reifeos import __version__
from reifeos.update.bundle import MAX_BUNDLE_BYTES, bundle_name
from reifeos.update.changelog import CHANGELOG
from reifeos.update.versions import is_version

logger = logging.getLogger(__name__)

API: Final = "https://api.github.com"
TIMEOUT_S: Final = 30.0
MAX_ANSWER_BYTES: Final = 2 * 1024 * 1024
MAX_NOTES: Final = 20_000
_REPOSITORY: Final = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
_DIGEST: Final = re.compile(r"^sha256:([0-9a-f]{64})$")
# the release workflow puts how to install it below a rule; the notes are what is above
_RULE: Final = re.compile(r"\r?\n---\r?\n")
_CHUNK: Final = 256 * 1024

Opener = Callable[[urllib.request.Request, float], AbstractContextManager[IO[bytes]]]


def _urlopen(request: urllib.request.Request, timeout: float) -> AbstractContextManager[IO[bytes]]:
    return urllib.request.urlopen(request, timeout=timeout)  # type: ignore[no-any-return]


class ReleaseError(Exception):
    """GitHub could not be asked, or the release is not usable; ``str()`` in German."""


def valid_repository(name: str) -> bool:
    return bool(_REPOSITORY.match(name)) and ".." not in name


@dataclass(frozen=True, slots=True)
class Asset:
    name: str
    size: int
    url: str
    sha256: str | None


@dataclass(frozen=True, slots=True)
class Release:
    version: str
    name: str
    published_at: str
    """As GitHub writes it, e.g. ``2026-12-24T10:00:00Z``."""
    url: str
    """The release page on GitHub."""
    notes: str
    asset: Asset | None
    """The update file; ``None`` if the release has none (yet)."""
    notes_since: str | None = None
    """The version since which ``notes`` have every change; ``None``: they are just the
    text of this release."""
    notes_en: str = ""
    """``notes`` in English; empty: there are only the German ones."""


def parse_release(data: Any) -> Release:
    if not isinstance(data, dict):
        raise ReleaseError("GitHub hat unerwartet geantwortet")
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v") or not is_version(tag[1:]):
        raise ReleaseError(f"Die neueste Version auf GitHub hat keine gültige Nummer ({tag!r})")
    version = tag[1:]
    wanted = bundle_name(version)
    asset = None
    for entry in data.get("assets") or []:
        if not isinstance(entry, dict) or entry.get("name") != wanted:
            continue
        if entry.get("state", "uploaded") != "uploaded":
            continue
        url = entry.get("browser_download_url")
        size = entry.get("size")
        if not isinstance(url, str) or not url.startswith("https://") or not isinstance(size, int):
            continue
        digest = entry.get("digest")
        match = _DIGEST.match(digest) if isinstance(digest, str) else None
        asset = Asset(wanted, size, url, match[1] if match else None)
    notes = data.get("body")
    return Release(
        version=version,
        name=str(data.get("name") or f"ReifeOS {version}"),
        published_at=str(data.get("published_at") or ""),
        url=str(data.get("html_url") or ""),
        notes=_RULE.split(notes, maxsplit=1)[0].strip()[:MAX_NOTES]
        if isinstance(notes, str)
        else "",
        asset=asset,
    )


class Releases:
    def __init__(
        self,
        repository: str,
        *,
        opener: Opener = _urlopen,
        api: str = API,
        timeout_s: float = TIMEOUT_S,
    ) -> None:
        if not valid_repository(repository):
            raise ReleaseError(f"„{repository}“ ist kein GitHub-Repository (besitzer/name)")
        self.repository = repository
        self.opener = opener
        self.api = api
        self.timeout_s = timeout_s

    def _request(self, url: str, accept: str) -> urllib.request.Request:
        return urllib.request.Request(
            url,
            headers={
                "Accept": accept,
                "User-Agent": f"ReifeOS/{__version__}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    def _get(self, path: str, accept: str, missing: str) -> bytes:
        request = self._request(f"{self.api}/repos/{self.repository}/{path}", accept)
        try:
            with self.opener(request, self.timeout_s) as answer:
                data = answer.read(MAX_ANSWER_BYTES + 1)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ReleaseError(missing) from None
            if exc.code in {403, 429}:
                raise ReleaseError(
                    "GitHub lässt gerade keine weiteren Anfragen zu, bitte später noch einmal"
                ) from None
            raise ReleaseError(f"GitHub antwortet mit Fehler {exc.code}") from None
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ReleaseError(f"GitHub ist nicht erreichbar: {reason}") from None
        if len(data) > MAX_ANSWER_BYTES:
            raise ReleaseError("Die Antwort von GitHub ist zu groß")
        return data

    def _get_json(self, path: str, missing: str) -> Any:
        data = self._get(path, "application/vnd.github+json", missing)
        try:
            return json.loads(data)
        except ValueError:
            raise ReleaseError("GitHub hat unerwartet geantwortet") from None

    def latest(self) -> Release:
        """The newest published release (not a draft, not a pre-release)."""
        return parse_release(
            self._get_json("releases/latest", "Auf GitHub ist noch keine Version veröffentlicht")
        )

    def tagged(self, version: str) -> Release:
        if not is_version(version):
            raise ReleaseError(f"„{version}“ ist keine Versionsnummer (X.Y.Z)")
        missing = f"ReifeOS {version} gibt es auf GitHub nicht"
        return parse_release(self._get_json(f"releases/tags/v{version}", missing))

    def changelog(self, version: str, file: str = CHANGELOG) -> str:
        """``file`` from the root of the repository as it was at the tag of ``version``."""
        if not is_version(version):
            raise ReleaseError(f"„{version}“ ist keine Versionsnummer (X.Y.Z)")
        data = self._get(
            f"contents/{file}?ref=v{version}",
            "application/vnd.github.raw+json",
            f"{file} von ReifeOS {version} gibt es auf GitHub nicht",
        )
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise ReleaseError(f"{file} von ReifeOS {version} ist nicht lesbar") from None

    def download(self, asset: Asset, target: Path, *, max_bytes: int = MAX_BUNDLE_BYTES) -> None:
        """Store the asset in ``target``; checks size and, where GitHub gives one, SHA-256."""
        if asset.size > max_bytes:
            raise ReleaseError(f"{asset.name} ist zu groß ({asset.size} Byte)")
        if asset.sha256 is None:
            logger.warning("GitHub gives no checksum for %s, only its size is checked", asset.name)
        digest = hashlib.sha256()
        size = 0
        request = self._request(asset.url, "application/octet-stream")
        try:
            with self.opener(request, self.timeout_s) as answer, target.open("wb") as file:
                while chunk := answer.read(_CHUNK):
                    size += len(chunk)
                    if size > asset.size:
                        raise ReleaseError(f"{asset.name} ist größer als angekündigt")
                    digest.update(chunk)
                    file.write(chunk)
        except urllib.error.HTTPError as exc:
            raise ReleaseError(f"Laden von {asset.name}: Fehler {exc.code}") from None
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ReleaseError(f"Laden von {asset.name} abgebrochen: {reason}") from None
        if size != asset.size:
            raise ReleaseError(f"{asset.name} ist unvollständig ({size} von {asset.size} Byte)")
        if asset.sha256 is not None and digest.hexdigest() != asset.sha256:
            raise ReleaseError(f"Prüfsumme von {asset.name} stimmt nicht")
