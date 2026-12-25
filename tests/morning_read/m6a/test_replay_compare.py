"""Two runs compared: changed openings, effects, intervals and the verdict (EVAL_PLAN section 5)."""

from __future__ import annotations

import time
from functools import cache
from typing import Any

import numpy as np
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from morning_read import engine, gate, replay
from morning_read.engine import Transforms
from morning_read.exposure import STAGES
from morning_read.world import Scene

from ._engine_world import (
    BASE,
    ROOT,
    STRETCH,
    build_corpus,
    changed,
    made_up_labels,
    model,
    panel,
    random_people,
    random_rows,
)

RULE: dict[str, Any] = yaml.safe_load((ROOT / "evals" / "verdict_rule.yaml").read_text("utf-8"))
MODEL = model()
ALL_BAD = Transforms("worst-first", risk=lambda seen: 1 - seen.risk)


@cache
def scene() -> Scene:
    return Scene(build_corpus(random_rows(7, 200)), panel(random_people(7, 60)))


def compare(old: engine.Run, new: engine.Run, labels: Any, **given: Any) -> replay.Comparison:
    settings_ = {"rule": RULE, "label_source": "code", "rule_breaks": 0, "seed": 3, "draws": 500}
    return replay.compare(old, new, labels, **(settings_ | given))


@cache
def runs() -> tuple[engine.Run, engine.Run]:
    return tuple(engine.run(scene(), p, MODEL, 0.4, seed=1) for p in (BASE, STRETCH))  # type: ignore[return-value]


def test_a_policy_against_itself_is_exactly_zero() -> None:
    old = engine.run(scene(), BASE, MODEL, 0.4, seed=1)
    result = compare(old, engine.run(scene(), BASE, MODEL, 0.4, seed=1), made_up_labels(scene()))
    assert result.verdict is not None and result.verdict.result == "NO CHANGE"
    assert result.changes == () and result.label_coverage == 1.0
    [version] = result.versions
    for effect in (version.d_bad, version.d_good, version.d_empty3):
        assert effect.estimate == 0 and not effect.draws.any()
    assert version.bad_morning_new.estimate == version.bad_morning_old.estimate > 0


def test_effects_match_a_plain_count() -> None:
    old, new = runs()
    labels = made_up_labels(scene())
    result = compare(old, new, labels)
    corpus, who = scene().corpus, scene().panel.person_ids

    def sent(run: engine.Run, p: int) -> dict[int, int]:
        found: dict[int, int] = {}
        for m in range(5):
            for slot in range(3):
                if run.sent[p, m, slot]:
                    found.setdefault(int(run.slates.openings[p, m, slot]), m)
        return found

    by_company = np.zeros((2, len(who), len(corpus.companies)))
    lines = set()
    for p, person_id in enumerate(who):
        a, b = sent(old, p), sent(new, p)
        for o in set(a) ^ set(b):
            sign = 1 if o in b else -1
            by_company[1 - labels[p, o], p, corpus.company_of[o]] += sign
            lines.add((person_id, corpus.opening_ids[o], sign))
    [version] = result.versions
    assert np.array_equal(version.bad_by_company, by_company[0])
    assert np.array_equal(version.good_by_company, by_company[1])
    assert version.d_bad.estimate == pytest.approx(by_company[0].sum() / len(who))
    assert (
        {(c.person_id, c.opening_id, 1 if c.added else -1) for c in result.changes}
        == lines
        != set()
    )
    assert version.bad_by_morning.sum() == by_company[0].sum()
    low, high = version.d_bad_without_one_company
    assert low <= version.d_bad.estimate <= high

    bad_mornings = [
        [any(labels[p, new.slates.openings[p, m, s]] for s in range(3) if new.sent[p, m, s]) for m in range(5)]
        for p in range(len(who))
    ]  # fmt: skip
    assert version.bad_morning_new.estimate == pytest.approx(np.mean(bad_mornings))


def test_harm_is_blocked_and_the_seed_fixes_every_number() -> None:
    labels = (np.arange(200)[None, :] % 3 == 0).repeat(60, axis=0).astype(np.int8)
    good_first = engine.Transforms("g", risk=lambda s: np.where(s.opening % 3 == 0, 0.9, 0.1))
    bad_first = engine.Transforms("b", risk=lambda s: np.where(s.opening % 3 == 0, 0.1, 0.9))
    old = engine.run(scene(), BASE, MODEL, 0.4, seed=1, transforms=good_first)
    new = engine.run(scene(), BASE, MODEL, 0.4, seed=1, transforms=bad_first)
    result = compare(old, new, labels)
    assert result.verdict is not None and result.verdict.result == "BLOCK"
    assert result.verdict.rule_fired == "B2"
    again = compare(old, new, labels)
    assert np.array_equal(again.versions[0].d_bad.draws, result.versions[0].d_bad.draws)
    assert compare(new, old, labels).verdict.result == "SHIP"  # type: ignore[union-attr]
    assert compare(new, old, labels, rule_breaks=1).verdict.rule_fired == "B1"  # type: ignore[union-attr]


def test_a_subset_of_people_is_scored_after_everyone_is_allocated() -> None:
    old, new = runs()
    some = scene().panel.person_ids[10:30]
    result = compare(old, new, made_up_labels(scene()), person_ids=some)
    assert result.person_ids == tuple(some)
    assert {change.person_id for change in result.changes} <= set(some)
    whole = compare(old, new, made_up_labels(scene())).versions[0].bad_by_company
    assert np.array_equal(result.versions[0].bad_by_company, whole[10:30])


def full_labels(unlabelled: int, cannot_tell: int) -> tuple[Any, int]:
    """Labels where the first changed pairs are missing or uncertain, and all others are good."""
    old, new = runs()
    index, ids = scene().panel.index_of, scene().corpus.index_of
    pairs = [
        (index[c.person_id], ids[c.opening_id])
        for c in compare(old, new, made_up_labels(scene())).changes
    ]
    labels = np.zeros((60, 200), dtype=np.int8)
    for n, pair in enumerate(pairs[: unlabelled + cannot_tell]):
        labels[pair] = replay.UNLABELLED if n < unlabelled else replay.CANNOT_TELL
    return labels, len(pairs)


def test_uncertain_labels_are_tried_both_ways() -> None:
    old, new = runs()
    labels, changed_pairs = full_labels(unlabelled=1, cannot_tell=1)
    result = compare(old, new, labels, label_source="full")
    assert changed_pairs >= 20
    assert result.label_coverage == pytest.approx(1 - 1 / changed_pairs)
    assert [(v.cannot_tell, v.unlabelled) for v in result.versions] == [
        ("bad", "worst"), ("bad", "best"), ("good", "worst"), ("good", "best")]  # fmt: skip
    d_bad = {(v.cannot_tell, v.unlabelled): v.d_bad.estimate for v in result.versions}
    assert d_bad["bad", "worst"] > d_bad["bad", "best"]
    assert result.verdict is not None and len(result.verdict.versions) == 4
    labels, _ = full_labels(unlabelled=0, cannot_tell=1)
    assert len(compare(old, new, labels, label_source="full").versions) == 2
    labels, _ = full_labels(unlabelled=changed_pairs // 2, cannot_tell=0)
    low = compare(old, new, labels, label_source="full")
    assert low.verdict is not None and low.verdict.result == "NOT ENOUGH EVIDENCE"
    assert low.unlabelled_changes == changed_pairs // 2


def test_an_exploratory_comparison_has_no_verdict() -> None:
    old, new = runs()
    result = compare(old, new, made_up_labels(scene()), rule=None)
    assert result.verdict is None and result.versions[0].d_bad.draws.any()


def test_labels_from_a_mapping() -> None:
    person, job = scene().panel.person_ids[2], scene().corpus.opening_ids[5]
    table = replay.label_table(scene(), {(person, job): "bad"})
    assert table[2, 5] == replay.BAD and (table != replay.UNLABELLED).sum() == 1
    with pytest.raises(KeyError):
        replay.label_table(scene(), {(person, "nowhere"): "bad"})


def test_runs_on_different_worlds_do_not_compare() -> None:
    other = Scene(build_corpus(random_rows(8, 50)), scene().panel)
    with pytest.raises(ValueError, match="same people and openings"):
        compare(runs()[0], engine.run(other, BASE, MODEL, 0.4, seed=1), made_up_labels(scene()))


# --- Recalibrated ------------------------------------------------------------------------------


def recalibrated(new: engine.Slates, **given: Any) -> replay.Recalibrated:
    old = engine.run_slates(scene(), BASE, MODEL)
    ids = scene().panel.person_ids
    return replay.recalibrated(
        old, new, made_up_labels(scene()), calibrate=ids[:25], evaluate=ids[25:], seed=3, draws=200, **given
    )  # fmt: skip


@pytest.mark.parametrize("alpha", [0.10, 0.30, 0.60])
def test_the_recalibrated_effect_is_that_of_two_separate_thresholds(alpha: float) -> None:
    old_policy, new_policy = (changed(p, gate__alpha=alpha) for p in (BASE, STRETCH))
    old, new = (engine.run_slates(scene(), p, MODEL) for p in (old_policy, new_policy))
    labels, ids = made_up_labels(scene()), scene().panel.person_ids
    found = replay.recalibrated(
        old, new, labels, calibrate=ids[:25], evaluate=ids[25:], seed=3, draws=50
    )
    lams = []
    for slates in (old, new):
        bad = slates.lookup(labels)[:25].astype(bool)
        lams.append(gate.choose_lambda(slates.risks[:25], bad, alpha))
    assert [found.old_lambda, found.new_lambda] == lams
    two = [engine.decide(s, lam, seed=1) for s, lam in zip((old, new), lams, strict=True)]
    direct = compare(*two, labels, person_ids=ids[25:]).versions[0]
    assert found.d_bad.estimate == pytest.approx(direct.d_bad.estimate)
    assert found.d_good.estimate == pytest.approx(direct.d_good.estimate)


def test_an_override_comes_after_the_new_threshold_too() -> None:
    off = Transforms("gate-off", lambda_override=lambda lam: 1.0)
    found = recalibrated(engine.run_slates(scene(), BASE, MODEL, off))
    everything = engine.run(scene(), BASE, MODEL, 1.0, seed=1)
    chosen = engine.run(scene(), BASE, MODEL, found.old_lambda, seed=1)
    direct = compare(
        chosen, everything, made_up_labels(scene()), person_ids=scene().panel.person_ids[25:]
    )
    assert found.new_lambda == 1.0
    assert found.d_bad.estimate == pytest.approx(direct.versions[0].d_bad.estimate)
    odd = Transforms("odd", lambda_override=lambda lam: 0.5 if lam is None else lam)
    with pytest.raises(ValueError, match="override"):
        recalibrated(engine.run_slates(scene(), BASE, MODEL, odd))


# --- Loss by stage and speed -------------------------------------------------------------------


@settings(max_examples=10, deadline=None)
@given(st.floats(0, 1), st.integers(0, 100))
def test_losses_by_stage_sum_to_the_total(lam: float, seed: int) -> None:
    run = engine.run(scene(), BASE, MODEL, lam, seed=1)
    good = made_up_labels(scene(), seed) == 0
    lost = replay.losses_by_stage(run, good)
    available = scene().corpus.live.any(axis=0)
    assert sum(lost.values()) == (good & available[None] & (run.first_sent < 0)).sum()
    assert set(lost) == set(STAGES) - {"not_live", "sent"}


def test_a_control_combination_answers_within_the_page_limit() -> None:
    world = Scene(build_corpus(random_rows(9, 700, companies=48)), panel(random_people(9, 240)))
    labels = made_up_labels(world)
    old = engine.run(world, BASE, MODEL, 0.4, seed=1)
    start = time.perf_counter()
    new = engine.run(world, changed(STRETCH, slate_size=2), MODEL, 0.4, seed=1)
    ids = world.panel.person_ids[120:]
    replay.compare(old, new, labels, label_source="code", rule=None, seed=3, person_ids=ids)
    took = time.perf_counter() - start
    print(f"240 people, one combination with 10,000 draws: {took:.2f} s")
    assert took < 5
