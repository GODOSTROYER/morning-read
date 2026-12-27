"""Two runs compared: changed openings, effects, intervals and the verdict (EVAL_PLAN section 5)."""

from __future__ import annotations

import dataclasses
import time
from functools import cache
from typing import Any

import numpy as np
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from morning_read import engine, gate, replay, stats
from morning_read.engine import Transforms
from morning_read.exposure import STAGES
from morning_read.world import Scene

from ._engine_world import (
    BASE,
    DAYS,
    ROOT,
    STRETCH,
    build_corpus,
    changed,
    made_up_labels,
    model,
    opening,
    panel,
    person_events,
    place,
    random_people,
    random_rows,
    years,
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
    direct = compare(*two, labels, person_ids=ids[25:], rule=None).versions[0]
    assert found.d_bad.estimate == pytest.approx(direct.d_bad.estimate)
    assert found.d_good.estimate == pytest.approx(direct.d_good.estimate)


def test_an_override_comes_after_the_new_threshold_too() -> None:
    off = Transforms("gate-off", lambda_override=lambda lam: 1.0)
    found = recalibrated(engine.run_slates(scene(), BASE, MODEL, off))
    everything = engine.run(scene(), BASE, MODEL, 1.0, seed=1)
    chosen = engine.run(scene(), BASE, MODEL, found.old_lambda, seed=1)
    direct = compare(
        chosen,
        everything,
        made_up_labels(scene()),
        person_ids=scene().panel.person_ids[25:],
        rule=None,  # two thresholds and no planted change: no verdict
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
    start = time.process_time()
    new = engine.run(world, changed(STRETCH, slate_size=2), MODEL, 0.4, seed=1)
    ids = world.panel.person_ids[120:]
    replay.compare(old, new, labels, label_source="code", rule=None, seed=3, person_ids=ids)
    took = time.process_time() - start
    print(f"240 people, one combination with 10,000 draws: {took:.2f} s")
    assert took < 5


# --- One test for each part of the verdict that a slip could change unseen ---------------------


def test_cannot_tell_counts_as_the_coding_says() -> None:
    label = np.array([[replay.CANNOT_TELL, replay.BAD, replay.GOOD]], dtype=np.int8)
    no = np.zeros((1, 3), dtype=bool)
    assert replay.coded_bad(label, ~no, no, ("bad", None)).tolist() == [[True, True, False]]
    assert replay.coded_bad(label, ~no, no, ("good", None)).tolist() == [[False, True, False]]
    assert replay.coded_bad(label, ~no, no, (None, None)).tolist() == [[True, True, False]]
    old, new = runs()
    labels = np.full((60, 200), replay.CANNOT_TELL, dtype=np.int8)
    found = {v.cannot_tell: v for v in compare(old, new, labels, label_source="full").versions}
    assert found["bad"].bad_by_company.any() and not found["bad"].good_by_company.any()
    assert found["good"].good_by_company.any() and not found["good"].bad_by_company.any()


def test_both_effects_use_the_wider_of_the_two_bootstraps() -> None:
    # Everything that changed comes from one company, so the company bootstrap is the wider one.
    company = scene().corpus.company_of
    one = Transforms("one", risk=lambda s: np.where(company[s.opening] == 0, 0.1, 0.9))
    none = Transforms("none-of-it", risk=lambda s: np.full(len(s.risk), 0.9))
    new, old = (engine.run(scene(), BASE, MODEL, 0.4, seed=1, transforms=t) for t in (one, none))
    people = stats.resample_counts(60, 500, (3, 0))
    companies = stats.resample_counts(len(scene().corpus.companies), 500, (3, 1))
    for label in (replay.BAD, replay.GOOD):
        [version] = compare(old, new, np.full((60, 200), label, dtype=np.int8)).versions
        bad = label == replay.BAD
        effect = version.d_bad if bad else version.d_good
        table = version.bad_by_company if bad else version.good_by_company
        by_people = stats.bootstrap_people(table.sum(axis=1), people)
        expected = stats.wider_bootstrap(table, people, companies)
        assert np.array_equal(effect.draws, expected.draws) and effect.method == expected.method
        assert np.ptp(effect.interval()) > np.ptp(by_people.interval())


def test_three_empty_mornings_in_a_row_count_and_two_do_not() -> None:
    whole = engine.run(scene(), BASE, MODEL, 1.0, seed=1)
    full = np.ones((60, 5, 3), dtype=bool)
    two, three = full.copy(), full.copy()
    two[:30, 1:3], three[:30, 1:4] = False, False
    old, short, long = (dataclasses.replace(whole, sent=sent) for sent in (full, two, three))
    for new, expected in ((short, 0.0), (long, 0.5)):
        [version] = compare(old, new, made_up_labels(scene())).versions
        assert version.d_empty3.estimate == expected


@pytest.mark.parametrize("code", [replay.CANNOT_TELL, replay.UNLABELLED])
def test_the_recalibrated_comparison_counts_uncertain_labels_as_bad(code: int) -> None:
    old, new = (engine.run_slates(scene(), p, MODEL) for p in (BASE, STRETCH))
    ids, labels = scene().panel.person_ids, made_up_labels(scene())
    unsure = np.where(labels == replay.BAD, code, labels).astype(np.int8)
    sure, other = (
        replay.recalibrated(old, new, t, calibrate=ids[:25], evaluate=ids[25:], seed=3, draws=50)
        for t in (labels, unsure)
    )
    assert (sure.old_lambda, sure.new_lambda) == (other.old_lambda, other.new_lambda)
    assert sure.d_bad.draws.any() and np.array_equal(sure.d_bad.draws, other.d_bad.draws)
    assert np.array_equal(sure.d_good.draws, other.d_good.draws)


def test_nobody_both_calibrates_and_is_evaluated() -> None:
    slates, ids = engine.run_slates(scene(), BASE, MODEL), scene().panel.person_ids
    people = {"calibrate": ids[:26], "evaluate": ids[25:]}
    with pytest.raises(ValueError, match="both groups"):
        replay.recalibrated(slates, slates, made_up_labels(scene()), seed=3, draws=50, **people)


def test_a_verdict_needs_a_count_of_rule_breaks() -> None:
    old, new = runs()
    labels = made_up_labels(scene())
    with pytest.raises(ValueError, match="rule_breaks"):
        replay.compare(old, new, labels, label_source="code", rule=RULE, seed=3, draws=50)
    found = replay.compare(old, new, labels, label_source="code", rule=None, seed=3, draws=50)
    assert found.rule_breaks is None
    with pytest.raises(ValueError, match="rule_breaks"):
        found.secondary_inputs()


def test_each_change_names_the_morning_its_job_was_sent() -> None:
    old, new = runs()
    corpus, people = scene().corpus, scene().panel.index_of
    result = compare(old, new, made_up_labels(scene()))
    seen = set()
    for change in result.changes:
        run, p = new if change.added else old, people[change.person_id]
        sent = run.slates.openings[p] == corpus.index_of[change.opening_id]
        mornings = [m for m in range(1, 6) if (sent & run.sent[p])[m - 1].any()]
        assert change.morning == mornings[0]
        seen.add((change.added, change.morning))
    assert all(max(m for a, m in seen if a == added) > 1 for added in (True, False))


def test_the_morning_of_a_change_by_hand() -> None:
    """One job, published on Wednesday. The new rule sends it that day, the old one never."""
    job = {"experience_years": years(3.5), "location": place("Pune")}
    world = Scene(
        build_corpus([(opening(0, "Acme", "Engineer", DAYS[2]), job)]),
        panel({"p0001": person_events("p0001", {"years_experience": 3.0})}),
    )
    old, new = (engine.run(world, p, MODEL, 1.0, seed=1) for p in (BASE, STRETCH))
    labels = np.zeros((1, 1), dtype=np.int8)
    [change] = compare(old, new, labels).changes
    assert (change.added, change.morning) == (True, 3)
    [change] = compare(new, old, labels).changes
    assert (change.added, change.morning) == (False, 3)


# --- What a comparison refuses, and what it takes from the rule --------------------------------


def test_a_verdict_needs_one_threshold() -> None:
    """EVAL_PLAN 5.3: only the fixed comparison, at the old policy's threshold, has a verdict."""
    old = engine.run(scene(), BASE, MODEL, 0.4, seed=1)
    labels = made_up_labels(scene())
    for lam in (0.2, None):
        other = engine.run(scene(), BASE, MODEL, lam, seed=1)
        with pytest.raises(ValueError, match="threshold"):
            compare(old, other, labels)
        assert compare(old, other, labels, rule=None).verdict is None
    # A planted change may replace the threshold: that is the change being judged.
    off = Transforms("gate-off", lambda_override=lambda lam: 1.0)
    planted = engine.run(scene(), BASE, MODEL, 0.4, seed=1, transforms=off)
    assert planted.lam == 1.0 and compare(old, planted, labels).verdict is not None


def test_a_planted_override_is_judged_only_from_the_old_threshold() -> None:
    """The override is the change, so the new run must start from the old threshold too."""
    old = engine.run(scene(), BASE, MODEL, 0.4, seed=1)
    labels = made_up_labels(scene())
    same = Transforms("same", lambda_override=lambda lam: lam)
    for lam in (0.2, None):
        other = engine.run(scene(), BASE, MODEL, lam, seed=1, transforms=same)
        with pytest.raises(ValueError, match="threshold"):
            compare(old, other, labels)
        assert compare(old, other, labels, rule=None).verdict is None
    started = engine.run(scene(), BASE, MODEL, 0.4, seed=1, transforms=same)
    assert compare(old, started, labels).verdict is not None
    half = Transforms("half", lambda_override=lambda lam: None if lam is None else lam / 2)
    planted = engine.run(scene(), BASE, MODEL, 0.4, seed=1, transforms=half)
    assert planted.lam == 0.2 and compare(old, planted, labels).verdict is not None
    with pytest.raises(ValueError, match="threshold"):
        compare(old, engine.run(scene(), BASE, MODEL, 0.8, seed=1, transforms=half), labels)


def test_the_same_person_twice_is_refused() -> None:
    ids, labels = scene().panel.person_ids, made_up_labels(scene())
    with pytest.raises(ValueError, match="twice"):
        compare(*runs(), labels, person_ids=[*ids[:5], ids[0]])
    slates = engine.run_slates(scene(), BASE, MODEL)
    for groups in ((ids[:5] + ids[:1], ids[5:]), (ids[:5], ids[5:] + ids[5:6])):
        with pytest.raises(ValueError, match="twice"):
            replay.recalibrated(
                slates, slates, labels, calibrate=groups[0], evaluate=groups[1], seed=3, draws=20
            )


def test_the_number_of_draws_comes_from_the_rule() -> None:
    assert RULE["intervals"]["draws"] == 10_000
    ids = scene().panel.person_ids[:10]
    found = compare(*runs(), made_up_labels(scene()), person_ids=ids, draws=None)
    assert {len(e.draws) for e in (found.versions[0].d_bad, found.versions[0].d_empty3)} == {10_000}
    rule = RULE | {"intervals": RULE["intervals"] | {"draws": 300}}
    found = compare(*runs(), made_up_labels(scene()), person_ids=ids, draws=None, rule=rule)
    assert len(found.versions[0].d_empty3.draws) == 300
    found = compare(*runs(), made_up_labels(scene()), person_ids=ids, draws=None, rule=None)
    assert len(found.versions[0].d_empty3.draws) == 10_000


def test_two_stated_risks_are_not_recalibrated_together() -> None:
    other = engine.run_slates(scene(), changed(BASE, gate__alpha=0.30), MODEL)
    with pytest.raises(ValueError, match="same stated risk"):
        recalibrated(other)


def test_recalibration_needs_the_same_people_and_openings() -> None:
    corpus, people = scene().corpus, random_people(7, 61)
    shifted = panel({name: e for name, e in people.items() if name != "p0001"})
    for other in (Scene(corpus, shifted), Scene(build_corpus(random_rows(7, 190)), scene().panel)):
        assert len(other.panel.person_ids) == len(scene().panel.person_ids)
        with pytest.raises(ValueError, match="same people and openings"):
            recalibrated(engine.run_slates(other, BASE, MODEL))
    # Other openings, as many as before: the ids run from 1 to 200 and not from 0 to 199.
    moved = Scene(build_corpus(random_rows(7, 201)[1:]), scene().panel)
    assert len(moved.corpus.opening_ids) == len(scene().corpus.opening_ids)
    assert moved.corpus.opening_ids != scene().corpus.opening_ids
    with pytest.raises(ValueError, match="same people and openings"):
        recalibrated(engine.run_slates(moved, BASE, MODEL))
    with pytest.raises(ValueError, match="same people and openings"):
        compare(runs()[0], engine.run(moved, BASE, MODEL, 0.4, seed=1), made_up_labels(scene()))
    ids, slates = scene().panel.person_ids, engine.run_slates(scene(), BASE, MODEL)
    with pytest.raises(ValueError, match="labels must be"):
        replay.recalibrated(
            slates, slates, made_up_labels(scene())[1:], calibrate=ids[:25], evaluate=ids[25:],
            seed=3, draws=20,
        )  # fmt: skip


def test_recalibration_leaves_out_what_is_withheld_at_random() -> None:
    half = changed(BASE, gate__alpha=0.30, explore__withhold_epsilon=0.5)
    old_policy = changed(BASE, gate__alpha=0.30)
    old, new = (engine.run_slates(scene(), p, MODEL) for p in (old_policy, half))
    labels, ids = made_up_labels(scene()), scene().panel.person_ids
    found = replay.recalibrated(
        old, new, labels, calibrate=ids[:25], evaluate=ids[25:], seed=3, draws=50
    )
    assert found.old_lambda == found.new_lambda is not None
    two = [engine.decide(s, found.old_lambda, seed=1) for s in (old, new)]
    direct = compare(*two, labels, person_ids=ids[25:], rule=None).versions[0]
    assert direct.d_good.estimate < 0
    assert found.d_bad.estimate == pytest.approx(direct.d_bad.estimate)
    assert found.d_good.estimate == pytest.approx(direct.d_good.estimate)


@pytest.mark.parametrize("swap", ["people", "postings", "dates", "live"])
def test_matching_ids_do_not_make_two_inputs_the_same(swap: str) -> None:
    original = scene()
    corpus = original.corpus
    people = original.panel
    if swap == "people":
        people = panel(random_people(8, 60))
    elif swap == "postings":
        corpus = build_corpus(random_rows(8, 200))
    elif swap == "dates":
        corpus = dataclasses.replace(corpus, dates=corpus.dates[::-1])
    else:
        corpus = dataclasses.replace(corpus, live=~corpus.live)
    assert people.person_ids == original.panel.person_ids
    assert corpus.opening_ids == original.corpus.opening_ids
    other = engine.run(Scene(corpus, people), BASE, MODEL, 0.4, seed=1)
    with pytest.raises(ValueError, match="same people and openings"):
        compare(runs()[0], other, made_up_labels(original))
    with pytest.raises(ValueError, match="same people and openings"):
        recalibrated(other.slates)
