# SPDX-License-Identifier: GPL-3.0-only
"""When an automatic backup is due (0.11.0)."""

import time
from collections.abc import Iterator

import pytest

from reifeos.backup_plan import Plan, next_occurrence, on_day


@pytest.fixture(autouse=True)
def berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def at(text: str) -> int:
    return int(time.mktime(time.strptime(text, "%Y-%m-%d %H:%M")))


def shown(moment: int | None) -> str:
    assert moment is not None
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(moment))


def test_days_are_days_of_the_calendar() -> None:
    assert shown(on_day(at("2026-12-25 14:00"), 7, "03:00")) == "2027-01-01 03:00"
    # summer time starts on 28 March 2027 at 2:00, that day has 23 hours
    assert shown(on_day(at("2027-03-27 04:00"), 1, "04:00")) == "2027-03-28 04:00"
    assert on_day(at("2027-03-27 04:00"), 1, "04:00") - at("2027-03-27 04:00") == 23 * 3600


def test_next_occurrence() -> None:
    assert shown(next_occurrence(at("2026-12-25 02:59"), "03:00")) == "2026-12-25 03:00"
    assert shown(next_occurrence(at("2026-12-25 03:00"), "03:00")) == "2026-12-26 03:00"


def test_the_first_backup_comes_at_the_next_occurrence() -> None:
    now = at("2026-12-25 14:00")
    plan = Plan().updated(7, "03:00", now)
    assert shown(plan.next_at) == "2026-12-26 03:00"
    assert not plan.due(now)
    assert plan.due(at("2026-12-26 03:00"))
    assert plan.updated(7, "03:00", now + 3600) == plan  # nothing changed


def test_a_good_backup_is_followed_after_the_days() -> None:
    plan = Plan().updated(3, "03:00", at("2026-12-25 14:00"))
    started = at("2026-12-26 03:00") + 12
    plan = plan.after(started, started + 60, ok=True)
    assert shown(plan.next_at) == "2026-12-29 03:00"
    assert plan.last_at == started
    # the Pi was off: made up for in the afternoon, the next one is at its time again
    late = at("2026-12-30 16:20")
    assert plan.due(late)
    assert shown(plan.after(late, late + 60, ok=True).next_at) == "2027-01-02 03:00"


def test_a_backup_over_midnight_counts_from_its_start() -> None:
    plan = Plan().updated(1, "23:55", at("2026-12-25 14:00"))
    started = at("2026-12-25 23:55")
    after = plan.after(started, at("2026-12-26 00:20"), ok=True)
    assert shown(after.next_at) == "2026-12-26 23:55"


def test_a_failed_backup_is_tried_again_the_next_day() -> None:
    plan = Plan(last_at=at("2026-12-19 03:00")).updated(7, "03:00", at("2026-12-25 14:00"))
    assert shown(plan.next_at) == "2026-12-26 03:00"
    started = at("2026-12-26 03:00")
    failed = plan.after(started, started + 60, ok=False)
    assert shown(failed.next_at) == "2026-12-27 03:00"
    assert failed.last_at == plan.last_at


def test_changed_settings_count_from_the_last_good_backup() -> None:
    now = at("2026-12-25 14:00")
    plan = Plan(days=7, at="03:00", last_at=at("2026-12-24 03:00"), next_at=at("2026-12-31 03:00"))
    assert plan.updated(7, "03:00", now) == plan
    assert shown(plan.updated(3, "03:00", now).next_at) == "2026-12-27 03:00"
    assert shown(plan.updated(7, "22:30", now).next_at) == "2026-12-31 22:30"
    # would have been due already: not at once, but at the next occurrence
    assert shown(plan.updated(1, "03:00", now).next_at) == "2026-12-26 03:00"


def test_switched_off() -> None:
    now = at("2026-12-25 14:00")
    plan = Plan(days=7, at="03:00", last_at=at("2026-12-24 03:00"), next_at=at("2026-12-31 03:00"))
    off = plan.updated(None, "03:00", now)
    assert off == Plan(last_at=plan.last_at)
    assert not off.due(now + 10**9)
    assert off.after(now, now, ok=True) == off  # while a backup was running
    assert off.updated(7, "03:00", now) == plan  # and on again


def test_a_plan_from_a_wrong_clock_is_made_again() -> None:
    wrong = at("2031-05-01 03:00")
    plan = Plan().updated(7, "03:00", wrong).after(wrong, wrong, ok=True)
    now = at("2026-12-25 14:00")
    assert shown(plan.updated(7, "03:00", now).next_at) == "2026-12-26 03:00"
