"""Statistical tests over many simulated datasets: 1,000 in full, 200 under MR_FAST=1.

The data come from the generator in `evals/simulate.py`, so the true values are known. Bands
are those of MILESTONES M3; a reduced run widens them only by the extra Monte Carlo error.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace

import numpy as np
import pytest

from evals import simulate as sim
from morning_read import gate, stats

from ._common import DATASETS, FAST, slack

pytestmark = pytest.mark.slow

S = sim.Settings()
# The same people and jobs with nothing shared between people: every employer alike.
NO_EMPLOYERS = replace(
    S, visible_employer_share=0.0, hidden_employer_sd=0.0, quality_shift=0.0, touch_shape=1e6
)
BAD = sim.Case("bad_at_margin", 1.2, d_bad=0.25)
GOOD = sim.Case("good_at_margin", 1.2, d_good=-0.50)
SENT = 0.33
LAM = 0.13
REFERENCE = 200_000


def covered(effects: Sequence[stats.Effect], truth: float) -> float:
    """Share of intervals that hold the truth. An interval that was withheld does not."""
    inside = 0
    for effect in effects:
        if effect.no_interval is None:
            low, high = effect.interval()
            inside += low <= truth <= high
    return inside / len(effects)


def report(name: str, share: float) -> None:
    print(f"\n{name}: covers the truth in {share:.1%} of {DATASETS} datasets", end="")


def by_employer(s: sim.Settings, case: sim.Case, seed: tuple[int, ...]) -> np.ndarray:
    """People-by-employer effects on the outcome that ``case`` harms, truth labels."""
    rng = np.random.default_rng(seed)
    employers, people = sim.draw_employers(s, rng), sim.draw_people(120, rng)
    old = sim.draw_jobs(s, employers, people, rng, swapped_in=False)
    new = sim.apply_change(s, case, sim.swap_rate(case, SENT), LAM, employers, people, old, rng)
    want_bad = case.d_bad != 0
    return sim._counts(new, (new.risk <= LAM) & (new.bad == want_bad), s) - sim._counts(
        old, (old.risk <= LAM) & (old.bad == want_bad), s
    )


def test_risk_control_holds_on_average() -> None:
    """Mean realised loss on new people is at most alpha plus two Monte Carlo errors."""
    levels = (0.05, 0.10, 0.20)
    realised: dict[float, list[float]] = {alpha: [] for alpha in levels}
    for index in range(DATASETS):
        rng = np.random.default_rng((11, index))
        slates = sim.draw_jobs(S, sim.draw_employers(S, rng), sim.draw_people(200, rng), rng, False)
        losses = gate.loss_matrix(slates.risk, slates.bad_if("bad"))
        for alpha in levels:
            chosen = gate.choose_index(losses[:80], alpha)
            realised[alpha].append(0.0 if chosen is None else float(losses[80:, chosen].mean()))
    for alpha, found in realised.items():
        error = np.std(found) / math.sqrt(len(found))
        above = np.mean([value > alpha + 1e-12 for value in found])
        print(
            f"\nalpha {alpha}: mean loss {np.mean(found):.4f}, {above:.0%} of panels above", end=""
        )
        assert np.mean(found) <= alpha + 2 * error
        assert np.mean(found) > alpha / 2  # it controls risk without sending almost nothing


def test_risk_control_needs_its_correction_with_few_people() -> None:
    """With 20 people the plain rule, without the "+ 1", breaks the promise and ours keeps it.

    At 80 people the test above cannot tell the two apart; `test_gate.py` pins the exact rule.
    """
    alpha, n = 0.10, 20
    ours, plain = [], []
    for index in range(DATASETS):
        rng = np.random.default_rng((71, index))
        jobs = sim.draw_jobs(S, sim.draw_employers(S, rng), sim.draw_people(140, rng), rng, False)
        losses = gate.loss_matrix(jobs.risk, jobs.bad_if("bad"))
        chosen = gate.choose_index(losses[:n], alpha)
        ours.append(0.0 if chosen is None else float(losses[n:, chosen].mean()))
        passes = np.append(losses[:n].mean(axis=0) <= alpha, False)
        first = int(np.argmin(passes))
        plain.append(float(losses[n:, first - 1].mean()) if first else 0.0)
    error = np.std(ours) / math.sqrt(len(ours))
    assert np.mean(ours) <= alpha + 2 * error
    if not FAST:  # 200 datasets are too few to show the difference
        assert np.mean(plain) > alpha + 2 * np.std(plain) / math.sqrt(len(plain))


@pytest.mark.parametrize(("case", "truth"), [(BAD, 0.25), (GOOD, -0.50)], ids=["d_bad", "d_good"])
def test_bootstrap_a_covers_when_people_are_independent(case: sim.Case, truth: float) -> None:
    effects = []
    for index in range(DATASETS):
        d = by_employer(NO_EMPLOYERS, case, (12, index)).sum(axis=1)
        effects.append(stats.bootstrap_people(d, stats.resample_counts(120, 2000, (13, index))))
    share = covered(effects, truth)
    report("bootstrap A", share)
    assert 0.92 - slack(0.92) <= share <= 0.97 + slack(0.97)


@pytest.mark.parametrize(("case", "truth"), [(BAD, 0.25), (GOOD, -0.50)], ids=["d_bad", "d_good"])
def test_bootstrap_b_covers_with_company_effects(case: sim.Case, truth: float) -> None:
    people_only, both = [], []
    for index in range(DATASETS):
        d = by_employer(S, case, (14, index))
        people = stats.resample_counts(120, 2000, (15, index))
        companies = stats.resample_counts(S.employers, 2000, (16, index))
        people_only.append(stats.bootstrap_people(d.sum(axis=1), people))
        both.append(stats.bootstrap_people_companies(d, people, companies))
    share = covered(both, truth)
    report("bootstrap A with company effects", covered(people_only, truth))
    report("bootstrap B with company effects", share)
    assert share >= 0.92 - slack(0.92)


def week_counts(risk: np.ndarray, wanted: np.ndarray) -> np.ndarray:
    """``[people, grid]``: how many wanted jobs each person is sent at each grid point."""
    n, size = len(risk), len(gate.GRID)
    first = np.searchsorted(gate.GRID, risk, side="left")
    cell = (np.arange(n)[:, None, None] * (size + 1) + first)[wanted]
    counts = np.bincount(cell, minlength=n * (size + 1)).reshape(n, size + 1)
    return np.asarray(counts[:, :size].cumsum(axis=1), dtype=np.float64)


def test_nested_bootstrap_covers_the_recalibrated_effect() -> None:
    """The truth is the mean effect when 80 new people set both thresholds each time."""
    employers = sim.draw_employers(S, np.random.default_rng(17))
    swap = sim.swap_rate(BAD, SENT)

    def policies(n: int, seed: tuple[int, ...]) -> tuple[sim.Slates, sim.Slates]:
        rng = np.random.default_rng(seed)
        people = sim.draw_people(n, rng)
        old = sim.draw_jobs(S, employers, people, rng, swapped_in=False)
        return old, sim.apply_change(S, BAD, swap, LAM, employers, people, old, rng)

    results = []
    for index in range(DATASETS):
        old, new = policies(200, (18, index))
        cal, evaluate = slice(0, 80), slice(80, None)
        outcomes = {
            name: (
                week_counts(old.risk[evaluate], old.bad[evaluate] == flag),
                week_counts(new.risk[evaluate], new.bad[evaluate] == flag),
            )
            for name, flag in (("d_bad", True), ("d_good", False))
        }
        results.append(
            stats.nested_bootstrap(
                gate.loss_matrix(old.risk[cal], old.bad[cal]),
                gate.loss_matrix(new.risk[cal], new.bad[cal]),
                outcomes, S.alpha, draws=2000, seed=index,
            )
        )  # fmt: skip
    old, new = policies(REFERENCE // 4, (19,))
    for name, flag in (("d_bad", True), ("d_good", False)):
        old_curve = week_counts(old.risk, old.bad == flag).mean(axis=0)
        new_curve = week_counts(new.risk, new.bad == flag).mean(axis=0)
        truth = float(np.mean([new_curve[r.new_index] - old_curve[r.old_index] for r in results]))
        share = covered([r.effects[name] for r in results], truth)
        report(f"nested bootstrap, {name} (truth {truth:+.3f})", share)
        assert share >= 0.90 - slack(0.90)


def test_h1_recovers_the_bad_morning_rate() -> None:
    """Whole mornings; people with fewer non-empty mornings have a higher chance for each."""
    employers = sim.draw_employers(S, np.random.default_rng(20))

    def slates(n: int, seed: tuple[int, ...]) -> tuple[sim.Slates, np.random.Generator]:
        rng = np.random.default_rng(seed)
        return sim.draw_jobs(S, employers, sim.draw_people(n, rng), rng, False), rng

    big, _ = slates(REFERENCE, (21,))
    truth = float(((big.risk <= LAM) & big.bad).any(axis=2).mean())
    found = []
    for index in range(DATASETS):
        jobs, rng = slates(120, (22, index))
        sent = jobs.risk <= LAM
        sample = sim.draw_h1(sent, jobs.bad, sim.judge_calls(S, jobs.bad, rng), 120, rng)
        assert len(np.unique(sample.inclusion)) > 1
        found.append(
            stats.h1_estimates(
                sample.person,
                sample.judge,
                sample.human,
                sample.inclusion,
                120,
                2000,
                (23, index),
                drawn=sample.drawn,
            )
        )
    check_label_estimates("H1", found, truth)


@pytest.mark.parametrize("harm", [0.0, 0.25], ids=["harmless", "at_margin"])
@pytest.mark.parametrize("unequal", [False, True], ids=["simple", "unequal"])
def test_h2_recovers_the_effect_on_bad_jobs(harm: float, unequal: bool) -> None:
    """Changed pairs, drawn at random; in the unequal case added jobs are drawn twice as often.

    With no harm only about 6 of 120 labels are not zero, which is where percentile intervals
    fail.
    """
    employers = sim.draw_employers(S, np.random.default_rng(24))
    case = sim.Case("h2", 2.0, d_bad=harm)
    swap = sim.swap_rate(case, SENT)

    def pairs(n: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        people = sim.draw_people(n, rng)
        old = sim.draw_jobs(S, employers, people, rng, swapped_in=False)
        new = sim.apply_change(S, case, swap, LAM, employers, people, old, rng)
        return sim.changed_pairs(old, new, LAM)

    _, sign, bad = pairs(REFERENCE, np.random.default_rng(25))
    truth = float((sign * bad).sum() / REFERENCE)
    found = []
    for index in range(DATASETS):
        rng = np.random.default_rng((26, index))
        who, sign, bad = pairs(120, rng)
        judge = sign * sim.judge_calls(S, bad, rng)
        sample = sim.draw_h2(who, judge, sign * bad, 120, rng)
        if unequal:
            human, inclusion = np.full(len(who), np.nan), np.zeros(len(who))
            for value, share in ((1.0, 0.6), (-1.0, 0.3)):
                rows = np.flatnonzero(sign == value)
                take = rng.choice(rows, size=max(1, round(share * len(rows))), replace=False)
                human[take] = (sign * bad)[take]
                inclusion[rows] = len(take) / len(rows)
            sample = sim.LabelSample(who, judge, human, inclusion, ~np.isnan(human))
        found.append(
            stats.h2_estimates(
                sample.person,
                sample.judge,
                sample.human,
                sample.inclusion,
                120,
                2000,
                (27, index),
                drawn=sample.drawn,
            )
        )
    check_label_estimates("H2", found, truth)


def check_label_estimates(name: str, found: list[stats.LabelEstimates], truth: float) -> None:
    for row in ("human_only", "combined"):
        effects = [getattr(estimates, row) for estimates in found]
        centre = np.mean([effect.estimate for effect in effects])
        error = np.std([effect.estimate for effect in effects]) / math.sqrt(len(effects))
        share = covered(effects, truth)
        report(f"{name} {row} (truth {truth:.3f}, mean estimate {centre:.3f})", share)
        # 0.002 allows for the error of the reference population itself.
        assert abs(centre - truth) < 3.5 * error + 0.002
        assert 0.92 - slack(0.92) <= share <= 0.97 + slack(0.97)
    # The judge's grades must bring a real gain: a copy of the human row would not do.
    pairs = [
        (estimates.human_only.width(), estimates.combined.width())
        for estimates in found
        if estimates.human_only.no_interval is None and estimates.combined.no_interval is None
    ]
    alone, combined = np.mean(pairs, axis=0)
    assert combined < 0.97 * alone
    assert np.mean([estimates.judge_weight for estimates in found]) > 0.1
