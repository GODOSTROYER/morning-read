"""Invented schedules. All conflict dates use the team's working week."""

import pytest

from morning_read.discovery.schedule import ScheduleResult, check_schedule


def test_year_catches_the_two_gaps_missed_by_january_and_july() -> None:
    result = check_schedule(
        2027, "Europe/London", "15:00", "20:00", "America/New_York", "09:00", "13:00", 180
    )
    assert result.status == "fail"
    assert (result.min_minutes, result.max_minutes) == (120, 180)
    assert result.first_conflict == "2027-03-15"
    # March 15-26 and November 1-5.
    assert (result.conflict_weekdays, result.checked_weekdays) == (15, 261)
    assert "15 of 261" in result.explanation


@pytest.mark.parametrize(
    "end, low, conflicts", [("17:00", 150, 106), ("17:29", 179, 106), ("17:30", 180, 0)]
)
def test_extending_the_day_to_cover_london_in_winter(end: str, low: int, conflicts: int) -> None:
    result = check_schedule(
        2027, "Asia/Kolkata", "09:00", end, "Europe/London", "09:00", "17:00", 180
    )
    assert result.status == ("fail" if conflicts else "pass")
    assert result.first_conflict == ("2027-01-01" if conflicts else None)
    assert (result.min_minutes, result.max_minutes) == (low, low + 60)
    assert (result.conflict_weekdays, result.checked_weekdays) == (conflicts, 261)


def test_leap_year_and_date_line_use_each_local_calendar() -> None:
    result = check_schedule(
        2024, "Pacific/Honolulu", "09:00", "17:00", "Pacific/Kiritimati", "09:00", "17:00", 480
    )
    # Every team Monday, including New Year's Day, is Sunday in Honolulu.
    assert result.first_conflict == "2024-01-01"
    assert (result.conflict_weekdays, result.checked_weekdays) == (53, 262)
    assert (result.min_minutes, result.max_minutes) == (0, 480)


def _assert_unknown(result: ScheduleResult) -> None:
    assert result.status == "unknown"
    assert result.first_conflict is result.min_minutes is result.max_minutes is None
    assert result.conflict_weekdays is result.checked_weekdays is None


@pytest.mark.parametrize(
    "zone, start, end, required, missing",
    [
        (None, "09:00", "17:00", 30, "time zone"),
        ("UTC", None, "17:00", 30, "start"),
        ("UTC", "09:00", None, 30, "end"),
        ("UTC", "09:00", "17:00", None, "minutes"),
    ],
)
def test_ask_for_the_missing_detail(
    zone: str | None, start: str | None, end: str | None, required: int | None, missing: str
) -> None:
    result = check_schedule(2027, "UTC", "09:00", "17:00", zone, start, end, required)
    _assert_unknown(result)
    assert missing in result.explanation.lower()
    assert result.explanation.endswith("?")


@pytest.mark.parametrize("team_changes", [True, False])
@pytest.mark.parametrize(
    "start, end, day, problem",
    [("00:30", "10:00", "2027-04-30", "skipped"), ("19:00", "23:30", "2027-10-28", "repeated")],
)
def test_weekday_clock_change_at_either_shift_boundary_needs_clarification(
    team_changes: bool, start: str, end: str, day: str, problem: str
) -> None:
    cairo = ("Africa/Cairo", start, end)
    fixed = ("UTC", "00:00", "23:59")
    team, user = (cairo, fixed) if team_changes else (fixed, cairo)
    result = check_schedule(2027, *user, *team, 60)
    _assert_unknown(result)
    assert day in result.explanation
    assert "Africa/Cairo" in result.explanation
    assert problem in result.explanation.lower()


@pytest.mark.parametrize("zone", ["", "A" * 1000, "UTC\x00", "../UTC", [], {"zone": "UTC"}])
def test_reject_malformed_zone_before_looking_up_or_caching(zone: object) -> None:
    with pytest.raises(ValueError):
        check_schedule(2027, "UTC", "09:00", "17:00", zone, "09:00", "17:00", 60)


@pytest.mark.parametrize("minutes", [False, 1.0, 1441, []])
def test_bad_minutes_are_invalid_even_when_hours_are_missing(minutes: object) -> None:
    with pytest.raises(ValueError):
        check_schedule(2027, "UTC", "09:00", "17:00", "UTC", None, None, minutes)
