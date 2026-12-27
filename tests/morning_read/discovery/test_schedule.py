"""Acceptance cases for fixed weekday schedules. Dates refer to the team's calendar."""

import pytest

from morning_read.discovery.schedule import check_schedule


def test_half_hour_offset_and_exact_winter_threshold() -> None:
    result = check_schedule(
        2025, "Asia/Kolkata", "09:00", "17:00", "Europe/London", "09:00", "17:00", 150
    )
    assert result.status == "pass"
    assert (result.min_minutes, result.max_minutes) == (150, 210)
    assert result.first_conflict is None
    assert result.explanation


def test_short_gap_between_us_and_uk_clock_changes_breaks_year_round_fit() -> None:
    result = check_schedule(
        2025, "America/New_York", "09:00", "17:00", "Europe/London", "14:00", "22:00", 480
    )
    assert result.status == "fail"
    assert (result.min_minutes, result.max_minutes) == (420, 480)
    assert result.first_conflict == "2025-03-10"
    assert result.first_conflict in result.explanation


def test_team_friday_falls_on_candidate_saturday_across_date_line() -> None:
    result = check_schedule(
        2025, "Pacific/Kiritimati", "09:00", "17:00", "Pacific/Honolulu", "09:00", "17:00", 60
    )
    assert result.status == "fail"
    assert (result.min_minutes, result.max_minutes) == (0, 480)
    assert result.first_conflict == "2025-01-03"


@pytest.mark.parametrize("required, expected", [(0, "pass"), (1, "fail")])
def test_touching_windows_share_zero_minutes(required: int, expected: str) -> None:
    result = check_schedule(2024, "UTC", "08:00", "12:00", "UTC", "12:00", "16:00", required)
    assert result.status == expected
    assert (result.min_minutes, result.max_minutes) == (0, 0)


@pytest.mark.parametrize(
    "zone, start, end, required",
    [
        (None, "09:00", "17:00", 60),
        ("UTC", None, "17:00", 60),
        ("UTC", "09:00", None, 60),
        ("UTC", "09:00", "17:00", None),
    ],
)
def test_missing_job_details_are_unknown(
    zone: str | None, start: str | None, end: str | None, required: int | None
) -> None:
    result = check_schedule(2025, "UTC", "09:00", "17:00", zone, start, end, required)
    assert result.status == "unknown"
    assert result.min_minutes is result.max_minutes is result.first_conflict is None
    assert result.explanation


@pytest.mark.parametrize(
    "zone, start, end",
    [
        ("Invalid/Zone", "09:00", "17:00"),
        ("UTC", "9:00", "17:00"),
        ("UTC", "09:60", "17:00"),
        ("UTC", "09:00", "24:00"),
        ("UTC", "09:00", "09:00"),
        ("UTC", "22:00", "06:00"),
    ],
)
def test_invalid_inputs_are_rejected_even_when_details_are_missing(
    zone: str, start: str, end: str
) -> None:
    with pytest.raises(ValueError):
        check_schedule(2025, zone, start, end, None, None, None, None)
    with pytest.raises(ValueError):
        check_schedule(2025, "UTC", "09:00", "17:00", zone, start, end, None)


def test_rejects_incomplete_malformed_window_and_negative_requirement() -> None:
    with pytest.raises(ValueError):
        check_schedule(2025, "UTC", "09:00", "17:00", None, None, "27:30", None)
    with pytest.raises(ValueError):
        check_schedule(2025, "UTC", "09:00", "17:00", "UTC", "09:00", "17:00", -1)
