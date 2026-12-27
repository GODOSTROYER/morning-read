"""The fairness row: how many people-versions with an added cue got other decisions."""

from __future__ import annotations

from collections.abc import Sequence
from functools import cache

import pytest

from evals import pipeline, run
from evals.card_prefs import card_events
from evals.pipeline import World
from evals.scored import OLD
from morning_read.schemas import PrefEvent
from morning_read.world import panel_from_events
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS


@cache
def world() -> World:
    return pipeline.invented_world(SETTINGS)


def read(person_id: str, **changes: object) -> Sequence[PrefEvent]:
    """What was read from this person's words, or from other words."""
    card = world().cards[person_id].model_copy(update=changes)
    return card_events(card, world().scene.corpus.dates[0])


def test_one_of_two_versions_changes_a_decision() -> None:
    w = world()
    base = pipeline.run_policy(w, OLD)
    busy = [p for p in w.ids("evaluate") if base.sent[w.scene.panel.index_of[p]].any()]
    same, other = busy[:2]
    wanted = "gtm" if w.cards[other].role_family != "gtm" else "software"
    variants = {"career_gap": {same: read(same), other: read(other, role_family=wanted)}}
    made = run.build(w, "evaluate", corpus_kind="public", variants=variants, draws=DRAWS)
    [found] = [r for r in made.metrics if r.id == "cues.decisions_changed"]
    assert (found.value, found.n, found.status) == (pytest.approx(1 / 2), 2, "ok")


def test_the_committed_variants_load_and_stand_for_their_people() -> None:
    """Read only: no policy is run on these people and nothing about them is scored."""
    variants = run.load_variants(SETTINGS)
    assert len(variants) == 4
    people = {frozenset(of_person) for of_person in variants.values()}
    assert [len(ids) for ids in people] == [20]  # the same 20 people for each cue: 80 versions
    for of_person in variants.values():
        for person_id, events in of_person.items():
            assert events and {event.person_id for event in events} == {person_id}
        assert len(panel_from_events(of_person, ["2026-12-25"]).person_ids) == 20
