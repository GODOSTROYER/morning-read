"""The five reconstructed mornings and what was open on each (docs/DATA.md section 4)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from pathlib import Path
from typing import Final, Literal

from morning_read.schemas import IsoDate, Opening, OpeningId, Record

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


# --------------------------------------------------------------------------------------
# What a later refetch saw
# --------------------------------------------------------------------------------------

REFETCH_STATUS: Final = "refetch_status.jsonl"


class Sighting(Record):
    """One row of `data/refetch_status.jsonl`: an opening at the last refetch that could tell."""

    opening_id: OpeningId
    checked_at: IsoDate
    status: Literal["live", "missed", "gone", "changed"]
    """`missed` is absent from one complete poll, `gone` from two with no sight in between."""


def refetch_status(data_dir: Path) -> dict[str, str]:
    """Opening id to `live`, `missed`, `gone` or `changed`. An opening not in it is as captured.

    Here and not in `corpus`, because the web may not import a module that reaches the network.
    """
    path = data_dir / REFETCH_STATUS
    if not path.exists():
        return {}
    lines = path.read_text("utf-8").split("\n")
    seen = [Sighting.model_validate_json(line) for line in lines if line.strip()]
    return {row.opening_id: row.status for row in seen}
