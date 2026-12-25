"""The five reconstructed mornings and what was open on each (docs/DATA.md section 4)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from typing import Final

from morning_read.schemas import Opening

KNOWN_BIAS: Final = (
    "Openings that closed before the capture are missing.",
    "Dates from Ashby are the last publish, not the first.",
    "This is a backlog being worked through, not a steady daily flow.",
    "Days are counted in UTC, so a job posted before 5:30 in the morning in India counts for "
    "the day before.",
)
"""To be printed wherever reconstructed mornings are shown."""


def mornings(capture_date: str) -> tuple[str, ...]:
    """The five weekdays ending on the capture date, first to last, as ISO dates."""
    day = dt.date.fromisoformat(capture_date)
    found: list[str] = []
    while len(found) < 5:
        if day.weekday() < 5:
            found.append(day.isoformat())
        day -= dt.timedelta(days=1)
    return tuple(reversed(found))


def pools(openings: Iterable[Opening], capture_date: str) -> dict[int, tuple[str, ...]]:
    """Morning number, 1 to 5, to the sorted ids of every opening published by that day."""
    dated = sorted((opening.opening_id, opening.published_at) for opening in openings)
    return {
        number: tuple(opening_id for opening_id, published in dated if published <= day)
        for number, day in enumerate(mornings(capture_date), start=1)
    }
