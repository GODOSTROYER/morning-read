"""Adversarial paired weeks using only invented openings."""

from dataclasses import replace

import pytest

from morning_read.discovery.supply import Opening, SupplyReplay, replay_supply


def test_later_captures_cannot_rewrite_sealed_rows_even_in_reverse_order() -> None:
    first = Opening("a", "old", 3, 2, 1, frozenset({"p"}), True)
    backdated = Opening("b", "new", 4, -2, 9, frozenset({"p", "q"}), True)
    edited = replace(first, first_seen=5, eligible=frozenset({"q"}), score=10)
    before = replay_supply(("q", "p"), ("old",), ("new",), (first,))
    after = replay_supply(("q", "p"), ("old",), ("new",), (edited, backdated, first))

    assert after.rows[:6] == before.rows[:6]
    assert [row.expanded for row in after.rows[6:]] == [backdated, backdated, None, None]
    assert after.rescued == 2


def test_rejected_batch_is_retryable_and_ties_ignore_capture_order() -> None:
    first = Opening("a", "beta", 1, 1, 1, frozenset({"q"}), True)
    second = Opening("b", "alpha", 2, 2, 1, frozenset({"p"}), True)
    people, original, added = ("q", "p"), ("old",), ("beta", "alpha")
    week = SupplyReplay(people, original, added)
    with pytest.raises(ValueError):
        week.seal(1, (first, replace(second, first_seen=1)))
    assert week.seal(1, (first,))[0].expanded == first
    assert week.seal(2, (second,))[1].expanded == second
    for day in range(3, 6):
        week.seal(day, ())
    report = week.report()
    assert report == replay_supply(people, original, added, (second, first))
    assert (report.top_person, report.top_employer) == ("p", "alpha")


def test_conflicting_recaptures_are_rejected_even_after_the_first_day() -> None:
    week = SupplyReplay(("p",), ("old",), ("new",))
    first = Opening("a", "new", 1, 1, 1, frozenset({"p"}), True)
    week.seal(1, (first,))
    repeat = replace(first, first_seen=2)
    with pytest.raises(ValueError):
        week.seal(2, (repeat, replace(repeat, active=False)))
    assert week.seal(2, (repeat,))[0].expanded is None


def test_changing_the_original_employer_changes_only_the_baseline_pool() -> None:
    narrow = Opening("shared", "one", 1, 1, 1, frozenset({"p"}), True)
    broad = Opening("shared", "two", 1, 1, 2, frozenset({"p", "q"}), True)
    jobs = (narrow, broad)
    a = replay_supply(("p", "q"), ("one",), ("two",), jobs)
    b = replay_supply(("p", "q"), ("two",), ("one",), jobs)

    for left, right in zip(a.rows, b.rows, strict=True):
        assert left.expanded == right.expanded
    assert [row.original for row in a.rows[:2]] == [narrow, None]
    assert [row.original for row in b.rows[:2]] == [broad, broad]
    assert (a.rescued, a.displaced, a.employers) == (1, 1, ("two",))
    assert (b.rescued, b.displaced, b.employers) == (0, 0, ())
    with pytest.raises(ValueError):
        replay_supply(("p", "q"), ("one",), ("two",), (*jobs, replace(broad, employer="three")))


def test_stress_removals_allow_refills_and_remove_losses_alongside_rescues() -> None:
    people = ("s", "r", "q", "p")
    p, q, r = (frozenset({person}) for person in "pqr")
    jobs = (
        Opening("first", "alpha", 1, 1, 2, p, True),
        Opening("backup", "beta", 1, 1, 1, p, True),
        Opening("second", "alpha", 2, 2, 2, p | q, True),
        Opening("other", "beta", 2, 2, 1, q, True),
        Opening("third", "old", 3, 3, 1, p, True),
        Opening("closed", "alpha", 3, 3, 2, p, False),
        Opening("fourth", "old", 4, 4, 1, r, True),
        Opening("expired", "beta", 4, 4, 2, r, False),
    )
    week = replay_supply(people, ("old",), ("alpha", "beta"), jobs)
    assert [(row.day, row.person) for row in week.rows] == [
        (day, person) for day in range(1, 6) for person in people
    ]
    assert (week.rescued, week.lost, week.net) == (3, 2, 1)
    assert (week.unique_rescued, week.unique_lost) == (2, 2)
    assert (week.gained_people, week.lost_people) == (1, 1)
    assert (week.top_person, week.top_employer) == ("p", "alpha")

    remaining = tuple(replace(job, eligible=job.eligible - p) for job in jobs if job.eligible - p)
    without_p = replay_supply(people[:-1], ("old",), ("alpha", "beta"), remaining)
    other_jobs = tuple(job for job in jobs if job.employer != "alpha")
    without_alpha = replay_supply(people, ("old",), ("beta",), other_jobs)
    assert week.net_without_person == without_p.net == 0
    assert week.net_without_employer == without_alpha.net == 1
