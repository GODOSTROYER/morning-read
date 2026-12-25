"""The five reconstructed mornings and what was open on each (docs/DATA.md section 4).

Known bias, printed on the page: openings that closed before the capture are missing, Ashby
dates are the last publish, and this is a backlog worked through, not a steady daily flow.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

from morning_read.schemas import Opening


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
