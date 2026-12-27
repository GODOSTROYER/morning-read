"""Each build gate of the report shown to fail: what it guards is broken, and only that."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import pytest

from evals import pipeline, run
from evals.pipeline import World
from evals.run import Contents
from evals.scored import NEW, OLD
from morning_read import engine
from morning_read.schemas import MetricRow
from morning_read.world import Scene
from tests.morning_read.m7a import _hand as hand
from tests.morning_read.m7a._hand import BASE, FORBIDDEN, SPARE, Place

BASE_JOBS, NEW_JOBS = 10, 13
"""Jobs sent by either rule before anything is planted."""


def build(world: World) -> Contents:
    return run.build(world, "evaluate", corpus_kind="public", draws=hand.DRAWS)


def row(made: Contents, name: str, source: str = "none") -> MetricRow:
    [found] = [r for r in made.metrics if (r.id, r.label_source) == (name, source)]
    return found


def planted(*places: int) -> tuple[Place, ...]:
    """A full morning for P0 on day 5, with jobs of an employer they excluded in these places."""
    jobs = [FORBIDDEN[n] if n in places else SPARE[n] for n in range(3)]
    return tuple(Place(0, 5, job, 0.25) for job in jobs)


def breaks(made: Contents) -> Mapping[str, tuple[float | None, int | None, str]]:
    """Broken rules among the jobs sent, by row: how many, of how many, and the status."""
    rows = [r for r in made.metrics if r.id.startswith("rule_breaks")]
    return {r.id: (round(float(r.value or 0) * (r.n or 0), 6), r.n, r.status) for r in rows}


def clean(policies: Sequence[str]) -> dict[str, tuple[float, int, str]]:
    return {f"rule_breaks:{policy}": (0, BASE_JOBS, "ok") for policy in policies}


OTHERS = ("panel-cap-12", "pay-unstated-holds", "stretch-1y-opt-in")


def test_nothing_planted_and_no_gate_fails() -> None:
    made = build(hand.world())
    assert made.gates_failed == ()
    assert breaks(made) == {
        "rule_breaks": (0, BASE_JOBS, "ok"),
        f"rule_breaks:{NEW}": (0, NEW_JOBS, "ok"),
        **clean(OTHERS),
    }


@pytest.mark.parametrize("place", [0, 1, 2])
def test_a_rule_broken_by_the_new_policy_alone_in_any_place(place: int) -> None:
    made = build(hand.world(new=(*hand.NEW, *planted(place))))
    assert breaks(made) == {
        "rule_breaks": (0, BASE_JOBS, "ok"),
        f"rule_breaks:{NEW}": (1, NEW_JOBS + 3, "missed"),
        **clean(OTHERS),
    }
    assert row(made, f"rule_breaks:{NEW}").reason == "must be 0"
    assert made.gates_failed == (f"rule_breaks:{NEW}",)
    [verdict] = [c for c in made.comparisons if c.role == "primary"]
    assert (verdict.result, verdict.rule_fired) == ("BLOCK", "B1")


def test_a_rule_broken_by_todays_policy_alone() -> None:
    made = build(hand.world(base=(*BASE, *planted(1, 2)), others=dict.fromkeys(OTHERS, BASE)))
    assert breaks(made) == {
        "rule_breaks": (2, BASE_JOBS + 3, "missed"),
        f"rule_breaks:{NEW}": (0, NEW_JOBS, "ok"),
        **clean(OTHERS),
    }
    assert made.gates_failed == ("rule_breaks",)


@pytest.mark.parametrize("policy", OTHERS)
def test_a_rule_broken_by_one_secondary_policy(policy: str) -> None:
    """One job in each place in turn, so that each place and each policy is tried."""
    place = OTHERS.index(policy)
    made = build(hand.world(others={policy: (*BASE, *planted(place))}))
    assert breaks(made) == {
        "rule_breaks": (0, BASE_JOBS, "ok"),
        f"rule_breaks:{NEW}": (0, NEW_JOBS, "ok"),
        **clean(OTHERS),
        f"rule_breaks:{policy}": (1, BASE_JOBS + 3, "missed"),
    }
    assert row(made, f"rule_breaks:{policy}").reason == "must be 0"
    assert made.gates_failed == (f"rule_breaks:{policy}",)


def test_a_phrase_that_no_longer_has_its_hash_fails_the_trace() -> None:
    """The stored words of one job that base sends are changed, and nothing else."""
    scene = hand.world().scene
    fields = list(scene.corpus.fields)
    place = dict(fields[hand.at("a")])
    place["location"] = place["location"].model_copy(update={"span": "Based in another city"})
    fields[hand.at("a")] = place
    corpus = replace(scene.corpus, fields=tuple(fields))
    made = build(hand.world(scene=Scene(corpus, scene.panel)))
    found = row(made, "trace_completeness")
    assert (found.value, found.n, found.status) == (pytest.approx(9 / 10), 10, "missed")
    assert made.gates_failed == ("trace_completeness",)


def test_a_policy_that_differs_from_itself_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every second run of base loses one job, as an engine with hidden chance in it might."""
    real, calls = pipeline.run_policy, []

    def unsteady(world: World, policy: Any, *args: Any, **more: Any) -> engine.Run:
        found = real(world, policy, *args, **more)
        if policy != OLD:
            return found
        calls.append(policy)
        if len(calls) % 2:
            return found
        sent = found.sent.copy()
        sent[0, 0, 0] = False  # "a", which P0 gets on day 1
        return replace(found, sent=sent)

    monkeypatch.setattr(pipeline, "run_policy", unsteady)
    made = build(hand.world())
    found = row(made, "same_policy_twice", "code")
    assert (found.value, found.status) == (1, "missed")
    assert made.gates_failed == ("same_policy_twice",)


def test_a_good_job_that_no_stage_counts_fails_the_sum() -> None:
    """g, i, j, s and v are good and never sent by base. The stage of s says it was never open."""

    def forget(stage: Any) -> None:
        stage[hand.OWNER["s"], :, hand.at("s")] = engine.CODE["not_live"]

    made = build(hand.world(stage=forget))
    stages = [r.value or 0 for r in made.metrics if r.id.startswith("loss_by_stage.")]
    assert (row(made, "loss_by_stage", "code").value, sum(stages)) == (5, 4)
    assert made.gates_failed == ("loss_by_stage",)
