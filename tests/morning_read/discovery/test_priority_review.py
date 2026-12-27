"""Adversarial weekly coverage and hidden review outcomes on invented postings."""

from itertools import product

from morning_read.discovery.priority import Correction, Lead, compare_reviews


def test_only_revealed_answers_can_change_the_next_review() -> None:
    edits = (
        Correction("A", (Lead("X", 1),), (Lead("P", 2), Lead("Q", 2), Lead("R", 2))),
        Correction("B", (), (Lead("P", 4), Lead("Q", 3))),
        Correction("C", (), (Lead("X", 5), Lead("S", 5))),
    )
    for a, b, c in product((False, True), repeat=3):
        answers = {"A": a, "B": b, "C": c}
        runs = compare_reviews((), iter(edits), answers, budget=2, seed=7)
        priority, frequency, random = runs
        assert [step.key for step in priority.steps] == ["A", "C" if a else "B"]
        assert [step.key for step in frequency.steps] == ["A", "B"]
        assert [step.key for step in random.steps] == ["C", "A"]

        # Rebuild the whole week independently after each posting replacement.
        for run in runs:
            week = {edit.key: edit.before for edit in edits}
            served = {"X"}
            for step in run.steps:
                edit = next(item for item in edits if item.key == step.key)
                proposal = week | {step.key: edit.proposed}
                possible = {lead.person for leads in proposal.values() for lead in leads}
                assert step.frequency == (4 if step.key == "A" else 2)
                assert step.possible_gained == tuple(sorted(possible - served))
                assert step.possible_lost == tuple(sorted(served - possible))
                assert step.confirmed is answers[step.key]
                if step.confirmed:
                    week, served = proposal, possible
            assert run.gained == tuple(sorted(served - {"X"}))
            assert run.lost == tuple(sorted({"X"} - served))


def test_same_day_overlap_survives_until_both_postings_change() -> None:
    shared = Lead("shared", 1)
    edits = (
        Correction(
            "A",
            (shared, shared, Lead("fixed", 1), Lead("moving", 1)),
            (Lead("moving", 5),),
        ),
        Correction("B", (shared,), ()),
    )
    for a, b in product((False, True), repeat=2):
        fixed = iter([Lead("fixed", 5)])
        for run in compare_reviews(fixed, edits, {"A": a, "B": b}, budget=2, seed=1):
            first, second = run.steps
            assert {step.key: step.frequency for step in run.steps} == {"A": 4, "B": 1}
            assert first.possible_lost == ()
            assert second.possible_lost == (("shared",) if first.confirmed else ())
            assert run.lost == (("shared",) if a and b else ())
            assert run.gained == ()


def test_largest_immediate_gain_can_miss_the_best_pair() -> None:
    edits = (
        Correction("A", (), tuple(Lead(p, 1) for p in "PQRS")),
        Correction("B", (), tuple(Lead(p, day) for p in "PQT" for day in (2, 3))),
        Correction("C", (), tuple(Lead(p, day) for p in "RSU" for day in (4, 5))),
    )
    answers = {"A": True, "B": True, "C": True}
    priority, frequency, _ = compare_reviews((), edits, answers, budget=2, seed=7)
    assert [step.key for step in priority.steps] == ["A", "B"]
    assert priority.gained == tuple("PQRST")
    assert [step.key for step in frequency.steps] == ["B", "C"]
    assert frequency.gained == tuple("PQRSTU")
