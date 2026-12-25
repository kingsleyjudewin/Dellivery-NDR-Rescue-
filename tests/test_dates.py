import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.agent.dates import IST, Resolution, fit_date, resolve_date

FIXTURES = Path(__file__).parent / "data/fixtures/date_cases.jsonl"
CASES = [json.loads(line) for line in FIXTURES.read_text().splitlines()]


def at(day: str, hour: int = 8, minute: int = 0) -> datetime:
    return datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=IST)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_fixture(case):
    got = resolve_date(case["day"], case["slot"], datetime.fromisoformat(case["now"]), case["day_of_month"])
    want = case["expect"]
    if want is None:
        assert got is None
    else:
        assert got == Resolution(date.fromisoformat(want["date"]), want["slot"], want["reason"])


# The table in 06: for each weekday, the date given for tomorrow, the day after, and in 3 days.
# "*" marks an offer. 28 December 2026 is a Monday.
TABLE = {
    "Mon": ("Tue", "Wed", "Thu"),
    "Tue": ("Wed", "Thu", "Fri"),
    "Wed": ("Thu", "Fri", "Sat"),
    "Thu": ("Fri", "Sat", "Sat*"),
    "Fri": ("Sat", "Mon*", "Mon"),
    "Sat": ("Mon*", "Mon", "Tue"),
    "Sun": ("Mon", "Tue", "Wed"),
}


@pytest.mark.parametrize("offset, today", list(enumerate(TABLE)))
def test_every_weekday_against_the_table(offset, today):
    now = at("2026-12-28") + timedelta(days=offset)
    assert now.strftime("%a") == today
    for day, cell in zip(("tomorrow", "day_after_tomorrow", "in_3_days"), TABLE[today]):
        got = resolve_date(day, "evening", now)
        assert got.date.strftime("%a") + ("*" if got.reason != "ok" else "") == cell, day
        assert 0 < (got.date - now.date()).days <= 3


@pytest.mark.parametrize("name, expected", [
    ("mon", "2026-12-28"), ("tue", "2026-12-29"), ("wed", "2026-12-30"), ("thu", "2026-12-31"),
])
def test_weekday_names_inside_the_window(name, expected):
    assert resolve_date(name, "morning", at("2026-12-28")) == Resolution(date.fromisoformat(expected), "morning", "ok")


@pytest.mark.parametrize("name, reason", [("fri", "window"), ("sat", "window"), ("sun", "window")])
def test_weekday_names_outside_the_window_offer_the_last_day(name, reason):
    assert resolve_date(name, "morning", at("2026-12-28")) == Resolution(date(2026, 12, 31), "morning", reason)


def test_a_date_that_was_valid_is_rechecked_after_midnight():
    chosen = resolve_date("today", "evening", at("2026-12-28", 15, 59))
    assert chosen.reason == "ok"
    later = fit_date(chosen.date, chosen.slot, at("2026-12-29", 0, 1))
    assert later == Resolution(date(2026, 12, 29), "morning", "slot_passed")


def test_no_slot_yet_keeps_today_while_any_slot_is_open():
    assert resolve_date("today", "none", at("2026-12-28", 13)) == Resolution(date(2026, 12, 28), "none", "ok")
    assert resolve_date("today", "none", at("2026-12-28", 17)) == Resolution(date(2026, 12, 29), "none", "slot_passed")


def test_missing_day_and_naive_clock():
    assert resolve_date("none", "morning", at("2026-12-28")) is None
    with pytest.raises(ValueError):
        resolve_date("today", "morning", datetime(2026, 12, 28, 8))


def test_every_hour_for_two_weeks_gives_an_allowed_date():
    start = datetime(2026, 12, 28, tzinfo=timezone.utc)
    days = ("today", "tomorrow", "day_after_tomorrow", "in_3_days", "later", "mon", "sat", "sun")
    for hour in range(24 * 14):
        now = start + timedelta(hours=hour)
        local = now.astimezone(IST)
        for day in days:
            for slot in ("morning", "afternoon", "evening", "any"):
                got = resolve_date(day, slot, now)
                assert got.date.weekday() != 6 and 0 <= (got.date - local.date()).days <= 3
                if got.date == local.date():
                    assert local.hour < {"morning": 9, "afternoon": 12, "evening": 16}[got.slot]
