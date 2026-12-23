# SPDX-License-Identifier: GPL-3.0-only
"""The passwords of the users and the tokens of their sessions (step 3.1).

A password is stored only as an Argon2id hash. The parameters are OWASP's minimum
for Argon2id (19 MiB memory, two passes, one thread): on the Pi Zero 2 W a hash takes
a fraction of a second and the memory is free again right after, which matters with
512 MB. The API computes hashes one at a time in a worker thread, so the event loop
keeps running and two logins never need the memory twice.

A session token is 32 random bytes in the cookie; the database only keeps its SHA-256.
"""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 8
MAX_LENGTH = 256

_HASHER = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)

UNUSABLE_HASH = (
    "$argon2id$v=19$m=19456,t=2,p=1$AAAAAAAAAAAAAAAAAAAAAA"
    "$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
)
"""Matches no password, but checking it takes as long as a real one: for a user name that
does not exist, so the time of the answer does not give that away."""


def problem(password: str) -> str | None:
    """What is wrong with a new password, in German, or ``None`` if it is fine."""
    if len(password) < MIN_LENGTH:
        return f"Das Passwort braucht mindestens {MIN_LENGTH} Zeichen."
    if len(password) > MAX_LENGTH:
        return f"Das Passwort darf höchstens {MAX_LENGTH} Zeichen haben."
    if not password.strip():
        return "Das Passwort darf nicht nur aus Leerzeichen bestehen."
    return None


def hash_password(password: str) -> str:
    """The Argon2id hash of ``password`` with a new random salt (takes a moment)."""
    return _HASHER.hash(password)


def verify(hashed: str, password: str) -> bool:
    """Whether ``password`` matches ``hashed`` (takes a moment). A damaged hash matches
    nothing."""
    try:
        return _HASHER.verify(hashed, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    """The hash was made with other parameters than :func:`hash_password` uses today."""
    return _HASHER.check_needs_rehash(hashed)


def new_token() -> str:
    """A new session token for the cookie."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """How a session token is stored: its SHA-256 as 64 hex digits."""
    return hashlib.sha256(token.encode()).hexdigest()
