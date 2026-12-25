# SPDX-License-Identifier: GPL-3.0-only
"""The web interface: the built files from ``frontend/``, served by the service.

``npm run build`` puts them into ``reifeos/web`` inside the package, with a gzipped copy
of every larger file next to it, so the wheel carries the interface to the Pi and nothing
there needs Node. The files are listed once at the start; a request only looks them up.

- ``/assets/...`` have a content hash in their name: the browser keeps them for a year.
- Every other path without its own file is a page of the app (``/login``, later
  ``/settings``): it gets ``index.html``, which the browser always checks again, so a new
  version is there right after an update.
- ``/api/...`` never gets a page: an unknown endpoint stays a 404 in JSON.

The files are public like any login page; what is behind the login is the API.
"""

import logging
import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

logger = logging.getLogger(__name__)

PACKAGE_DIR: Final = Path(__file__).resolve().parent.parent / "web"
INDEX: Final = "index.html"
ASSETS: Final = "assets/"
ASSET_CACHE: Final = "public, max-age=31536000, immutable"
PAGE_CACHE: Final = "no-cache"
MISSING = (
    "Die Oberfläche ist in diesem Paket nicht enthalten. Bauen: im Ordner frontend "
    "npm ci && npm run build, dann neu installieren. Die API läuft trotzdem: /api/docs"
)
METHODS: Final = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]

MEDIA_TYPES: Final = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}
"""Fixed here rather than taken from the Pi's ``/etc/mime.types``."""


def content_security_policy(host: str) -> str:
    """Only this Pi: scripts, styles, pictures and the live WebSocket (``/api/live``)."""
    return "; ".join(
        (
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "media-src 'self' blob:",
            "font-src 'self'",
            f"connect-src 'self' ws://{host} wss://{host}",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        )
    )


@dataclass(frozen=True, slots=True)
class WebFile:
    path: Path
    gzipped: Path | None
    media_type: str


def media_type(name: str) -> str:
    suffix = Path(name).suffix.lower()
    return MEDIA_TYPES.get(suffix) or mimetypes.guess_type(name)[0] or "application/octet-stream"


def list_files(directory: Path) -> dict[str, WebFile]:
    """Every file below ``directory`` by its path in the URL, with its gzipped copy."""
    files: dict[str, WebFile] = {}
    for root, _, names in os.walk(directory):
        for name in names:
            if name.endswith(".gz"):
                continue
            path = Path(root) / name
            gzipped = path.with_name(name + ".gz")
            key = path.relative_to(directory).as_posix()
            files[key] = WebFile(path, gzipped if gzipped.is_file() else None, media_type(name))
    return files


class WebInterface:
    """The endpoint for every path the API does not have."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.files = list_files(directory) if directory.is_dir() else {}
        self.index = self.files.get(INDEX)
        if self.index is None:
            logger.warning("No web interface in %s, only the API is served", directory)

    async def respond(self, request: Request) -> Response:
        path: str = request.path_params["path"]
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if request.method not in ("GET", "HEAD"):
            return JSONResponse({"detail": "Method Not Allowed"}, status_code=405)
        if self.index is None:
            return JSONResponse({"detail": MISSING}, status_code=404)
        file = self.files.get(path)
        if file is None:
            if "." in path.rsplit("/", 1)[-1]:  # a file that is not there, not a page
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            file = self.index
        cache = ASSET_CACHE if path.startswith(ASSETS) else PAGE_CACHE
        return self._send(request, file, cache, page=file is self.index)

    def _send(self, request: Request, file: WebFile, cache: str, *, page: bool) -> Response:
        headers = {"cache-control": cache, "x-content-type-options": "nosniff"}
        if page:
            host = request.headers.get("host", "")
            headers["content-security-policy"] = content_security_policy(host)
            headers["referrer-policy"] = "same-origin"
        path = file.path
        if file.gzipped is not None:
            headers["vary"] = "Accept-Encoding"
            if "gzip" in request.headers.get("accept-encoding", ""):
                path = file.gzipped
                headers["content-encoding"] = "gzip"
        return FileResponse(path, media_type=file.media_type, headers=headers)
