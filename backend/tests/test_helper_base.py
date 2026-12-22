# SPDX-License-Identifier: GPL-3.0-only
"""Running system programs from the helper (step 3.5)."""

import pytest

from reifeos.helper.base import ENVIRONMENT, MissingProgramError, run_program


def test_programs_run_with_utf8_and_english_messages() -> None:
    # With LC_ALL=C, nmcli wrote a WLAN named "🏡🍺" as "??"
    assert ENVIRONMENT["LC_ALL"] == "C.UTF-8"
    done = run_program(["sh", "-c", 'printf "%s|" "$LC_ALL"; printf "\\360\\237\\217\\241 WLAN"'])
    assert done.ok
    assert done.stdout == "C.UTF-8|🏡 WLAN"


def test_broken_text_does_not_break_the_answer() -> None:
    done = run_program(["sh", "-c", 'printf "Netz \\377"'])
    assert done.stdout == "Netz \ufffd"


def test_a_missing_program() -> None:
    with pytest.raises(MissingProgramError, match="fehlt"):
        run_program(["reifeos-gibt-es-nicht"])
