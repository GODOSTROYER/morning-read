"""Invented eligibility changes for a single five-day week."""

import pytest

from morning_read.discovery.priority import Correction, Lead, compare_reviews


def test_shared_people_change_priority_after_each_review() -> None:
    pair = (Lead("p", 1), Lead("q", 3))
    repeated = (*(Lead("p", day) for day in range(1, 6)), Lead("q", 4))
    edits = (
        Correction("a", (), pair),
        Correction("b", (), repeated),
        Correction("c", (), (Lead("r", 3),)),
    )
    outcomes = dict.fromkeys(("a", "b", "c"), True)
    runs = compare_reviews((), edits, outcomes, budget=2, seed=7)
    priority, frequency, random = runs
    assert [run.method for run in runs] == ["priority", "frequency", "random"]
    assert all(len({step.key for step in run.steps}) == 2 for run in runs)
    assert [step.key for step in priority.steps] == ["a", "c"]
    assert priority.gained == ("p", "q", "r")
    assert [step.key for step in frequency.steps] == ["b", "a"]
    assert frequency.steps[0].frequency == 6
    assert frequency.steps[1].possible_gained == ()
    assert frequency.gained == ("p", "q")
    assert [step.key for step in random.steps] == ["c", "a"]
    assert runs == compare_reviews((), reversed(edits), outcomes, budget=2, seed=7)


def test_rejected_proposal_costs_a_review_without_changing_the_week() -> None:
    edits = (
        Correction("a", (Lead("old", 5),), (Lead("p", 1), Lead("q", 2))),
        Correction("b", (), (Lead("p", 3),)),
    )
    priority, *_ = compare_reviews((), edits, {"a": False, "b": True}, budget=2, seed=1)
    first, second = priority.steps
    assert first.key == "a" and not first.confirmed
    assert first.possible_gained == ("p", "q")
    assert first.possible_lost == ("old",)
    assert second.confirmed and second.possible_gained == ("p",)
    assert priority.gained == ("p",)
    assert priority.lost == ()


def test_count_first_and_last_across_the_week_against_the_original_state() -> None:
    fixed = (Lead("fixed", 5),)
    shared = Lead("shared", 1)
    before = (shared, Lead("gone", 5), Lead("gone", 2), Lead("fixed", 1))
    edits = (
        Correction("a", before, (Lead("new", 1), Lead("new", 5))),
        Correction("b", (shared,), (Lead("gone", 1),)),
    )
    runs = compare_reviews(fixed, edits, {"a": True, "b": True}, budget=10, seed=0)
    first, last = runs[0].steps
    assert first.possible_lost == ("gone",)
    assert last.possible_gained == ("gone",)
    assert last.possible_lost == ("shared",)
    for run in runs:
        assert len(run.steps) == 2
        assert run.gained == ("new",)
        assert run.lost == ("shared",)


def test_equal_gains_prefer_fewer_losses_and_frequency_deduplicates() -> None:
    lead = Lead("p", 1)
    same = Lead("same", 3)
    edits = (
        Correction("a", (Lead("q", 4),), (lead,)),
        Correction("b", (same,), (same, lead, lead)),
    )
    priority, frequency, _ = compare_reviews((), edits, {"a": True, "b": True}, budget=1, seed=1)
    assert priority.steps[0].key == "b"
    assert priority.steps[0].frequency == 1
    assert frequency.steps[0].key == "a"
    assert frequency.lost == ("q",)


def test_empty_or_zero_budget_produces_no_change() -> None:
    empty = compare_reviews((), (), {}, budget=2, seed=7)
    assert empty == compare_reviews((), [Correction("a", (), ())], {"a": True}, budget=0, seed=7)
    assert len(empty) == 3
    assert all(not run.steps and not run.gained and not run.lost for run in empty)


def test_unselected_outcomes_are_never_read() -> None:
    from collections import UserDict

    class Outcomes(UserDict[str, bool]):
        def __getitem__(self, key: str) -> bool:
            assert key == "a"
            return super().__getitem__(key)

    edits = (Correction("a", (), (Lead("p", 2),)), Correction("b", (), ()))
    runs = compare_reviews((), edits, Outcomes(a=True, b=False), budget=1, seed=0)
    assert all(run.steps[0].key == "a" for run in runs)


def test_invalid_week_or_review_inputs_are_rejected() -> None:
    for day in (0, 6, True):
        with pytest.raises(ValueError):
            Lead("p", day)
    with pytest.raises(ValueError):
        Lead(" ", 3)
    with pytest.raises(ValueError):
        Correction(" ", (), ())
    edit = Correction("a", (), ())
    with pytest.raises(ValueError):
        compare_reviews((), [edit, edit], {"a": True}, budget=1, seed=0)
    for outcomes in ({}, {"x": False, "a": True}, {"a": 1}):
        with pytest.raises(ValueError):
            compare_reviews((), [edit], outcomes, budget=1, seed=0)
    for budget in (-1, True, 1.5):
        with pytest.raises(ValueError):
            compare_reviews((), [edit], {"a": True}, budget=budget, seed=0)
