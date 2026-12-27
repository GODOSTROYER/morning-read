"""Independent calendar checks using known UTC endpoints and local weekday arithmetic."""

from calendar import Calendar
from datetime import date

import pytest

from morning_read.discovery.schedule import check_schedule


def _weekdays(year: int) -> list[date]:
    return [
        day
        for month in range(1, 13)
        for day in Calendar().itermonthdates(year, month)
        if day.month == month and day.isoweekday() <= 5
    ]


@pytest.mark.parametrize("required", [119, 120])
def test_london_team_one_minute_at_the_threshold(required: int) -> None:
    # New York ends at 17:59 UTC in winter and 16:59 in summer.
    # London starts at 15:00 UTC in winter and 14:00 in summer.
    days = _weekdays(2027)
    short = [
        day
        for day in days
        if date(2027, 3, 14) <= day < date(2027, 3, 28)
        or date(2027, 10, 31) <= day < date(2027, 11, 7)
    ]
    result = check_schedule(
        2027, "America/New_York", "09:00", "12:59", "Europe/London", "15:00", "20:00", required
    )
    assert (result.min_minutes, result.max_minutes) == (119, 179)
    assert result.checked_weekdays == len(days)
    assert result.status == ("fail" if required == 120 else "pass")
    assert result.conflict_weekdays == (len(short) if required == 120 else 0)
    assert result.first_conflict == (short[0].isoformat() if required == 120 else None)


@pytest.mark.parametrize(
    "year, zone, start, end, short_day, low",
    [
        (2025, "Pacific/Honolulu", "09:00", "11:00", 1, 50),
        (2026, "Asia/Kathmandu", "17:15", "19:15", 5, 40),
    ],
)
def test_team_shift_uses_two_local_dates_even_across_new_year(
    year: int, zone: str, start: str, end: str, short_day: int, low: int
) -> None:
    # Both UTC shifts run from 23:00 to 01:00 locally. The applicant can share
    # 40 minutes before midnight and 50 after it, except on local weekends.
    result = check_schedule(year, zone, "00:10", "23:40", "UTC", start, end, 90)
    days = _weekdays(year)
    short = [day for day in days if day.isoweekday() == short_day]
    assert result.status == "fail"
    assert (result.min_minutes, result.max_minutes) == (low, 90)
    assert result.first_conflict == short[0].isoformat()
    assert (result.conflict_weekdays, result.checked_weekdays) == (len(short), len(days))


def test_zero_requirement_does_not_fill_in_missing_team_hours() -> None:
    result = check_schedule(2027, "UTC", "09:00", "17:00", None, None, None, 0)
    assert result.status == "unknown"
    assert result.explanation
    assert result.first_conflict is result.min_minutes is result.max_minutes is None
    assert result.checked_weekdays is result.conflict_weekdays is None


@pytest.mark.parametrize("year", [2, 9998])
def test_supported_year_limits_and_maximum_requirement(year: int) -> None:
    result = check_schedule(year, "UTC", "00:00", "00:01", "UTC", "00:00", "23:59", 1440)
    days = _weekdays(year)
    assert result.status == "fail"
    assert (result.min_minutes, result.max_minutes) == (1, 1)
    assert result.first_conflict == days[0].isoformat()
    assert result.conflict_weekdays == result.checked_weekdays == len(days)
