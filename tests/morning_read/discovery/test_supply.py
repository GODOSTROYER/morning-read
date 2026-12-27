from dataclasses import replace

import pytest

from morning_read.discovery.supply import Opening, SupplyReplay, replay_supply

PEOPLE = ("p", "q", "r")
SOURCES = (PEOPLE, ("old",), ("a", "b"))
NEW = Opening("one", "a", 1, 1, 4, frozenset({"p"}), True)


def test_all_mornings_are_paired_even_when_every_source_is_empty() -> None:
    report = replay_supply(*SOURCES, ())
    assert [(row.day, row.person) for row in report.rows] == [
        (day, person) for day in range(1, 6) for person in PEOPLE
    ]
    assert all(row.original is row.expanded is None for row in report.rows)
    assert report.net == report.net_without_person == report.net_without_employer == 0
    assert report.top_person is report.top_employer is None
    assert report.employers == ()


def test_backdated_job_cannot_change_a_sealed_choice_or_refresh_a_repeat() -> None:
    week = SupplyReplay(*SOURCES)
    wed = replace(NEW, first_seen=3, employer="old")
    thu = replace(NEW, first_seen=4, posted=-10, score=9)
    repeat = replace(thu, first_seen=5, eligible=frozenset({"r"}))
    week.seal(1, ())
    week.seal(2, ())
    sealed = week.seal(3, (wed,))
    with pytest.raises(ValueError):
        week.report()
    with pytest.raises(ValueError):
        week.seal(3, ())
    with pytest.raises(ValueError):
        week.seal(4, (wed,))
    assert week.seal(4, (thu, thu))[0].rescued
    assert all(row.expanded is None for row in week.seal(5, (repeat,)))
    with pytest.raises(ValueError):
        week.seal(6, ())
    report = week.report()
    assert report.rows[6:9] == sealed
    assert sealed[0].expanded == sealed[0].original == wed
    assert report == replay_supply(*SOURCES, (repeat, thu, wed))
    assert report.rows[:9] == replay_supply(*SOURCES, (wed,)).rows[:9]


def test_people_are_counted_once_and_morning_losses_can_cancel_weekly_gains() -> None:
    old = replace(NEW, employer="old", eligible=frozenset({"q", "r"}), score=1)
    inactive = replace(NEW, key="dead", active=False, eligible=frozenset({"q"}))
    jobs = (
        old,
        inactive,
        replace(NEW, eligible=frozenset({"p", "r"})),
        replace(NEW, first_seen=2, key="two", eligible=frozenset({"p", "q"})),
        replace(old, first_seen=3, key="three", eligible=frozenset({"r"})),
        replace(inactive, first_seen=3, key="gone", eligible=frozenset({"r"})),
    )
    report = replay_supply(*SOURCES, jobs)
    p, q, r = report.rows[:3]
    assert p.rescued and not p.displaced
    assert q.lost and q.displaced and q.expanded == inactive
    assert r.displaced and not r.lost and not r.rescued
    assert (report.rescued, report.lost, report.net, report.displaced) == (3, 2, 1, 3)
    assert (report.unique_rescued, report.unique_lost) == (2, 2)
    assert (report.gained_people, report.lost_people) == (1, 0)
    assert (report.top_person, report.net_without_person) == ("p", -1)
    assert report.employers == ("a",)
    loss = replay_supply(*SOURCES, (old, inactive))
    assert loss.lost_people == 1
    assert loss.top_employer is None
    assert loss.net_without_employer == -1


def test_removing_top_employer_reranks_and_preserves_alternative_rescues() -> None:
    backup = replace(NEW, employer="b")
    top = replace(NEW, eligible=frozenset({"p", "q"}))
    ineligible = replace(NEW, key="ignored", score=99, eligible=frozenset())
    jobs = (backup, top, ineligible)
    report = replay_supply(*SOURCES, jobs)
    assert report == replay_supply(*SOURCES, tuple(reversed(jobs)))
    assert report.rows[0].expanded == top
    assert (report.top_employer, report.top_person) == ("a", "p")
    assert (report.net, report.net_without_employer) == (2, 1)


@pytest.mark.parametrize(
    "job",
    [
        replace(NEW, key=" "),
        replace(NEW, employer="unknown"),
        replace(NEW, eligible=frozenset({"unknown"})),
        replace(NEW, first_seen=0),
        replace(NEW, first_seen=6),
        replace(NEW, first_seen=True),
        replace(NEW, posted=3),
    ],
)
def test_invalid_captures_are_rejected(job: Opening) -> None:
    with pytest.raises(ValueError):
        replay_supply(*SOURCES, (job,))


def test_sources_and_profiles_are_locked_and_conflicts_fail_atomically() -> None:
    with pytest.raises(ValueError):
        SupplyReplay(("p", "p"), ("old",), ("a",))
    with pytest.raises(ValueError):
        SupplyReplay(PEOPLE, ("old",), ("old",))
    week = SupplyReplay(*SOURCES)
    with pytest.raises(ValueError):
        week.seal(1, (NEW, replace(NEW, active=False)))
    assert week.seal(1, (NEW,))[0].rescued
