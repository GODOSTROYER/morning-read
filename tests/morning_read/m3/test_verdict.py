"""The verdict and the secondary labels (EVAL_PLAN sections 5.4 and 5.5)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from morning_read import stats
from morning_read.stats import BLOCK, NO_CHANGE, NOT_ENOUGH, SHIP, Effect, VersionInputs

from ._common import load_rule

RULE = load_rule()


def effect(mean: float, error: float) -> Effect:
    draws = mean + error * np.random.default_rng(1).standard_normal(10_000)
    return Effect(mean, draws, "test")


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
    assert both.rule_fired == "B1" and both.versions[0].rules_fired == ("B1", "B2")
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
    assert harm == pytest.approx(2 * 0.0228, abs=0.006)  # two standard errors, doubled
    assert within == pytest.approx(0.0013, abs=0.002)  # three from +0.25
    streaks = stats.secondary_p_values(RULE, replace(CALM, d_empty3=effect(0.04, 0.001)))
    assert streaks[0] > 0.5  # below the 0.05 change, B4 cannot count as harm


def test_secondary_holm_depends_on_the_family() -> None:
    weak = secondary(replace(CALM, d_bad=effect(0.115, 0.05)))  # adjusted p about 0.02 alone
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
