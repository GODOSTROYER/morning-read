"""Year-round overlap for fixed Monday-Friday hours. Overnight shifts are unsupported."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class ScheduleResult:
    status: Literal["pass", "fail", "unknown"]
    min_minutes: int | None
    max_minutes: int | None
    first_conflict: str | None
    explanation: str
    conflict_weekdays: int | None = None
    checked_weekdays: int | None = None


def _unknown(question: str) -> ScheduleResult:
    return ScheduleResult("unknown", None, None, None, question)


def _zone(name: str) -> ZoneInfo:
    if (
        not isinstance(name, str)
        or len(name) > 128
        or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", name)
    ):
        raise ValueError("Use an IANA time zone name")
    try:
        return ZoneInfo(name)
    except (OSError, ZoneInfoNotFoundError) as exc:
        raise ValueError("Unknown time zone") from exc


def _clock(value: str) -> time:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        raise ValueError("Hours must use 24-hour HH:MM format")
    return time.fromisoformat(value)


def _check_order(start: time | None, end: time | None) -> None:
    if start is not None and end is not None and start >= end:
        raise ValueError("Start must precede end. Overnight shifts are unsupported.")


class _ClockChange(Exception):
    """A local shift boundary has no unique UTC equivalent."""


@dataclass(frozen=True)
class _Window:
    zone: ZoneInfo
    start: time
    end: time

    def _instant(self, day: date, clock: time) -> datetime:
        local = datetime.combine(day, clock, self.zone)
        instant = local.astimezone(UTC)
        # ZoneInfo accepts skipped and repeated wall times. The two folds then differ.
        alternative = local.replace(fold=1).astimezone(UTC)
        if instant != alternative:
            change = "skipped" if instant > alternative else "repeated"
            raise _ClockChange(
                f"{clock:%H:%M} is {change} on {day} in {self.zone}. Which hours apply that day?"
            )
        return instant

    def utc(self, day: date) -> tuple[datetime, datetime]:
        return self._instant(day, self.start), self._instant(day, self.end)


def _overlap(day: date, team: _Window, user: _Window) -> int:
    start, end = team.utc(day)
    # A shift can cover parts of several local dates, including an adjacent year.
    local_day = start.astimezone(user.zone).date()
    last = (end - datetime.resolution).astimezone(user.zone).date()
    shared = timedelta()
    while local_day <= last:
        if local_day.weekday() < 5:
            user_start, user_end = user.utc(local_day)
            shared += max(timedelta(), min(end, user_end) - max(start, user_start))
        local_day += timedelta(days=1)
    return shared // timedelta(minutes=1)


def check_schedule(
    year: int,
    user_zone: str,
    user_start: str,
    user_end: str,
    team_zone: str | None,
    team_start: str | None,
    team_end: str | None,
    required_minutes: int | None,
) -> ScheduleResult:
    """Check every team weekday in the year, using team-local dates for conflicts."""
    if type(year) is not int or not 2 <= year <= 9998:
        raise ValueError("Year must allow adjacent calendar years for time zone conversion")
    user = _Window(_zone(user_zone), _clock(user_start), _clock(user_end))
    _check_order(user.start, user.end)
    zone = _zone(team_zone) if team_zone is not None else None
    start = _clock(team_start) if team_start is not None else None
    end = _clock(team_end) if team_end is not None else None
    _check_order(start, end)
    if required_minutes is not None and (
        type(required_minutes) is not int or not 0 <= required_minutes <= 1440
    ):
        raise ValueError("Required overlap must be a whole number of minutes from 0 to 1440")
    if zone is None:
        return _unknown("Which time zone does the team use?")
    if start is None:
        return _unknown("When does the team start work?")
    if end is None:
        return _unknown("When does the team end work?")
    if required_minutes is None:
        return _unknown("How many minutes of overlap does the team require each weekday?")
    return _check_weekdays(year, user, _Window(zone, start, end), required_minutes)


def _check_weekdays(
    year: int, user: _Window, team: _Window, required_minutes: int
) -> ScheduleResult:
    day = date(year, 1, 1)
    minutes = []
    conflicts = []
    while day.year == year:
        if day.weekday() < 5:
            try:
                shared = _overlap(day, team, user)
            except _ClockChange as exc:
                return _unknown(str(exc))
            minutes.append(shared)
            if shared < required_minutes:
                conflicts.append(day)
        day += timedelta(days=1)

    low, high = min(minutes), max(minutes)
    span = str(low) if low == high else f"{low} to {high}"
    summary = f"Weekday overlap in {year} is {span} minutes. The team requires {required_minutes} minutes."
    count, total = len(conflicts), len(minutes)
    if conflicts:
        first = conflicts[0].isoformat()
        summary += (
            f" Overlap falls short on {count} of {total} weekdays, first on {first} ({team.zone})."
        )
        return ScheduleResult("fail", low, high, first, summary, count, total)
    summary += f" All {total} weekdays meet that requirement."
    return ScheduleResult("pass", low, high, None, summary, 0, total)
