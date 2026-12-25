# SPDX-License-Identifier: GPL-3.0-only
"""Users and roles (0.6.0): who may do what at every endpoint, and managing the users."""

import re
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from apitest import PASSWORD, START, CabinetApi, open_api
from reifeos.api import permissions
from reifeos.api.auth import MAX_SESSIONS, PUBLIC_PATHS
from reifeos.api.live import MAX_CONNECTIONS
from reifeos.db import Database, auth
from reifeos.db.users import MAX_USERS, Role

FOR_ADMINS = {
    ("GET", "/api/users"),
    ("POST", "/api/users"),
    ("PATCH", "/api/users/{user_id}"),
    ("DELETE", "/api/users/{user_id}"),
    # hardware
    ("PUT", "/api/calibrations/humidity/{sensor}"),
    ("PUT", "/api/calibrations/probes/{channel}"),
    ("PUT", "/api/calibrations/scales/{number}"),
    ("POST", "/api/calibrations/scales/{number}/calibrate"),
    ("GET", "/api/display/firmware"),
    ("POST", "/api/display/firmware"),
    ("PUT", "/api/display/firmware"),
    ("GET", "/api/system/hardware"),
    ("PUT", "/api/system/hardware"),
    ("PUT", "/api/system/demo"),
    ("GET", "/api/system/hardware/change"),
    # notifications, with addresses and access data
    ("GET", "/api/notifications"),
    ("PUT", "/api/notifications/email"),
    ("PUT", "/api/notifications/pushover"),
    ("PUT", "/api/notifications/telegram"),
    ("PUT", "/api/notifications/openwa"),
    ("PUT", "/api/notifications/mqtt"),
    ("POST", "/api/notifications/webpush/key"),
    ("POST", "/api/notifications/webpush/devices"),
    ("DELETE", "/api/notifications/webpush/devices/{device_id}"),
    ("DELETE", "/api/notifications/{channel}"),
    ("POST", "/api/notifications/{channel}/test"),
    # the Pi
    ("GET", "/api/system/log"),
    ("GET", "/api/system/time"),
    ("PUT", "/api/system/time"),
    ("GET", "/api/system/time/zones"),
    ("PUT", "/api/system/time/zone"),
    ("POST", "/api/system/reboot"),
    ("POST", "/api/system/poweroff"),
    ("GET", "/api/system/network"),
    ("POST", "/api/system/network/scan"),
    ("PUT", "/api/system/network/wifi"),
    ("DELETE", "/api/system/network/wifi/{name}"),
    ("PUT", "/api/system/network/hotspot"),
    ("POST", "/api/system/network/hotspot/start"),
    ("POST", "/api/system/network/hotspot/stop"),
    ("GET", "/api/system/backup"),
    ("PUT", "/api/system/backup"),
    ("POST", "/api/system/backup"),
    ("POST", "/api/system/backup/check"),
    ("GET", "/api/system/restore"),
    ("DELETE", "/api/system/restore"),
    ("POST", "/api/system/restore"),
    ("GET", "/api/system/restore/files"),
    ("POST", "/api/system/restore/fetch"),
    ("PUT", "/api/system/restore/upload"),
    ("GET", "/api/system/update"),
    ("POST", "/api/system/update"),
    ("POST", "/api/system/update/check"),
    ("PUT", "/api/languages"),
    ("GET", "/api/languages/{code}/file"),
    ("DELETE", "/api/languages/{code}"),
}
"""Written out, so that nobody opens one of them without changing this test too."""


@pytest.fixture
async def api(db: Database) -> AsyncIterator[CabinetApi]:
    async with open_api(db) as api:
        yield api


def protected(api: CabinetApi) -> set[tuple[str, str]]:
    found = set()
    for route in iter_route_contexts(api.app.routes):
        if isinstance(route.original_route, APIRoute):
            assert route.path is not None
            found |= {(method, route.path) for method in route.methods or ()}
    return found - PUBLIC_PATHS


def test_the_lists_name_each_endpoint_once() -> None:
    assert not permissions.VIEWER & permissions.USER
    assert not (permissions.VIEWER | permissions.USER) & FOR_ADMINS


async def test_every_endpoint_has_its_role(api: CabinetApi) -> None:
    """A new endpoint fails here until it is clear who may use it."""
    assert protected(api) == permissions.VIEWER | permissions.USER | FOR_ADMINS
    for method, path in FOR_ADMINS:
        assert permissions.needed_role(method, path) is Role.ADMIN


@pytest.mark.parametrize("role", list(Role))
async def test_what_a_role_may_not_do_answers_403(api: CabinetApi, role: Role) -> None:
    """Every endpoint, with real requests: refused before anything else is looked at, or
    let through (then it fails for another reason, such as the missing body)."""
    async with api.login_as(role, "Anna") as client:
        for method, path in sorted(protected(api)):
            if path in {"/api/auth/logout", "/api/live/view"}:
                continue  # let through, and tested on their own
            needed = permissions.needed_role(method, path)
            # an id that does not exist, so nothing happens where it is let through
            response = await client.request(method, re.sub(r"\{\w+\}", "99", path))
            if role.includes(needed):
                assert response.status_code not in {401, 403}, (method, path, response.text)
            else:
                assert response.status_code == 403, (method, path, response.text)
                assert response.json()["detail"] == permissions.REFUSED[needed]


async def test_a_viewer_changes_nothing_in_the_cabinet(api: CabinetApi) -> None:
    async with api.login_as("viewer") as viewer:
        before = (await viewer.get("/api/settings")).json()
        for method, path, body in (
            ("PUT", "/api/control", {"running": False}),
            ("PUT", "/api/control/light", {"on": True}),
            ("PATCH", "/api/settings", {"climate": {"setpoint_temperature": 3}}),
        ):
            assert (await viewer.request(method, path, json=body)).status_code == 403
        assert (await viewer.get("/api/settings")).json() == before
        assert (await viewer.get("/api/status")).json()["running"] is True


async def test_a_user_operates_but_leaves_hardware_and_notifications(api: CabinetApi) -> None:
    async with api.login_as("user") as user:
        changed = await user.patch("/api/settings", json={"climate": {"setpoint_temperature": 14}})
        assert changed.status_code == 200, changed.text
        assert (await user.put("/api/control/light", json={"on": True})).status_code == 200
        for part in sorted(permissions.ADMIN_SETTINGS):
            # also together with something a user may change: then none of it is stored
            both = {"climate": {"setpoint_temperature": 5}, part: {}}
            refused = await user.patch("/api/settings", json=both)
            assert refused.status_code == 403
            assert refused.json()["detail"] == "Das darf nur ein Admin."
        values = (await user.get("/api/settings")).json()["values"]
        assert values["climate"]["setpoint_temperature"] == 14
    assert (await api.client.patch("/api/settings", json={"buzzer": {}})).status_code == 200


# --- managing the users ---------------------------------------------------------------------


async def test_add_users_and_log_in_with_the_name(api: CabinetApi) -> None:
    assert (await api.client.get("/api/auth")).json()["name_needed"] is False
    added = await api.client.post(
        "/api/users", json={"name": " Anna ", "role": "user", "password": "Salami4567"}
    )
    assert added.status_code == 201, added.text
    anna = {"id": 2, "name": "Anna", "role": "user", "created_at": int(START)}
    assert added.json() == {**anna, "last_login_at": None}
    (event,) = await api.events("user_added")
    assert event.message == "Benutzer „Anna“ (User) angelegt von „admin“"

    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://reifeos.test") as phone:
        assert (await phone.get("/api/auth")).json()["name_needed"] is True

        async def login(**body: str) -> httpx.Response:
            return await phone.post("/api/auth/login", json=body)

        nameless = await login(password="Salami4567")
        assert nameless.status_code == 422
        assert "Benutzernamen" in nameless.json()["detail"]
        # the same answer whether the name or the password is wrong
        for body in (
            {"name": "Anna", "password": PASSWORD},  # the admin's
            {"name": "Bernd", "password": "Salami4567"},
        ):
            wrong = await login(**body)
            assert wrong.status_code == 401
            assert wrong.json()["detail"] == "Der Benutzername oder das Passwort ist falsch."
        api.wall.now += 60
        assert (await login(name="anna", password="Salami4567")).status_code == 204
        assert (await phone.get("/api/auth")).json() == {
            "password_set": True,
            "name_needed": True,
            "logged_in": True,
            "user": {"id": 2, "name": "Anna", "role": "user"},
        }
    listed = (await api.client.get("/api/users")).json()
    assert [user["name"] for user in listed] == ["admin", "Anna"]
    assert listed[1] == {**anna, "last_login_at": int(START) + 60}
    assert all("password" not in key for user in listed for key in user)


@pytest.mark.parametrize(
    ("change", "status", "detail"),
    [
        ({"name": "ADMIN"}, 409, "Einen Benutzer „ADMIN“ gibt es schon."),
        ({"name": "  "}, 422, "Der Benutzername darf nicht leer sein."),
        ({"password": "kurz"}, 422, "Das Passwort braucht mindestens 8 Zeichen."),
    ],
)
async def test_what_a_new_user_and_a_change_must_not_have(
    api: CabinetApi, change: dict[str, str], status: int, detail: str
) -> None:
    good = {"name": "Anna", "role": "viewer", "password": PASSWORD}
    refused = await api.client.post("/api/users", json={**good, **change})
    assert (refused.status_code, refused.json()["detail"]) == (status, detail)
    assert (await api.client.post("/api/users", json=good)).status_code == 201
    refused = await api.client.patch("/api/users/2", json=change)
    assert (refused.status_code, refused.json()["detail"]) == (status, detail)
    unknown_role = await api.client.post("/api/users", json={**good, "role": "root"})
    assert unknown_role.status_code == 422


async def test_a_new_role_counts_at_once(api: CabinetApi) -> None:
    light = {"on": True}
    async with api.login_as("viewer") as anna:
        assert (await anna.put("/api/control/light", json=light)).status_code == 403
        changed = await api.client.patch("/api/users/2", json={"role": "user", "name": "Anna"})
        assert changed.json()["role"] == "user"
        assert (await anna.put("/api/control/light", json=light)).status_code == 200
        assert (await anna.get("/api/auth")).json()["user"]["name"] == "Anna"
        await api.client.patch("/api/users/2", json={"role": "viewer"})
        assert (await anna.put("/api/control/light", json=light)).status_code == 403
    first, second = await api.events("user_changed")
    assert first.message == (
        "Benutzer „viewer“ heißt jetzt „Anna“, ist jetzt User (bisher Viewer), geändert von „admin“"
    )
    assert second.message == (
        "Benutzer „Anna“ ist jetzt Viewer (bisher User), geändert von „admin“"
    )
    # nothing new, nothing to tell
    assert (await api.client.patch("/api/users/2", json={"role": "viewer"})).status_code == 200
    assert len(await api.events("user_changed")) == 2


async def test_a_new_password_from_the_admin_logs_out_everywhere(api: CabinetApi) -> None:
    async with api.login_as("user") as anna:
        done = await api.client.patch("/api/users/2", json={"password": "Salami4567"})
        assert done.status_code == 200
        assert (await anna.get("/api/status")).status_code == 401
        old = await anna.post("/api/auth/login", json={"name": "user", "password": PASSWORD})
        assert old.status_code == 401
        new = {"name": "user", "password": "Salami4567"}
        assert (await anna.post("/api/auth/login", json=new)).status_code == 204
    assert (await api.client.get("/api/status")).status_code == 200  # the admin stays
    (event,) = await api.events("user_changed")
    assert event.message == "Benutzer „user“ hat ein neues Passwort, geändert von „admin“"


async def test_a_viewer_changes_the_own_password_only(api: CabinetApi) -> None:
    async with api.login_as("viewer") as viewer:
        body = {"current_password": PASSWORD, "new_password": "Salami4567"}
        assert (await viewer.put("/api/auth/password", json=body)).status_code == 204
        assert (await viewer.get("/api/status")).status_code == 200
    assert (await api.client.get("/api/status")).status_code == 200  # not logged out
    again = await api.client.post("/api/auth/login", json={"name": "admin", "password": PASSWORD})
    assert again.status_code == 204


async def test_a_deleted_user_is_out_at_once(api: CabinetApi) -> None:
    async with api.login_as("user") as anna:
        assert (await api.client.delete("/api/users/2")).status_code == 204
        assert (await anna.get("/api/status")).status_code == 401
    assert (await api.client.get("/api/auth")).json()["name_needed"] is False
    (event,) = await api.events("user_removed")
    assert event.message == "Benutzer „user“ gelöscht von „admin“"
    gone = "Diesen Benutzer gibt es nicht (mehr)."
    assert (await api.client.delete("/api/users/2")).json()["detail"] == gone
    missing = await api.client.patch("/api/users/2", json={"role": "admin"})
    assert (missing.status_code, missing.json()["detail"]) == (404, gone)


async def test_nobody_locks_themselves_or_everyone_out(api: CabinetApi) -> None:
    for role in ("viewer", "user"):
        refused = await api.client.patch("/api/users/1", json={"role": role})
        assert refused.status_code == 409
    assert (await api.client.delete("/api/users/1")).status_code == 409
    refused = await api.client.patch("/api/users/1", json={"password": "Salami4567"})
    assert refused.status_code == 409
    assert "Mein Konto" in refused.json()["detail"]
    # the own name is fine, and so is the role one has already
    renamed = await api.client.patch("/api/users/1", json={"name": "Thorsten", "role": "admin"})
    assert renamed.json()["name"] == "Thorsten"
    assert (await api.client.get("/api/auth")).json()["user"]["name"] == "Thorsten"


async def test_another_admin_can_take_over(api: CabinetApi) -> None:
    async with api.login_as("admin", "Bernd") as bernd:
        assert (await bernd.patch("/api/users/1", json={"role": "user"})).status_code == 200
        assert (await api.client.get("/api/users")).status_code == 403
        assert (await bernd.delete("/api/users/1")).status_code == 204
        assert (await bernd.get("/api/auth")).json()["name_needed"] is False


async def test_the_number_of_users_is_bounded(
    api: CabinetApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert MAX_USERS * MAX_SESSIONS <= 1000
    assert MAX_CONNECTIONS <= MAX_SESSIONS
    monkeypatch.setattr("reifeos.db.users.MAX_USERS", 2)
    for name, status in (("Anna", 201), ("Bernd", 409)):
        body = {"name": name, "role": "viewer", "password": PASSWORD}
        assert (await api.client.post("/api/users", json=body)).status_code == status


async def test_many_logins_of_one_user_do_not_end_those_of_others(api: CabinetApi) -> None:
    async with api.login_as("viewer") as viewer:
        for _ in range(MAX_SESSIONS + 2):
            body = {"name": "viewer", "password": PASSWORD}
            assert (await viewer.post("/api/auth/login", json=body)).status_code == 204
            api.wall.now += 1
    assert await api.db.read(auth.count_sessions) == MAX_SESSIONS + 1
    assert (await api.client.get("/api/status")).status_code == 200
