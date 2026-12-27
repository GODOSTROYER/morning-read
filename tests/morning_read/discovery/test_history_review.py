from dataclasses import replace

import pytest

from morning_read.discovery.history import Event, replay

ROLE = Event(1, "Elm", "A", "Direct", "Operator", "Remote days", ())
REJECTED = replace(ROLE, dismissed=True, quote="Onsite nights", blockers=("office", "hours"))
MISSING = replace(ROLE, quote="Requirements unavailable", blockers=None)


def test_incomplete_checks_preserve_the_original_blockers_and_evidence() -> None:
    mirror = replace(REJECTED, day=2, dismissed=False, board="Copy", quote="Onsite nights.")
    partial = replace(ROLE, day=3, quote="Remote nights", blockers=("hours",))
    outage = replace(MISSING, day=4, status="outage")
    clear = replace(ROLE, day=6)
    events = [REJECTED, mirror, partial, outage, replace(MISSING, day=5), clear]
    rows = replay(iter([*events, replace(clear, board="Copy")]))
    assert [row.action for row in rows] == [
        "dismissed",
        "repeat",
        "blocked",
        "outage",
        "unknown",
        "changed",
        "repeat",
    ]
    assert [row.event for row in rows if row.visible] == [clear]
    assert rows[5].previous == REJECTED


def test_recovering_missing_evidence_is_distinct_from_an_explicit_reopen() -> None:
    dismissal = replace(ROLE, dismissed=True)
    edit = replace(ROLE, day=3, title="Senior Operator", board="Mirror")
    reopened = replace(ROLE, day=4, status="reopened", quote="Applications resumed")
    rows = replay([dismissal, replace(MISSING, day=2), edit, reopened])
    assert rows[2].action == "repeat"
    assert rows[2].previous == dismissal
    assert rows[3].action == "reopened"
    assert [row.event for row in rows if row.visible] == [reopened]


@pytest.mark.parametrize("check", [MISSING, replace(REJECTED, dismissed=False)])
def test_closed_post_rejects_stale_mirror_and_unverified_fit(check: Event) -> None:
    closed = replace(MISSING, day=2, status="closed", quote="Applications closed")
    outage = replace(MISSING, day=3, status="outage")
    stale = replace(ROLE, day=4, board="Copy")
    reopened = replace(check, day=5, status="reopened")
    rows = replay([REJECTED, closed, outage, stale, reopened])
    assert rows[3].action == "closed"
    assert rows[4].action == ("unknown" if check.blockers is None else "blocked")
    assert not any(row.visible for row in rows)


def test_redirect_is_scoped_to_one_employer_and_one_opening() -> None:
    move = replace(REJECTED, day=2, board="Copy", post_id="B", redirected_from="A", dismissed=False)
    other = replace(ROLE, day=2, employer="Ash")
    sibling = replace(ROLE, day=2, post_id="C")
    anonymous = replace(ROLE, day=2, post_id=None)
    changed = replace(ROLE, day=3, post_id="B")
    old_copy = replace(ROLE, day=3, board="Copy")
    distinct = [other, replace(other, post_id="B"), sibling, anonymous]
    rows = replay([REJECTED, move, *distinct, changed, old_copy])
    assert [row.event for row in rows if row.visible] == [*distinct, changed]
    assert all(row.previous is None for row in rows[2:6])
    assert rows[-2].previous == REJECTED
    assert rows[-1].action == "repeat"


def test_dismiss_again_on_return_day_supersedes_earlier_blockers() -> None:
    clear = replace(ROLE, day=2)
    second = replace(clear, dismissed=True, board="Copy")
    rows = replay([clear, second, REJECTED, replace(MISSING, day=3), replace(ROLE, day=4)])
    assert [row.action for row in rows] == [
        "dismissed",
        "changed",
        "dismissed",
        "unknown",
        "repeat",
    ]
    assert rows[-1].previous == second
    assert [row.event for row in rows if row.visible] == [clear]


def test_delayed_reopening_notice_cannot_undo_a_second_dismissal() -> None:
    first = replace(ROLE, day=2, status="reopened", quote="Applications resumed")
    dismissed = replace(ROLE, day=3, dismissed=True)
    stale = replace(first, day=4, board="Mirror")
    closed = replace(ROLE, day=5, status="closed", quote="Applications closed")
    second = replace(first, day=6)
    rows = replay([REJECTED, first, dismissed, stale, closed, second])
    assert rows[3].action == "repeat"
    assert rows[3].previous == dismissed
    assert rows[-1].action == "reopened"
    assert rows[-1].previous == closed
    assert [row.event for row in rows if row.visible] == [first, second]
