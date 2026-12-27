from dataclasses import replace

import pytest

from morning_read.discovery.history import Event, replay

POST = Event(1, "Oak", "P7", "Desk", "Engineer", "Remote", ())
DISMISSED = replace(POST, quote="Onsite", blockers=("office",), dismissed=True)


def test_redirect_and_mirror_keep_the_dismissal_until_the_blocker_clears() -> None:
    move = replace(
        DISMISSED,
        day=2,
        dismissed=False,
        board="Mirror",
        post_id="P8",
        redirected_from="P7",
        quote="Onsite. Footer edited.",
    )
    change = replace(POST, day=3, post_id="P8")
    rows = replay([change, DISMISSED, move, replace(change, board="Copy")])
    assert [row.action for row in rows] == ["dismissed", "repeat", "changed", "repeat"]
    assert [row.visible for row in rows] == [False, False, True, False]
    assert rows[2].previous == DISMISSED
    assert rows[2].event.quote == "Remote"
    assert "office" in rows[2].reason
    assert all(row.confidence == "confirmed" and row.reason for row in rows)


def test_no_merges_on_title_alone_or_without_a_canonical_post() -> None:
    rows = replay(
        [
            replace(POST, dismissed=True),
            replace(POST, board="Copy"),
            replace(POST, post_id="P8"),
            replace(POST, employer="Pine"),
            replace(POST, post_id=None),
            replace(POST, post_id=None),
        ]
    )
    assert [row.action for row in rows] == ["dismissed", "repeat", "new", "new", "new", "new"]
    assert all(row.visible and row.previous is None for row in rows[2:])
    assert all(row.confidence == "uncertain" for row in rows[-2:])


def test_a_gap_or_outage_is_never_evidence_of_a_reopening() -> None:
    dismissal = replace(POST, dismissed=True)
    outage = replace(POST, day=2, status="outage", quote="Feed down", blockers=None)
    closure = replace(POST, day=9, status="closed", quote="Applications closed")
    reopen = replace(POST, day=11, status="reopened", quote="Applications reopened")
    prefix = [dismissal, outage, replace(POST, day=8)]
    rows = replay(
        [*prefix, closure, replace(outage, day=10), reopen, replace(reopen, board="Copy")]
    )
    assert rows[:3] == replay(prefix)
    assert [row.action for row in rows] == [
        "dismissed",
        "outage",
        "repeat",
        "closed",
        "outage",
        "reopened",
        "repeat",
    ]
    assert rows[2].previous == dismissal
    assert rows[5].previous == closure
    assert [row.event for row in rows if row.visible] == [reopen]


def test_a_late_mirror_cannot_reopen_the_same_post_twice() -> None:
    notice = replace(POST, day=2, status="reopened", quote="Applications reopened")
    rows = replay(
        [
            replace(POST, dismissed=True),
            notice,
            replace(notice, board="Mirror", day=3),
            replace(POST, day=4, status="closed", quote="Applications closed"),
            replace(POST, day=5),
            replace(notice, day=6),
        ]
    )
    assert [row.event.day for row in rows if row.visible] == [2, 6]
    assert rows[4].action == "closed"


@pytest.mark.parametrize("status", ["open", "reopened"])
def test_recheck_every_constraint_including_new_and_unknown_blockers(status: str) -> None:
    blocked = replace(POST, day=2, status=status, quote="Night shift", blockers=("hours",))
    unknown = replace(POST, day=3, quote="Hours pending", blockers=None)
    rows = replay([DISMISSED, blocked, unknown, replace(POST, day=4)])
    assert [row.action for row in rows[1:3]] == ["blocked", "unknown"]
    assert "hours" in rows[1].reason
    assert [row.event.day for row in rows if row.visible] == [4]


def test_dismissed_eligible_job_cannot_return_from_an_unrelated_edit() -> None:
    rows = replay(
        [
            replace(POST, dismissed=True),
            replace(DISMISSED, day=2, dismissed=False),
            replace(POST, day=3, title="Another title"),
        ]
    )
    assert rows[-1].action == "repeat"
    assert not any(row.visible for row in rows)


def test_no_retroactive_linking_after_a_move() -> None:
    move = replace(POST, day=3, redirected_from="P7", post_id="P8")
    assert replay([DISMISSED, move])[1].visible
    with pytest.raises(ValueError):
        replay([DISMISSED, replace(POST, day=2, post_id="P8"), move])


@pytest.mark.parametrize(
    "bad",
    [
        replace(POST, day=0),
        replace(POST, employer=" "),
        replace(POST, quote=""),
        replace(POST, blockers=("",)),
        replace(POST, status="outage", dismissed=True),
        replace(POST, post_id=None, redirected_from="P7"),
    ],
)
def test_invalid_records_fail_closed(bad: Event) -> None:
    with pytest.raises(ValueError):
        replay([bad])
