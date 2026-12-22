# SPDX-License-Identifier: GPL-3.0-only
import pytest
from argon2 import PasswordHasher

from reifeos import passwords


@pytest.mark.parametrize(
    ("password", "problem"),
    [
        ("", "Das Passwort braucht mindestens 8 Zeichen."),
        ("1234567", "Das Passwort braucht mindestens 8 Zeichen."),
        ("x" * 257, "Das Passwort darf höchstens 256 Zeichen haben."),
        (" " * 8, "Das Passwort darf nicht nur aus Leerzeichen bestehen."),
        ("12345678", None),
        ("Pökel säge ✓", None),
        ("x" * 256, None),
    ],
)
def test_rules_for_a_new_password(password: str, problem: str | None) -> None:
    assert passwords.problem(password) == problem


def test_hash_and_verify() -> None:
    hashed = passwords.hash_password("Schinken123")
    assert hashed.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert hashed != passwords.hash_password("Schinken123")  # a new salt every time
    assert passwords.verify(hashed, "Schinken123")
    assert not passwords.verify(hashed, "schinken123")
    assert not passwords.verify("$argon2id$kaputt", "Schinken123")
    assert not passwords.verify("", "Schinken123")
    assert not passwords.needs_rehash(hashed)


def test_hashes_with_other_parameters_need_a_rehash() -> None:
    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("Schinken123")
    assert passwords.verify(weak, "Schinken123")
    assert passwords.needs_rehash(weak)


def test_tokens() -> None:
    token = passwords.new_token()
    assert len(token) >= 43
    assert token != passwords.new_token()
    digest = passwords.token_hash(token)
    assert len(digest) == 64
    assert digest == passwords.token_hash(token)
    assert token not in digest
