"""The five weekday mornings and their pools."""

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from morning_read.mornings import KNOWN_BIAS, mornings, pools
from morning_read.schemas import Opening


def opening(name: str, published_at: str) -> Opening:
    return Opening(
        opening_id=f"invented:tools:{name}",
        ats="invented",
        board="tools",
        company="Invented Tools",
        title="Engineer",
        location_text="Pune",
        url="https://example.invalid/x",
        published_at=published_at,
        published_is_last=False,
        captured_at="2026-12-25",
        last_seen_live_at="2026-12-25",
        content_hash="sha256:" + "a" * 64,
        synthetic=True,
    )


@pytest.mark.parametrize("capture_date", ["2026-12-25", "2026-12-26", "2026-12-27"])
def test_a_friday_and_the_weekend_after_it_share_one_week(capture_date: str) -> None:
    week = tuple(f"2026-12-{day}" for day in (21, 22, 23, 24, 25))
    assert mornings(capture_date) == week


@given(st.dates(dt.date(2020, 1, 1), dt.date(2040, 1, 1)))
def test_always_five_weekdays_in_order_and_none_after_the_capture(day: dt.date) -> None:
    found = [dt.date.fromisoformat(text) for text in mornings(day.isoformat())]
    assert found == sorted(set(found)) and len(found) == 5
    assert all(morning.weekday() < 5 for morning in found)
    assert found[-1] <= day and (day - found[0]).days <= 7


def test_a_pool_holds_what_was_published_by_that_morning() -> None:
    rows = [opening("c", "2026-12-23"), opening("a", "2026-01-01"), opening("b", "2026-12-25")]
    a, b, c = (f"invented:tools:{name}" for name in "abc")
    assert pools(rows, "2026-12-25") == {1: (a,), 2: (a,), 3: (a, c), 4: (a, c), 5: (a, b, c)}


def test_the_printed_bias_says_that_days_are_utc() -> None:
    assert len(KNOWN_BIAS) == 4 and any("UTC" in line for line in KNOWN_BIAS)
