# SPDX-License-Identifier: GPL-3.0-only
"""Managing the users (0.6.0), only for admins.

An admin adds users with a first password and a role, renames them, gives them another role
or a new password, and removes them. A new role counts at once, also in a browser that is
logged in; a new password logs the user out everywhere.

Nobody can lock everyone out: an admin cannot remove themselves or take the role from
themselves, and the last admin always stays one. The own password changes with
``PUT /api/auth/password``, which asks for the current one.
"""

import sqlite3
from functools import partial
from typing import Annotated, Any

from fastapi import APIRouter, Path, Response, status
from pydantic import BaseModel, ConfigDict, Field

from reifeos import passwords
from reifeos.api.auth import Context, CurrentSession, check_new_password, hash_password
from reifeos.api.common import RESPONSES, problem
from reifeos.db import auth as auth_db
from reifeos.db import users as users_db
from reifeos.db.users import LastAdminError, NameTakenError, Role, User

router = APIRouter(prefix="/api/users", tags=["Benutzer"], responses=RESPONSES)

UNKNOWN = "Diesen Benutzer gibt es nicht (mehr)."
LAST_ADMIN = "Es muss mindestens einen Admin geben."
OWN_ROLE = "Die eigene Rolle kann nur ein anderer Admin ändern."
OWN_ACCOUNT = "Das eigene Konto kann nur ein anderer Admin löschen."
OWN_PASSWORD = "Das eigene Passwort änderst du unter „Mein Konto“."

Name = Annotated[str, Field(max_length=200, examples=["Anna"])]
Password = Annotated[str, Field(max_length=4 * passwords.MAX_LENGTH)]
UserId = Annotated[int, Path(ge=1)]


class UserOut(BaseModel):
    id: int
    name: str
    role: Role
    """``viewer``: only watches, ``user``: operates the cabinet, ``admin``: everything."""
    created_at: int
    last_login_at: int | None
    """``null``: never logged in."""

    @classmethod
    def of(cls, user: User) -> "UserOut":
        return cls(
            id=user.id,
            name=user.name,
            role=user.role,
            created_at=user.created_at,
            last_login_at=user.last_login_at,
        )


class NewUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    role: Role
    password: Password


class UserChange(BaseModel):
    """What is left out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    role: Role | None = None
    password: Password | None = None


CHANGE_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"description": UNKNOWN},
    409: {"description": "Der Name ist vergeben, oder es bliebe kein Admin übrig."},
    422: {"description": "Der Name oder das Passwort erfüllt die Regeln nicht."},
}


def _checked_name(name: str) -> str:
    name = name.strip()
    wrong = users_db.name_problem(name)
    if wrong is not None:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, wrong)
    return name


def _taken(name: str) -> Exception:
    return problem(status.HTTP_409_CONFLICT, f"Einen Benutzer „{name}“ gibt es schon.")


@router.get("", summary="Alle Benutzer")
async def list_users(ctx: Context) -> list[UserOut]:
    return [UserOut.of(user) for user in await ctx.db.read(users_db.all_users)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Benutzer anlegen",
    responses={code: CHANGE_RESPONSES[code] for code in (409, 422)},
)
async def add_user(body: NewUser, session: CurrentSession, ctx: Context) -> UserOut:
    """Ab dem zweiten Benutzer fragt die Anmeldung auch nach dem Benutzernamen."""
    name = _checked_name(body.name)
    check_new_password(body.password)
    hashed = await hash_password(ctx, body.password)

    def store(conn: sqlite3.Connection) -> User | None:
        if users_db.count(conn) >= users_db.MAX_USERS:
            return None
        return users_db.add(conn, name, body.role, hashed, ts=int(ctx.clock()))

    try:
        user = await ctx.db.write(store)
    except NameTakenError:
        raise _taken(name) from None
    if user is None:
        raise problem(
            status.HTTP_409_CONFLICT, f"Mehr als {users_db.MAX_USERS} Benutzer gehen nicht."
        )
    await ctx.events.emit(
        "user_added",
        "info",
        f"Benutzer „{user.name}“ ({user.role.label}) angelegt von „{session.user.name}“",
    )
    return UserOut.of(user)


@router.patch(
    "/{user_id}",
    summary="Namen, Rolle oder Passwort eines Benutzers ändern",
    responses=CHANGE_RESPONSES,
)
async def change_user(
    user_id: UserId, body: UserChange, session: CurrentSession, ctx: Context
) -> UserOut:
    """Nur die angegebenen Werte ändern sich. Eine neue Rolle gilt sofort, ein neues
    Passwort meldet den Benutzer überall ab."""
    own = user_id == session.user.id
    if own and body.role is not None and body.role is not session.user.role:
        raise problem(status.HTTP_409_CONFLICT, OWN_ROLE)
    if own and body.password is not None:
        raise problem(status.HTTP_409_CONFLICT, OWN_PASSWORD)
    name = None if body.name is None else _checked_name(body.name)
    hashed = None
    if body.password is not None:
        check_new_password(body.password)
        hashed = await hash_password(ctx, body.password)

    def store(conn: sqlite3.Connection) -> tuple[User, User] | None:
        before = users_db.get(conn, user_id)
        after = users_db.change(conn, user_id, name=name, role=body.role)
        if before is None or after is None:
            return None
        if hashed is not None:
            users_db.set_password(conn, user_id, hashed, ts=int(ctx.clock()))
            auth_db.delete_sessions(conn, user_id)
        return before, after

    try:
        changed = await ctx.db.write(store)
    except NameTakenError:
        assert name is not None
        raise _taken(name) from None
    except LastAdminError:
        raise problem(status.HTTP_409_CONFLICT, LAST_ADMIN) from None
    if changed is None:
        raise problem(status.HTTP_404_NOT_FOUND, UNKNOWN)
    before, after = changed
    ctx.logins_changed()
    what = []
    if after.name != before.name:
        what.append(f"heißt jetzt „{after.name}“")
    if after.role is not before.role:
        what.append(f"ist jetzt {after.role.label} (bisher {before.role.label})")
    if hashed is not None:
        what.append("hat ein neues Passwort")
    if what:
        await ctx.events.emit(
            "user_changed",
            "info",
            f"Benutzer „{before.name}“ {', '.join(what)}, geändert von „{session.user.name}“",
        )
    return UserOut.of(after)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Benutzer löschen",
    responses={code: CHANGE_RESPONSES[code] for code in (404, 409)},
)
async def delete_user(user_id: UserId, session: CurrentSession, ctx: Context) -> Response:
    """Der Benutzer ist damit auch überall abgemeldet."""
    if user_id == session.user.id:
        raise problem(status.HTTP_409_CONFLICT, OWN_ACCOUNT)
    try:
        user = await ctx.db.write(partial(users_db.delete, user_id=user_id))
    except LastAdminError:
        raise problem(status.HTTP_409_CONFLICT, LAST_ADMIN) from None
    if user is None:
        raise problem(status.HTTP_404_NOT_FOUND, UNKNOWN)
    ctx.logins_changed()
    await ctx.events.emit(
        "user_removed", "info", f"Benutzer „{user.name}“ gelöscht von „{session.user.name}“"
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
