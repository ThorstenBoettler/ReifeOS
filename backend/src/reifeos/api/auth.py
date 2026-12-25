# SPDX-License-Identifier: GPL-3.0-only
"""Login for the API (step 3.1), with users and roles (0.6.0).

There is no default password: on the first start the password of the first user, the admin
"admin", is set with ``POST /api/auth/setup`` (or ``reifeos password`` on the Pi). That
admin adds the others (:mod:`reifeos.api.users`). As long as there is only one user, the
login needs no name, as before 0.6.0.

A login gives the browser a session cookie: random, ``HttpOnly`` (scripts cannot read it)
and ``SameSite=Strict`` (other web sites cannot send requests with it). It lasts
``session_days`` after the last request.

Every endpoint needs a session (:func:`require_login`), except those in
:data:`PUBLIC_PATHS` that the login page needs. Without a valid session the answer is
401 with ``{"detail": "nicht angemeldet"}``. Then the role of its user has to be enough for
the endpoint (:func:`require_role`, :mod:`reifeos.api.permissions`), otherwise it is 403.
"""

import asyncio
import logging
import math
import sqlite3
from functools import partial
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Security, status
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, Field

from reifeos import passwords
from reifeos.api import permissions
from reifeos.api.context import AccountKey, ApiContext
from reifeos.db import auth as auth_db
from reifeos.db import users as users_db
from reifeos.db.auth import Session
from reifeos.db.users import Role, User

logger = logging.getLogger(__name__)

COOKIE = "reifeos_session"
NOT_LOGGED_IN = "nicht angemeldet"
TOUCH_INTERVAL_S = 3600
"""A session's last use is written at most this often, to spare the SD card."""
MAX_SESSIONS = 20
"""Logged-in browsers per user at most; a new login ends the one unused the longest."""
_CLIENT_CHARS = 200

PUBLIC_PATHS = frozenset(
    {
        ("GET", "/api/auth"),
        ("POST", "/api/auth/setup"),
        ("POST", "/api/auth/login"),
        ("GET", "/api/languages"),
        ("GET", "/api/languages/{code}/interface"),
    }
)
"""The endpoints that work without a session: they are needed to get one, and for the
language of the login page."""

cookie = APIKeyCookie(
    name=COOKIE,
    auto_error=False,
    description="Sitzung: Das Cookie setzt `POST /api/auth/login` (oder `/setup`).",
)


def context(request: Request) -> ApiContext:
    ctx: ApiContext = request.app.state.context
    return ctx


Context = Annotated[ApiContext, Depends(context)]
Token = Annotated[str | None, Security(cookie)]


class Account(BaseModel):
    """Who is logged in."""

    id: int
    name: str
    role: Role

    @classmethod
    def of(cls, user: User) -> "Account":
        return cls(id=user.id, name=user.name, role=user.role)


class AuthState(BaseModel):
    password_set: bool
    """False until the password is set on the first start."""
    name_needed: bool
    """The login needs the user name too: there is more than one user."""
    logged_in: bool
    """This browser has a valid session."""
    user: Account | None
    """Whose session it is; ``null`` without one."""


class PasswordBody(BaseModel):
    password: str = Field(max_length=4 * passwords.MAX_LENGTH)


class LoginBody(PasswordBody):
    name: str | None = Field(default=None, max_length=200)
    """The user name; not needed while there is only one user (``name_needed``)."""


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=4 * passwords.MAX_LENGTH)
    new_password: str = Field(max_length=4 * passwords.MAX_LENGTH)


async def valid_session(ctx: ApiContext, token: str) -> Session | None:
    """The session of a cookie, ``None`` if it is unknown or ran out."""
    session = await ctx.db.read(
        partial(auth_db.get_session, token_hash=passwords.token_hash(token))
    )
    if session is None or ctx.clock() - session.last_used_at > ctx.session_s:
        return None
    return session


def _set_cookie(response: Response, request: Request, token: str, ctx: ApiContext) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=ctx.session_s,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="strict",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")


def _cleared_cookie_header() -> dict[str, str]:
    response = Response()
    _clear_cookie(response)
    return {"set-cookie": response.headers["set-cookie"]}


async def require_login(
    request: Request, response: Response, ctx: Context, token: Token
) -> Session:
    """The session of the request; 401 "nicht angemeldet" without a valid one."""
    session = None if token is None else await valid_session(ctx, token)
    if session is None:
        # a cookie that no longer works is removed from the browser
        headers = None if token is None else _cleared_cookie_header()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, NOT_LOGGED_IN, headers=headers)
    assert token is not None
    if await touch(ctx, session):
        _set_cookie(response, request, token, ctx)  # the cookie lasts as long as the session
    return session


async def require_role(
    request: Request, session: Annotated[Session, Depends(require_login)]
) -> None:
    """Before every endpoint behind the login: the role of the user has to be enough."""
    needed = permissions.needed_role(request.method, request.scope["route"].path)
    if not session.user.role.includes(needed):
        raise forbidden(needed)


def forbidden(needed: Role) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, permissions.REFUSED[needed])


async def touch(ctx: ApiContext, session: Session) -> bool:
    """Note that the session is in use (at most every :data:`TOUCH_INTERVAL_S`);
    ``True`` if it was due."""
    now = int(ctx.clock())
    if now - session.last_used_at < TOUCH_INTERVAL_S:
        return False
    await ctx.db.write(partial(auth_db.touch_session, token_hash=session.token_hash, ts=now))
    return True


CurrentSession = Annotated[Session, Depends(require_login)]


async def hash_password(ctx: ApiContext, password: str) -> str:
    async with ctx.hashing:
        return await asyncio.to_thread(passwords.hash_password, password)


async def _verify(ctx: ApiContext, hashed: str, password: str) -> bool:
    async with ctx.hashing:
        return await asyncio.to_thread(passwords.verify, hashed, password)


def client_of(request: Request) -> str:
    return request.client.host if request.client is not None else "unbekannt"


def check_new_password(password: str) -> None:
    problem = passwords.problem(password)
    if problem is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)


def _check_throttle(ctx: ApiContext, client: str) -> None:
    wait = ctx.throttle.blocked_for(client, ctx.clock())
    if wait > 0:
        seconds = math.ceil(wait)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Zu viele falsche Passwörter, wieder möglich in {seconds} s.",
            headers={"retry-after": str(seconds)},
        )


async def _wrong_password(ctx: ApiContext, client: str, account: AccountKey) -> None:
    block = ctx.throttle.failed(client, account, ctx.clock())
    logger.warning("Wrong password from %s", client)
    if block > 0:
        failures = ctx.throttle.failures(client)
        await ctx.events.emit(
            "login_blocked",
            "warning",
            f"{failures} falsche Passwörter in Folge von {client}, "
            f"Anmeldung für {block:.0f} s gesperrt",
            {"client": client, "failures": failures, "blocked_s": block},
        )


async def _start_session(ctx: ApiContext, request: Request, response: Response, user: User) -> None:
    token = passwords.new_token()
    now = int(ctx.clock())
    client = request.headers.get("user-agent", "")[:_CLIENT_CHARS]

    def store(conn: sqlite3.Connection) -> None:
        auth_db.prune_sessions(
            conn, user.id, idle_s=ctx.session_s, keep_newest=MAX_SESSIONS - 1, ts=now
        )
        auth_db.add_session(conn, passwords.token_hash(token), user.id, client, ts=now)
        users_db.logged_in(conn, user.id, ts=now)

    await ctx.db.write(store)
    _set_cookie(response, request, token, ctx)
    logger.info("Login of %s from %s", user.name, client_of(request))


# --- endpoints ----------------------------------------------------------------------------

public_router = APIRouter(prefix="/api/auth", tags=["Anmeldung"])
router = APIRouter(prefix="/api/auth", tags=["Anmeldung"])

_NOT_LOGGED_IN: dict[int | str, dict[str, Any]] = {401: {"description": NOT_LOGGED_IN}}


@public_router.get("", summary="Ist ein Passwort gesetzt, und wer ist hier angemeldet?")
async def get_state(ctx: Context, token: Token) -> AuthState:
    """Ohne Anmeldung erreichbar, damit die Oberfläche weiß, ob sie das Einrichten oder
    den Login zeigen soll, und ob der Login einen Benutzernamen braucht."""
    users = await ctx.db.read(users_db.count)
    session = None if token is None else await valid_session(ctx, token)
    return AuthState(
        password_set=users > 0,
        name_needed=users > 1,
        logged_in=session is not None,
        user=None if session is None else Account.of(session.user),
    )


@public_router.post(
    "/setup",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Passwort beim ersten Start setzen und anmelden",
    responses={
        409: {"description": "Das Passwort ist schon gesetzt"},
        422: {"description": "Das Passwort erfüllt die Regeln nicht"},
    },
)
async def setup(body: PasswordBody, request: Request, response: Response, ctx: Context) -> None:
    """Legt den ersten Benutzer an, den Admin `admin`. Geht nur, solange es noch keinen
    gibt. Danach ändert das Passwort `PUT /api/auth/password` (angemeldet) oder
    `reifeos password` auf dem Pi."""
    check_new_password(body.password)
    already = HTTPException(
        status.HTTP_409_CONFLICT,
        "Das Passwort ist schon gesetzt. Ändern geht nach dem Login oder auf dem Pi mit "
        "reifeos password.",
    )
    if await ctx.db.read(users_db.count) > 0:
        raise already
    hashed = await hash_password(ctx, body.password)
    user = await ctx.db.write(partial(users_db.add_first, hashed=hashed, ts=int(ctx.clock())))
    if user is None:
        raise already  # someone else was faster
    await ctx.events.emit(
        "password_set", "info", f"Passwort beim ersten Start gesetzt (von {client_of(request)})"
    )
    await _start_session(ctx, request, response, user)


NAME_MISSING = "Es gibt mehrere Benutzer: Bitte gib auch deinen Benutzernamen an."


@public_router.post(
    "/login",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Anmelden",
    responses={
        401: {"description": "Der Benutzername oder das Passwort ist falsch"},
        409: {"description": "Es ist noch kein Passwort gesetzt"},
        422: {"description": "Es gibt mehrere Benutzer, und der Benutzername fehlt"},
        429: {"description": "Zu viele falsche Passwörter, eine Weile warten"},
    },
)
async def login(body: LoginBody, request: Request, response: Response, ctx: Context) -> None:
    """Setzt das Sitzungs-Cookie. Den Benutzernamen (`name`) braucht es erst, wenn es mehr
    als einen Benutzer gibt. Nach fünf falschen Passwörtern in Folge muss die Adresse eine
    Minute warten, nach jedem weiteren doppelt so lange (höchstens 15 min)."""
    client = client_of(request)
    _check_throttle(ctx, client)
    name = (body.name or "").strip()

    def look_up(conn: sqlite3.Connection) -> tuple[int, User | None, str | None]:
        users = users_db.count(conn)
        if name:
            user = users_db.find(conn, name)
        else:
            user = users_db.all_users(conn)[0] if users == 1 else None
        return users, user, None if user is None else users_db.password_hash(conn, user.id)

    users, user, hashed = await ctx.db.read(look_up)
    if users == 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Es ist noch kein Passwort gesetzt: erst POST /api/auth/setup oder auf dem Pi "
            "reifeos password.",
        )
    if not name and user is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, NAME_MISSING)
    # an unknown name takes as long and gets the same answer as a wrong password
    correct = await _verify(ctx, hashed or passwords.UNUSABLE_HASH, body.password)
    if user is None or hashed is None or not correct:
        await _wrong_password(ctx, client, users_db.name_key(name) if user is None else user.id)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Der Benutzername oder das Passwort ist falsch."
            if name
            else "Das Passwort ist falsch.",
        )
    ctx.throttle.succeeded(client, user.id)
    if passwords.needs_rehash(hashed):
        stronger = await hash_password(ctx, body.password)
        await ctx.db.write(partial(users_db.rehash, user_id=user.id, old=hashed, new=stronger))
    await _start_session(ctx, request, response, user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Abmelden",
    responses=_NOT_LOGGED_IN,
)
async def logout(response: Response, session: CurrentSession, ctx: Context) -> None:
    await ctx.db.write(partial(auth_db.delete_session, token_hash=session.token_hash))
    ctx.logins_changed()
    _clear_cookie(response)


@router.put(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eigenes Passwort ändern",
    responses={
        **_NOT_LOGGED_IN,
        403: {"description": "Das bisherige Passwort ist falsch"},
        422: {"description": "Das neue Passwort erfüllt die Regeln nicht"},
        429: {"description": "Zu viele falsche Passwörter, eine Weile warten"},
    },
)
async def change_password(
    body: PasswordChange, request: Request, session: CurrentSession, ctx: Context
) -> None:
    """Alle anderen Browser dieses Benutzers werden dabei abgemeldet, dieser bleibt
    angemeldet."""
    client = client_of(request)
    _check_throttle(ctx, client)
    check_new_password(body.new_password)
    user = session.user
    hashed = await ctx.db.read(partial(users_db.password_hash, user_id=user.id))
    if hashed is None or not await _verify(ctx, hashed, body.current_password):
        await _wrong_password(ctx, client, user.id)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Das bisherige Passwort ist falsch.")
    ctx.throttle.succeeded(client, user.id)
    new = await hash_password(ctx, body.new_password)

    def store(conn: sqlite3.Connection) -> int:
        users_db.set_password(conn, user.id, new, ts=int(ctx.clock()))
        return auth_db.delete_sessions(conn, user.id, keep=session.token_hash)

    ended = await ctx.db.write(store)
    ctx.logins_changed()
    others = "" if ended == 0 else f", {ended} andere Sitzung(en) beendet"
    await ctx.events.emit(
        "password_set",
        "info",
        f"„{user.name}“ hat das eigene Passwort geändert (von {client}){others}",
    )
