"""Delivery dates and slots, in India time. "now" is always passed in; nothing here reads a clock.

Rules: docs/architecture/06_RECOVERY_RULES.md, "Dates".
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SLOT_STARTS = {"morning": 9, "afternoon": 12, "evening": 16}  # assumption A5
DAYS_AHEAD = 3
SUNDAY = 6
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_OFFSETS = {"today": 0, "tomorrow": 1, "day_after_tomorrow": 2, "in_3_days": 3, "later": DAYS_AHEAD + 1}


@dataclass(frozen=True)
class Resolution:
    date: date
    slot: str    # morning, afternoon, evening, or none when the customer has not said
    reason: str  # ok, sunday, window or slot_passed: why it differs from what was asked


def to_ist(now: datetime) -> datetime:
    if now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(IST)


def resolve_date(day: str, slot: str, now: datetime, day_of_month: int | None = None) -> Resolution | None:
    """None means there is no date to work with: ask which day."""
    wanted = wanted_date(day, now, day_of_month)
    return None if wanted is None else fit_date(wanted, slot, now)


def wanted_date(day: str, now: datetime, day_of_month: int | None = None) -> date | None:
    """The date the customer means, before checking that we can deliver then."""
    today = to_ist(now).date()
    if day in DAY_OFFSETS:
        return today + timedelta(days=DAY_OFFSETS[day])
    if day in WEEKDAYS:
        return today + timedelta(days=(WEEKDAYS.index(day) - today.weekday()) % 7)
    if day == "date" and day_of_month is not None and 1 <= day_of_month <= 31:
        return _next_day_of_month(today, day_of_month)
    return None


def _next_day_of_month(today: date, number: int) -> date | None:
    """This month if not yet past, otherwise next month. Never a past date."""
    next_month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    for first in (today.replace(day=1), next_month):
        if number <= monthrange(first.year, first.month)[1] and first.replace(day=number) >= today:
            return first.replace(day=number)
    return None


def fit_date(wanted: date, slot: str, now: datetime) -> Resolution:
    """Keep the wanted date and slot if allowed, else offer the closest allowed one.

    Also used to recheck a stored date just before writing it.
    """
    local = to_ist(now)
    today = local.date()
    slot = "morning" if slot == "any" else slot
    window = [today + timedelta(days=n) for n in range(DAYS_AHEAD + 1)]
    window = [day for day in window if day.weekday() != SUNDAY]
    open_today = [name for name, hour in SLOT_STARTS.items() if local.hour < hour]

    # A Sunday "today" is not a delivery day at all, so it takes the Sunday rule below.
    started = wanted == today and wanted in window and (not open_today or (slot != "none" and slot not in open_today))
    if wanted < today or started:
        return _next_open_slot(window, today, slot, open_today)
    if wanted in window:
        return Resolution(wanted, slot, "ok")
    later = [day for day in window if day > wanted]
    offered = later[0] if later else max(day for day in window if day < wanted)
    reason = "sunday" if wanted <= today + timedelta(days=DAYS_AHEAD) else "window"
    return Resolution(offered, slot, reason)


def _next_open_slot(window: list[date], today: date, slot: str, open_today: list[str]) -> Resolution:
    if today in window and open_today:
        return Resolution(today, "none" if slot == "none" else open_today[0], "slot_passed")
    first = next(day for day in window if day > today)
    return Resolution(first, "none" if slot == "none" else "morning", "slot_passed")
