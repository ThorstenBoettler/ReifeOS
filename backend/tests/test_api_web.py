# SPDX-License-Identifier: GPL-3.0-only
"""The web interface, served by the service."""

import gzip
import json
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from reifeos.api import ApiContext, create_app
from reifeos.api.openapi import schema
from reifeos.api.web import MISSING, content_security_policy
from reifeos.config import ApiSettings
from reifeos.core.events import EventLog
from reifeos.db import Database

FRONTEND = Path(__file__).parents[2] / "frontend"
INDEX = b"<!doctype html><title>ReifeOS</title>"
SCRIPT = b"console.log('ReifeOS')" * 100


@pytest.fixture
def web(tmp_path: Path) -> Path:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_bytes(INDEX)
    (web / "favicon.svg").write_bytes(b"<svg/>")
    (web / "assets" / "index-Ab12.js").write_bytes(SCRIPT)
    (web / "assets" / "index-Ab12.js.gz").write_bytes(gzip.compress(b"from the gzipped copy"))
    (web / "assets" / "index-Ab12.css").write_bytes(b"body{}")
    (web / "assets" / "waagen-Ab12.webp").write_bytes(b"RIFF")
    return web


def client(db: Database, web_dir: Path) -> httpx.AsyncClient:
    context = ApiContext(
        db=db,
        settings=ApiSettings(web_dir=web_dir),
        events=EventLog(db),
        version="1.2.3",
        hardware="simulator",
        started_at=0,
    )
    transport = httpx.ASGITransport(app=create_app(context))
    return httpx.AsyncClient(transport=transport, base_url="http://reifeos.test")


@pytest.fixture
async def browser(db: Database, web: Path) -> AsyncIterator[httpx.AsyncClient]:
    async with client(db, web) as browser:
        yield browser


@pytest.mark.parametrize("path", ["/", "/login", "/settings/climate", "/index.html"])
async def test_every_page_is_the_app(browser: httpx.AsyncClient, path: str) -> None:
    response = await browser.get(path)
    assert response.status_code == 200
    assert response.content == INDEX
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["content-security-policy"] == content_security_policy("reifeos.test")
    assert (
        "connect-src 'self' ws://reifeos.test wss://reifeos.test"
        in (response.headers["content-security-policy"])
    )
    # the video of a timelapse is made in the browser, which plays it from its memory
    assert "media-src 'self' blob:" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_assets_are_kept_and_sent_gzipped(browser: httpx.AsyncClient) -> None:
    response = await browser.get("/assets/index-Ab12.js", headers={"accept-encoding": "gzip"})
    assert response.status_code == 200
    assert response.content == b"from the gzipped copy"  # httpx unpacks it
    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["content-type"] == "text/javascript; charset=utf-8"
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert response.headers["vary"] == "Accept-Encoding"
    assert "content-security-policy" not in response.headers

    response = await browser.get("/assets/index-Ab12.js", headers={"accept-encoding": "identity"})
    assert response.content == SCRIPT
    assert "content-encoding" not in response.headers

    response = await browser.get("/assets/index-Ab12.css")
    assert response.content == b"body{}"
    assert response.headers["content-type"] == "text/css; charset=utf-8"
    assert "vary" not in response.headers  # no gzipped copy

    response = await browser.get("/assets/waagen-Ab12.webp")
    assert response.headers["content-type"] == "image/webp"

    response = await browser.get("/favicon.svg")
    assert response.headers["content-type"] == "image/svg+xml"
    assert response.headers["cache-control"] == "no-cache"


async def test_head(browser: httpx.AsyncClient) -> None:
    response = await browser.head("/")
    assert response.status_code == 200
    assert response.content == b""


@pytest.mark.parametrize(
    ("method", "path", "status", "detail"),
    [
        ("GET", "/assets/gone-Zz99.js", 404, "Not Found"),
        ("GET", "/robots.txt", 404, "Not Found"),
        ("GET", "/assets/index-Ab12.js.gz", 404, "Not Found"),
        ("GET", "/api/nothing", 404, "Not Found"),
        ("POST", "/api/nothing", 404, "Not Found"),
        ("GET", "/api", 404, "Not Found"),
        ("POST", "/login", 405, "Method Not Allowed"),
    ],
)
async def test_what_is_not_there(
    browser: httpx.AsyncClient, method: str, path: str, status: int, detail: str
) -> None:
    response = await browser.request(method, path)
    assert response.status_code == status
    assert response.json() == {"detail": detail}


async def test_the_api_stays_the_api(browser: httpx.AsyncClient) -> None:
    response = await browser.get("/api/auth")
    assert response.json()["password_set"] is False
    response = await browser.get("/api/system")
    assert response.status_code == 401
    response = await browser.get("/api/docs")
    assert "swagger" in response.text.lower()


async def test_without_a_built_interface(
    db: Database, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with client(db, tmp_path / "nothing") as browser:
        response = await browser.get("/")
        assert response.status_code == 404
        assert response.json() == {"detail": MISSING}
        assert (await browser.get("/api/auth")).status_code == 200
    assert f"No web interface in {tmp_path / 'nothing'}" in caplog.text


def test_the_frontend_types_come_from_the_current_api() -> None:
    """``frontend/openapi.json`` is what the service describes; else: ``npm run api``."""
    stored = json.loads((FRONTEND / "openapi.json").read_text(encoding="utf-8"))
    current = json.loads(json.dumps(schema()))
    assert stored == current, "frontend/openapi.json ist veraltet: im Ordner frontend npm run api"
