# SPDX-License-Identifier: GPL-3.0-only
"""In the hotspot every web page leads to ReifeOS (captive portal, step 5.1)."""

from collections.abc import AsyncIterator

import httpx
import pytest

from apitest import CabinetApi, open_api
from reifeos.db import Database

HOTSPOT = "http://10.42.0.1:8080"


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


@pytest.mark.parametrize(
    ("host", "path"),
    [
        ("captive.apple.com", "/hotspot-detect.html"),  # iPhone, Mac
        ("connectivitycheck.gstatic.com", "/generate_204"),  # Android
        ("www.msftconnecttest.com", "/connecttest.txt"),  # Windows
        ("reifeos.local:8080", "/"),
    ],
)
async def test_a_page_of_another_name_leads_to_reifeos(
    api: CabinetApi, host: str, path: str
) -> None:
    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url=HOTSPOT) as phone:
        response = await phone.get(path, headers={"Host": host})
    assert response.status_code == 302
    assert response.headers["location"] == "http://10.42.0.1:8080/"
    assert response.headers["cache-control"] == "no-store"


async def test_reifeos_itself_answers_in_the_hotspot(api: CabinetApi) -> None:
    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url=HOTSPOT) as phone:
        response = await phone.get("/api/auth")
    assert response.status_code == 200
    assert response.json()["password_set"] is True


async def test_only_page_requests_are_sent_on(api: CabinetApi) -> None:
    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url=HOTSPOT) as phone:
        response = await phone.post(
            "/api/auth/login", json={"password": "x"}, headers={"Host": "example.org"}
        )
    assert response.status_code != 302


async def test_outside_the_hotspot_nothing_changes(api: CabinetApi) -> None:
    response = await api.client.get("/api/auth", headers={"Host": "captive.apple.com"})
    assert response.status_code == 200
