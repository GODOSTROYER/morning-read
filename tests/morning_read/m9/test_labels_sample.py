"""The 240 slots: how mornings and pairs are drawn, their chances, and who grades them."""

from __future__ import annotations

from collections import Counter

import pytest
from hypothesis import given
from hypothesis import settings as limits
from hypothesis import strategies as st

from evals import labels_sample, pipeline
from evals.labels_sample import Draw, draw
from morning_read.config import load_settings
from morning_read.labels.packet import RATERS

from ._labels_world import panel

SENT, CHANGED = panel()


def distinct(drawn: Draw) -> dict[tuple[str, str], tuple[str, tuple[str, ...]]]:
    return {(s.person_id, s.opening_id): (s.primary, tuple(s.others)) for s in drawn.slots}


def test_240_slots_of_whole_mornings_and_changed_pairs() -> None:
    drawn = draw(SENT, CHANGED)
    h1 = [slot for slot in drawn.slots if slot.sample == "H1"]
    h2 = [slot for slot in drawn.slots if slot.sample == "H2"]
    assert len(drawn.slots) == 240 and 100 <= len(h1) <= 140
    assert len({slot.slot_id for slot in drawn.slots}) == 240

    # 120 divided by the mean number of sends in a non-empty morning, rounded down.
    mornings = Counter((person, morning) for person, morning, _ in SENT)
    assert len(drawn.mornings) == int(120 / (len(SENT) / len(mornings)))
    assert len({one.person_id for one in drawn.mornings}) == len(drawn.mornings)
    # Every job sent that morning is there, and nothing else.
    chosen = {(one.person_id, one.morning) for one in drawn.mornings}
    assert {(s.person_id, s.morning, s.opening_id) for s in h1} == {
        row for row in SENT if (row[0], row[1]) in chosen
    }
    assert {(s.person_id, s.opening_id) for s in h2} <= set(CHANGED)
    assert all(slot.morning is None for slot in h2)


def test_every_slot_has_its_chance_of_being_drawn() -> None:
    drawn = draw(SENT, CHANGED)
    days = Counter(person for person, _ in {(p, m) for p, m, _ in SENT})
    h2 = [slot for slot in drawn.slots if slot.sample == "H2"]
    for slot in drawn.slots:
        expected = (
            len(drawn.mornings) / len(days) / days[slot.person_id]
            if slot.sample == "H1"
            else len(h2) / len(CHANGED)
        )
        assert slot.inclusion_prob == pytest.approx(expected)


def test_the_stated_chances_are_the_real_ones() -> None:
    """Weighting by 1 / chance gives back the number of mornings and sends, on average."""
    sent, changed = panel(people=30, changed=60, seed=2)
    mornings = len({(p, m) for p, m, _ in sent})
    runs = [draw(sent, changed, seed) for seed in range(600)]
    weighted = [sum(1 / one.inclusion_prob for one in run.mornings) for run in runs]
    assert sum(weighted) / len(runs) == pytest.approx(mornings, rel=0.02)
    jobs = [sum(len(o.pairs) / o.inclusion_prob for o in run.mornings) for run in runs]
    assert sum(jobs) / len(runs) == pytest.approx(len(sent), rel=0.03)

    sent, changed = panel(seed=3)  # more changed pairs than slots, so H2 is a real draw
    drawn = Counter(
        (slot.person_id, slot.opening_id)
        for seed in range(300)
        for slot in draw(sent, changed, seed).slots
        if slot.sample == "H2"
    )
    assert set(drawn) == set(changed)
    share = sum(drawn.values()) / 300 / len(changed)
    assert all(abs(n / 300 - share) < 0.15 for n in drawn.values())


def test_one_primary_rater_each_and_60_pairs_for_all_three() -> None:
    drawn = draw(SENT, CHANGED)
    pairs = distinct(drawn)
    primary = Counter(rater for rater, _ in pairs.values())
    assert set(primary) == set(RATERS) and max(primary.values()) - min(primary.values()) <= 3
    assert sum(bool(others) for _, others in pairs.values()) == 60
    load = Counter(r for first, others in pairs.values() for r in (first, *others))
    assert all(110 <= n <= 122 for n in load.values())
    # A morning has one primary rater, and is shared whole or not at all where that is possible.
    for one in drawn.mornings:
        assert len({pairs[pair][0] for pair in one.pairs}) == 1
        assert len({pairs[pair][1] for pair in one.pairs}) == 1


def test_a_pair_in_both_samples_has_one_rater_and_fills_two_slots() -> None:
    changed = [(person, opening) for person, _, opening in SENT]
    drawn = draw(SENT, changed)
    slots = Counter((slot.person_id, slot.opening_id) for slot in drawn.slots)
    assert set(slots.values()) == {1, 2} and len(drawn.slots) == 240
    for pair in slots:
        given = {
            (s.primary, tuple(s.others)) for s in drawn.slots if (s.person_id, s.opening_id) == pair
        }
        assert len(given) == 1


def test_few_changes_are_all_taken_and_none_at_all_is_no_error() -> None:
    few = draw(SENT, CHANGED[:30])
    h2 = [slot for slot in few.slots if slot.sample == "H2"]
    assert len(h2) == 30 and {slot.inclusion_prob for slot in h2} == {1.0}
    assert len(few.slots) < 240
    assert draw([], []).slots == []
    assert {slot.sample for slot in draw([], CHANGED).slots} == {"H2"}


@limits(max_examples=40, deadline=None)
@given(st.integers(1, 40), st.integers(0, 80), st.integers(0, 10_000))
def test_any_panel_gives_a_sound_draw(people: int, changed: int, seed: int) -> None:
    sent, moved = panel(people, changed, seed)
    drawn = draw(sent, moved, seed)
    assert drawn == draw(reversed(sent), reversed(moved), seed)  # the order of rows is nothing
    assert len(drawn.slots) <= 240
    assert all(0 < slot.inclusion_prob <= 1 for slot in drawn.slots)
    assert sum(bool(others) for _, others in distinct(drawn).values()) <= 60


def test_the_sample_is_drawn_from_two_runs_of_an_invented_world() -> None:
    world = pipeline.invented_world(load_settings())
    lam = 0.5
    old = pipeline.run_policy(world, "base", lam=lam)
    new = pipeline.run_policy(world, "stretch-1y", lam=lam)
    found = pipeline.compare_runs(world, old, new, people="evaluate", draws=200)
    sample = labels_sample.from_runs(old, new, found, synthetic=True)
    assert sample.slots and sample.synthetic
    # Drawn again from the same runs, it is the same: a report can check what was asked.
    assert labels_sample.from_runs(old, new, found, synthetic=True) == sample
    people = set(world.ids("evaluate"))
    assert {slot.person_id for slot in sample.slots} <= people
    changed = {(change.person_id, change.opening_id) for change in found.changes}
    who = {person: n for n, person in enumerate(world.scene.panel.person_ids)}
    job = world.scene.corpus.index_of
    for slot in sample.slots:
        if slot.sample == "H2":
            assert (slot.person_id, slot.opening_id) in changed
        else:
            assert slot.morning is not None
            sent = old.sent[who[slot.person_id], slot.morning - 1]
            places = old.slates.openings[who[slot.person_id], slot.morning - 1]
            assert job[slot.opening_id] in places[sent].tolist()
    other = pipeline.run_policy(world, "stretch-1y", lam=0.4)
    with pytest.raises(ValueError, match="same threshold"):
        labels_sample.from_runs(old, other, found, synthetic=True)
