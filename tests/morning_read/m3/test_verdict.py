"""The verdict and the secondary labels (EVAL_PLAN sections 5.4 and 5.5)."""

from __future__ import annotations

from dataclasses import replace
from statistics import NormalDist
from typing import Any

import numpy as np
import pytest

from morning_read import stats
from morning_read.stats import BLOCK, NO_CHANGE, NOT_ENOUGH, SHIP, Effect, VersionInputs

from ._common import load_rule

RULE = load_rule()


# Normal quantiles at even steps: a perfect normal sample, so no check here depends on a seed.
_GRID = np.array([NormalDist().inv_cdf((i + 0.5) / 10_000) for i in range(10_000)])


def effect(mean: float, error: float) -> Effect:
    return Effect(mean, mean + error * _GRID, "test")


CALM = VersionInputs(effect(0, 0.05), effect(0, 0.1), effect(0, 0.01), 0.08, 0.08)


def decide(*versions: VersionInputs, **changes: Any) -> stats.Verdict:
    given: dict[str, Any] = {
        "changed_openings": 100, "rule_breaks": 0, "label_source": "code", "label_coverage": 1.0,
    }  # fmt: skip
    return stats.verdict(RULE, versions=versions, **(given | changes))


def full(bad: VersionInputs, good: VersionInputs, **changes: Any) -> stats.Verdict:
    return decide(
        replace(bad, cannot_tell="bad"), replace(good, cannot_tell="good"),
        **({"label_source": "full"} | changes),
    )  # fmt: skip


HARM = replace(CALM, d_bad=effect(0.5, 0.1))


def test_from_raw_counts() -> None:
    """The four cases of MILESTONES M3, from people-by-company counts to a verdict."""
    rng = np.random.default_rng(3)
    people, companies = stats.resample_counts(120, 10_000, 1), stats.resample_counts(40, 10_000, 2)

    def run(d_bad: np.ndarray, d_good: np.ndarray, n: int = 120) -> stats.Verdict:
        weights = people if n == 120 else stats.resample_counts(n, 10_000, 1)
        version = VersionInputs(
            stats.wider_bootstrap(d_bad, weights, companies),
            stats.wider_bootstrap(d_good, weights, companies),
            stats.bootstrap_people(np.zeros(n), weights),
            0.08, 0.08,
        )  # fmt: skip
        changed = int(np.abs(d_bad).sum() + np.abs(d_good).sum())
        return decide(version, changed_openings=changed)

    def counts(rate: float, n: int = 120) -> np.ndarray:
        return rng.poisson(rate / 40, size=(n, 40)).astype(float)

    nothing = np.zeros((120, 40))
    assert run(counts(1.0), nothing).result == BLOCK
    improved = run(-counts(0.6), counts(0.8))
    assert (improved.result, improved.better) == (SHIP, True)
    noisy = run(counts(1.0, 12) - counts(1.0, 12), counts(2.0, 12) - counts(2.0, 12), 12)
    assert noisy.result == NOT_ENOUGH
    assert run(nothing, nothing).result == NO_CHANGE


def test_no_change_comes_first() -> None:
    assert decide(changed_openings=0).result == NO_CHANGE


def test_each_block_rule() -> None:
    assert decide(CALM, rule_breaks=1).rule_fired == "B1"
    assert decide(HARM).rule_fired == "B2"
    assert decide(replace(CALM, d_good=effect(-0.5, 0.1))).rule_fired == "B3"
    assert decide(replace(CALM, d_empty3=effect(0.08, 0.02))).rule_fired == "B4"
    both = decide(HARM, rule_breaks=2)
    assert both.rule_fired == "B1" and both.rules_fired == ("B1", "B2")
    # Good jobs gained do not buy off added bad jobs.
    assert decide(replace(HARM, d_good=effect(3.0, 0.1))).result == BLOCK


def test_b4_needs_both_parts() -> None:
    unsure = decide(replace(CALM, d_empty3=effect(0.06, 0.05)))  # above 0.05, bound below 0
    assert unsure.result == NOT_ENOUGH and unsure.rule_fired is None
    small = decide(replace(CALM, d_empty3=effect(0.04, 0.01)))  # bound above 0, below 0.05
    assert small.result == SHIP


def test_ship_and_what_stops_it() -> None:
    shipped = decide(CALM)
    assert shipped.result == SHIP and not shipped.better
    assert shipped.reason == "harm, if any, is within the allowed margin"
    assert decide(replace(CALM, d_bad=effect(0.1, 0.12))).result == NOT_ENOUGH
    assert decide(replace(CALM, d_good=effect(-0.2, 0.25))).result == NOT_ENOUGH


def test_bad_morning_condition() -> None:
    def rates(new: float, old: float) -> str:
        return decide(replace(CALM, bad_morning_new=new, bad_morning_old=old)).result

    assert rates(60 / 600, 0.08) == SHIP
    assert rates(61 / 600, 0.10) == NOT_ENOUGH
    assert rates(0.12, 0.12) == SHIP  # base was already above 0.10 and it got no worse
    assert rates(0.125, 0.12) == NOT_ENOUGH


def test_low_coverage() -> None:
    low = decide(label_source="full", label_coverage=0.949)
    assert low.result == NOT_ENOUGH and "95%" in low.reason
    # Step 2 comes before B1 (5.4), but the rule breaks are named, not hidden.
    broken = decide(label_source="full", label_coverage=0.949, rule_breaks=3)
    assert broken.result == NOT_ENOUGH and "breaks a rule 3 times" in broken.reason


def test_coverage_exactly_at_the_floor_is_enough() -> None:
    versions = [
        replace(CALM, cannot_tell=coding, unlabelled=case)
        for coding in ("bad", "good")
        for case in ("worst", "best")
    ]
    assert decide(*versions, label_source="full", label_coverage=0.95).result == SHIP
    blocked = decide(*versions, label_source="full", label_coverage=0.95, rule_breaks=1)
    assert blocked.result == BLOCK


def test_empty_streak_change_of_exactly_6_in_120() -> None:
    six = 6 / 120
    assert decide(replace(CALM, d_empty3=effect(six, 0.05))).result == NOT_ENOUGH
    assert decide(replace(CALM, d_empty3=effect(six, 0.01))).rule_fired == "B4"
    assert decide(replace(CALM, d_empty3=effect(5 / 120, 0.05))).result == SHIP
    # Two exact means whose difference is a rounding error below 0.05 still count as 0.05.
    assert decide(replace(CALM, d_empty3=effect(0.15 - 0.1, 0.05))).result == NOT_ENOUGH


def test_better_needs_only_one_of_the_two_effects() -> None:
    assert decide(replace(CALM, d_bad=effect(-0.3, 0.05))).better
    assert decide(replace(CALM, d_good=effect(0.4, 0.05))).better
    assert not decide(replace(CALM, d_bad=effect(-0.08, 0.05))).better  # 1.6 errors


def test_rule_fired_does_not_depend_on_the_order_of_versions() -> None:
    fewer_good = replace(CALM, d_good=effect(-0.5, 0.1))
    split = full(HARM, fewer_good)
    assert (split.result, split.rule_fired, split.rules_fired) == (BLOCK, "B2", ("B2", "B3"))
    assert "different rules under different codings (B2, B3)" in split.reason
    swapped = full(fewer_good, HARM)
    assert (swapped.rule_fired, swapped.rules_fired) == ("B2", ("B2", "B3"))
    # A rule that fired in every version is named before one that did not.
    shared = full(replace(HARM, d_good=effect(-0.5, 0.1)), fewer_good)
    assert (shared.rule_fired, shared.rules_fired) == ("B3", ("B2", "B3"))


NAN = float("nan")
IMPOSSIBLE_VERSIONS = [
    replace(CALM, bad_morning_new=NAN),
    replace(CALM, bad_morning_old=NAN),
    replace(CALM, bad_morning_old=1.5),
    replace(CALM, d_bad=Effect(NAN, np.zeros(10), "x")),
    replace(CALM, d_good=Effect(NAN, np.zeros(10), "x")),
    replace(CALM, d_empty3=Effect(NAN, np.zeros(10), "x")),
    replace(CALM, d_bad=Effect(0.0, np.array([0.0, float("inf")]), "x")),
    replace(CALM, d_empty3=Effect(0.0, np.array([0.0, NAN]), "x")),
    replace(CALM, d_bad=Effect(NAN, np.full(100, NAN), "x")),
    replace(CALM, d_good=Effect(0.0, np.array([0.0, NAN]), "x")),
    replace(CALM, d_empty3=Effect(float("inf"), np.zeros(10), "x")),
    replace(CALM, d_bad=Effect(0.0, np.array([]), "x")),
    # Clear harm whose error or correction is missing or impossible.
    replace(CALM, d_bad=replace(effect(5.0, 0.1), standard_error=NAN)),
    replace(CALM, d_bad=replace(effect(5.0, 0.1), standard_error=float("inf"))),
    replace(CALM, d_good=replace(effect(-5.0, 0.1), standard_error=-0.1)),
    replace(CALM, d_empty3=replace(effect(0.5, 0.1), bias=NAN)),
    replace(CALM, d_bad=replace(effect(5.0, 0.1), acceleration=NAN)),
]
IMPOSSIBLE_FACTS: list[dict[str, Any]] = [
    {"label_coverage": NAN},
    {"label_coverage": 1.2},
    {"label_coverage": -0.1},
    {"rule_breaks": -1},
    {"rule_breaks": NAN},
    {"label_source": "human"},
    {"label_source": "Full"},
]


@pytest.mark.parametrize("version", IMPOSSIBLE_VERSIONS)
def test_impossible_effects_raise(version: VersionInputs) -> None:
    with pytest.raises(ValueError):
        decide(version)
    with pytest.raises(ValueError, match="a: "):
        stats.secondary_results(RULE, {"a": secondary(version)})


@pytest.mark.parametrize("facts", IMPOSSIBLE_FACTS, ids=str)
def test_impossible_facts_raise(facts: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        decide(CALM, **facts)
    with pytest.raises(ValueError):
        decide(CALM, changed_openings=0, **facts)  # also when nothing changed
    with pytest.raises(ValueError, match="a: "):
        stats.secondary_results(RULE, {"a": secondary(CALM, **facts)})


@pytest.mark.parametrize("changed", [-1, NAN])
def test_impossible_number_of_changes_raises(changed: Any) -> None:
    with pytest.raises(ValueError, match="changed_openings"):
        decide(CALM, changed_openings=changed)


def test_codings_must_agree() -> None:
    assert full(CALM, CALM).result == SHIP
    assert full(HARM, HARM).result == BLOCK
    split = full(HARM, CALM)
    assert (split.result, split.reason, split.rule_fired) == (NOT_ENOUGH, "codings disagree", None)
    assert [version.result for version in split.versions] == [BLOCK, SHIP]
    # A rule break needs no labels: every version blocks.
    assert full(HARM, CALM, rule_breaks=1).rule_fired == "B1"


def test_missing_labels_worst_and_best() -> None:
    def four(worst: VersionInputs, best: VersionInputs) -> stats.Verdict:
        return decide(
            *(
                replace(inputs, cannot_tell=coding, unlabelled=case)
                for coding in ("bad", "good")
                for case, inputs in (("worst", worst), ("best", best))
            ),
            label_source="full",
            label_coverage=0.97,
        )

    assert four(CALM, CALM).result == SHIP
    split = four(HARM, CALM)
    assert split.result == NOT_ENOUGH
    assert split.reason == "missing labels could change the result"


def test_a_missing_coding_is_an_error_not_a_verdict() -> None:
    with pytest.raises(ValueError, match="codings"):
        decide(CALM, label_source="full")
    with pytest.raises(ValueError, match="codings"):
        full(CALM, CALM, label_coverage=0.97)


def test_rule_values_are_read_not_built_in() -> None:
    tight = {**RULE, "ship": {**RULE["ship"], "d_bad": {"bound": 0.95, "at_most": 0.01}}}
    result = stats.verdict(
        tight, changed_openings=5, rule_breaks=0, label_source="code", label_coverage=1.0,
        versions=[CALM],
    )  # fmt: skip
    assert result.result == NOT_ENOUGH


# --- Secondary policies ---


def secondary(*versions: VersionInputs, **changes: Any) -> stats.SecondaryInputs:
    given: dict[str, Any] = {"rule_breaks": 0, "label_source": "code", "label_coverage": 1.0}
    return stats.SecondaryInputs(versions=versions, **(given | changes))


def labels(**policies: stats.SecondaryInputs) -> dict[str, str]:
    return {k: v.label.split(": ")[1] for k, v in stats.secondary_results(RULE, policies).items()}


def test_secondary_labels() -> None:
    assert labels(
        a=secondary(HARM), b=secondary(CALM), c=secondary(replace(CALM, d_bad=effect(0.1, 0.12)))
    ) == {"a": "harm found", "b": "within the margins", "c": "not enough evidence"}
    # Real harm inside the margin: both are shown, harm wins.
    assert labels(a=secondary(replace(CALM, d_bad=effect(0.1, 0.01)))) == {"a": "harm found"}
    assert labels(a=secondary(CALM, rule_breaks=1)) == {"a": "harm found"}
    assert labels(a=secondary(label_source="full", label_coverage=0.5)) == {
        "a": "not enough evidence"
    }


def test_secondary_p_values() -> None:
    harm, within = stats.secondary_p_values(RULE, replace(CALM, d_bad=effect(0.1, 0.05)))
    # Two standard errors above zero, times three; three below +0.25. The draws are exact normal
    # quantiles, so the only error is the step of the grid, 1 in 10,000, at each count.
    assert harm == pytest.approx(3 * (1 - NormalDist().cdf(2)), abs=3 * 2e-4)
    assert within == pytest.approx(1 - NormalDist().cdf(3), abs=2e-4)
    streaks = stats.secondary_p_values(RULE, replace(CALM, d_empty3=effect(0.04, 0.001)))
    assert streaks[0] > 0.5  # below the 0.05 change, B4 cannot count as harm


def test_the_smallest_of_three_p_values_is_paid_for_three_times() -> None:
    draws = np.concatenate([np.full(20, -1.0), np.full(980, 1.0)])  # 2% at or below zero
    harm, _ = stats.secondary_p_values(RULE, replace(CALM, d_bad=Effect(1.0, draws, "x")))
    assert harm == pytest.approx(3 * stats.p_above(Effect(1.0, draws, "x"), 0.0))
    assert harm == pytest.approx(0.06, abs=0.005)
    assert labels(a=secondary(replace(CALM, d_bad=Effect(1.0, draws, "x")))) != {"a": "harm found"}


def test_secondary_holm_depends_on_the_family() -> None:
    weak = secondary(replace(CALM, d_bad=effect(0.115, 0.05)))  # adjusted p about 0.03 alone
    assert labels(a=weak) == {"a": "harm found"}
    others = {"b": secondary(replace(CALM, d_bad=effect(0.05, 0.05))),
              "c": secondary(replace(CALM, d_bad=effect(0.05, 0.05)))}  # fmt: skip
    assert labels(a=weak, **others)["a"] != "harm found"


def test_secondary_codings_must_agree() -> None:
    split = secondary(
        replace(HARM, cannot_tell="bad"), replace(CALM, cannot_tell="good"), label_source="full"
    )
    result = stats.secondary_results(RULE, {"a": split, "b": secondary(CALM)})
    assert result["a"].label == "Secondary: not enough evidence"
    assert result["a"].reason == "uncertain labels change the result"
    assert result["b"].label == "Secondary: within the margins"


# --- At and beside each exact limit ---

NORMAL = NormalDist()


def bounded(level: float, value: float, error: float = 0.05) -> Effect:
    """An effect whose bound at ``level`` is ``value``, to within one step of the draws."""
    found = effect(value - NORMAL.inv_cdf(level) * error, error)
    return replace(found, draws=found.draws + value - found.bound(level))


@pytest.mark.parametrize(
    ("name", "level", "limit", "bad_side"),
    [("d_bad", 0.025, 0.0, 1), ("d_good", 0.975, 0.0, -1), ("d_empty3", 0.025, 0.0, 1)],
)
def test_block_limits(name: str, level: float, limit: float, bad_side: int) -> None:
    """B2, B3 and B4 fire just past the limit of their own bound and not just before it."""
    rule = {"d_bad": "B2", "d_good": "B3", "d_empty3": "B4"}[name]
    error = 0.05
    past = decide(replace(CALM, **{name: bounded(level, limit + bad_side * 1e-3, error)}))
    before = decide(replace(CALM, **{name: bounded(level, limit - bad_side * 1e-3, error)}))
    assert (past.result, past.rule_fired) == (BLOCK, rule)
    assert before.result != BLOCK
    # Between the 2.5% and the 5% bound: a rule run at 5% would block here.
    looser = 0.05 if bad_side > 0 else 0.95
    between = effect(bad_side * error * 1.8, error)
    assert (
        (between.bound(level) - limit) * bad_side < 0 < (between.bound(looser) - limit) * bad_side
    )
    assert decide(replace(CALM, **{name: between})).result != BLOCK


@pytest.mark.parametrize(
    ("name", "level", "margin", "bad_side"),
    [("d_bad", 0.95, 0.25, 1), ("d_good", 0.05, -0.50, -1)],
)
def test_ship_margins(name: str, level: float, margin: float, bad_side: int) -> None:
    def at(value: float) -> str:
        return decide(replace(CALM, **{name: bounded(level, value, 0.16)})).result

    assert at(margin - bad_side * 1e-3) == SHIP
    assert at(margin + bad_side * 1e-3) == NOT_ENOUGH
    # The 95% bound counts, not the 90% one: here only the 90% one is inside the margin.
    inner = 0.90 if bad_side > 0 else 0.10
    between = effect(margin - bad_side * 0.16 * 1.45, 0.16)
    assert (
        (between.bound(inner) - margin) * bad_side < 0 < (between.bound(level) - margin) * bad_side
    )
    assert decide(replace(CALM, **{name: between})).result == NOT_ENOUGH


@pytest.mark.parametrize(("name", "margin"), [("d_bad", 0.25), ("d_good", -0.50)])
def test_a_bound_exactly_at_the_margin_ships(name: str, margin: float) -> None:
    """The plan says at most and at least, so equality is inside."""
    draws = np.concatenate([np.full(5000, -margin), np.full(5000, margin)])
    assert decide(replace(CALM, **{name: Effect(0.0, draws, "x")})).result == SHIP


def test_a_bound_of_exactly_zero_is_not_harm() -> None:
    zero, some = Effect(0.0, np.zeros(100), "x"), effect(0.5, 0.05)
    only_good_added = decide(replace(CALM, d_bad=zero, d_good=some))
    only_bad_removed = decide(replace(CALM, d_bad=effect(-0.5, 0.05), d_good=zero))
    assert only_good_added.result == only_bad_removed.result == SHIP
    assert decide(replace(CALM, d_empty3=zero)).result == SHIP


def test_yaml_steps_are_the_order_the_code_follows() -> None:
    """Each pair of neighbouring steps, with inputs that meet both: the earlier one wins."""
    steps = [step["when"] for step in RULE["steps"]]
    low = {"label_source": "full", "label_coverage": 0.949}
    met = {
        "no_changed_openings": decide(changed_openings=0, rule_breaks=1, **low),
        "label_coverage_below_floor": decide(rule_breaks=1, **low),
        "any_block_condition": decide(replace(HARM, bad_morning_new=0.5), rule_breaks=1),
        "all_ship_conditions": decide(CALM),
        "otherwise": decide(replace(CALM, bad_morning_new=0.5)),
    }
    assert steps == list(met)
    assert [met[step["when"]].result for step in RULE["steps"]] == [
        step["result"] for step in RULE["steps"]
    ]


def test_better_needs_a_clear_gain_in_every_coding() -> None:
    zero = Effect(0.0, np.zeros(100), "x")
    nothing = decide(replace(CALM, d_bad=zero, d_good=zero))
    assert (nothing.result, nothing.better) == (SHIP, False)  # an interval that touches zero
    gain = replace(CALM, d_bad=effect(-0.3, 0.05))
    assert full(gain, gain).better
    for split in (full(gain, CALM), full(CALM, gain)):
        assert (split.result, split.better) == (SHIP, False)


# --- Every part of the secondary rule ---


def test_secondary_harm_from_good_jobs_and_from_empty_mornings() -> None:
    assert labels(a=secondary(replace(CALM, d_good=effect(-0.4, 0.05)))) == {"a": "harm found"}
    assert labels(a=secondary(replace(CALM, d_empty3=effect(0.10, 0.02)))) == {"a": "harm found"}
    unsure = secondary(replace(CALM, d_good=effect(-0.2, 0.25)))
    assert labels(a=unsure) == {"a": "not enough evidence"}


def test_secondary_p_is_the_largest_over_the_codings() -> None:
    weak, strong = replace(CALM, d_bad=effect(0.05, 0.05)), replace(CALM, d_bad=effect(0.2, 0.05))
    codings = (replace(weak, cannot_tell="bad"), replace(strong, cannot_tell="good"))
    found = stats.secondary_results(RULE, {"a": secondary(*codings, label_source="full")})["a"]
    by_coding = [stats.secondary_p_values(RULE, version) for version in codings]
    assert by_coding[0][0] > by_coding[1][0] and by_coding[0][1] < by_coding[1][1]
    assert found.harm_p == by_coding[0][0]
    assert found.within_p == by_coding[1][1]


def at_zero(level: float, estimate: float) -> Effect:
    """An effect whose bound at ``level`` is exactly zero."""
    low = np.full(int(2 * level * 1000), 0.0)
    return Effect(estimate, np.concatenate([low, np.full(1000 - len(low), 2 * estimate)]), "x")


def test_b4_needs_a_bound_above_zero_and_not_at_zero() -> None:
    edge = at_zero(0.025, 7 / 120)
    assert edge.bound(0.025) == 0.0
    found = decide(replace(CALM, d_empty3=edge))
    assert (found.result, found.rule_fired) == (NOT_ENOUGH, None)
    # From people: 10 of 120 newly without anything for three mornings, and 3 no longer so.
    change = np.array([1.0] * 10 + [-1.0] * 3 + [0.0] * 107)
    people = stats.bootstrap_people(change, stats.resample_counts(120, 10_000, 1))
    assert people.estimate == pytest.approx(7 / 120) and people.bound(0.025) == 0.0
    assert decide(replace(CALM, d_empty3=people)).result == NOT_ENOUGH


def test_secondary_good_jobs_margin_is_the_one_of_the_rule() -> None:
    """A loss of up to 0.40 is inside -0.50 and outside a margin of -0.30."""
    inside = secondary(replace(CALM, d_good=bounded(0.05, -0.40, 0.3)))
    outside = secondary(replace(CALM, d_good=bounded(0.05, -0.51, 0.35)))
    assert labels(a=inside) == {"a": "within the margins"}
    assert labels(a=outside) == {"a": "not enough evidence"}


def test_secondary_coverage_of_exactly_the_floor_is_enough() -> None:
    def found(coverage: float, *versions: VersionInputs) -> dict[str, str]:
        policy = stats.SecondaryInputs(0, "full", coverage, versions)
        return labels(a=policy)

    codings = [
        replace(HARM, cannot_tell=coding, unlabelled=case)
        for coding in ("bad", "good")
        for case in RULE["label_uncertainty"]["unlabelled"]
    ]
    assert found(0.95, *codings) == {"a": "harm found"}
    assert found(0.949) == {"a": "not enough evidence"}
    at_floor = {"a": stats.SecondaryInputs(0, "full", 0.95, codings)}
    assert stats.secondary_results(RULE, at_floor)["a"].reason == "measurable harm"
    with pytest.raises(ValueError):  # from the floor up, every coding must be there
        found(0.95)


def test_secondary_counts_a_streak_change_of_exactly_5_in_100() -> None:
    six = stats.secondary_p_values(RULE, replace(CALM, d_empty3=effect(6 / 120, 0.01)))
    five = stats.secondary_p_values(RULE, replace(CALM, d_empty3=effect(5 / 120, 0.01)))
    assert six[0] < 0.01 and five[0] > 0.5


def test_secondary_streak_change_needs_evidence_and_not_only_size() -> None:
    """6 in 100 more people with an error of 5 in 100: 1.2 errors above zero."""
    weak = replace(CALM, d_empty3=effect(0.06, 0.05))
    harm, _ = stats.secondary_p_values(RULE, weak)
    assert harm == pytest.approx(3 * (1 - NORMAL.cdf(1.2)), abs=3 * 2e-4)
    assert labels(a=secondary(weak)) == {"a": "within the margins"}


def test_secondary_must_survive_the_worst_and_the_best_case_of_missing_labels() -> None:
    cases = RULE["label_uncertainty"]["unlabelled"]

    def found(harmful: set[str]) -> stats.SecondaryResult:
        versions = [
            replace(HARM if case in harmful else CALM, cannot_tell=coding, unlabelled=case)
            for coding in ("bad", "good")
            for case in cases
        ]
        policy = stats.SecondaryInputs(0, "full", 0.97, versions)
        return stats.secondary_results(RULE, {"a": policy})["a"]

    for one in cases:  # either way round, so that neither case can stand for both
        assert found({one}).label == "Secondary: not enough evidence"
        assert found({one}).reason == "uncertain labels change the result"
    assert found(set(cases)).label == "Secondary: harm found"


# --- Harm at very few employers ---


@pytest.mark.parametrize(("employers", "result"), [(3, NOT_ENOUGH), (4, BLOCK)])
def test_harm_from_three_employers_cannot_block_by_b2(employers: int, result: str) -> None:
    """A stated limit, not a target: bootstrap B misses three given employers of 48 in
    (45/48)^48 = 4.5% of draws, more than the 2.5% that B2 allows, and four in 1.5%."""
    d_bad = np.zeros((120, 48))
    d_bad[:, :employers] = 1.0  # one more bad job for everyone from each
    people, companies = stats.resample_counts(120, 10_000, 1), stats.resample_counts(48, 10_000, 2)
    found = decide(replace(CALM, d_bad=stats.wider_bootstrap(d_bad, people, companies)))
    assert found.result == result
    assert stats.employers_with_changes(d_bad, np.zeros((120, 48))) == employers
