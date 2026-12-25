"""Unit tests of `stats` against answers known by hand or from published examples."""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

import numpy as np
import pytest

from morning_read import stats

NAN = float("nan")


def test_resample_counts_are_repeatable_and_sum_to_n() -> None:
    a = stats.resample_counts(7, 500, 3)
    assert np.array_equal(a, stats.resample_counts(7, 500, 3))
    assert not np.array_equal(a, stats.resample_counts(7, 500, 4))
    assert np.all(a.sum(axis=1) == 7)
    assert a.mean() == pytest.approx(1.0)


def test_bootstrap_a_matches_the_textbook_standard_error() -> None:
    """Data are normal quantiles, so skew adds nothing; what is left is Monte Carlo error.

    With R draws the SD of the draws has relative error 1 / sqrt(2R). A 2.5% quantile has error
    sqrt(0.025 * 0.975 / R) / density(1.96) in SDs; the two ends are close to independent.
    Tolerances are five such errors, plus 1 / n for the bootstrap mean not being quite normal.
    """
    n, r = 120, 10_000
    x = 2.0 + 1.5 * np.array([NormalDist().inv_cdf((i + 0.5) / n) for i in range(n)])
    effect = stats.bootstrap_people(x, stats.resample_counts(n, r, 1))
    error = x.std() / math.sqrt(n)
    assert effect.estimate == pytest.approx(x.mean())
    assert effect.draws.std() == pytest.approx(error, rel=5 / math.sqrt(2 * r) + 1 / n)
    low, high = effect.interval()
    z = NormalDist().inv_cdf(0.975)
    end = math.sqrt(0.025 * 0.975 / r) / NormalDist().pdf(z)
    assert high - low == pytest.approx(2 * z * error, rel=5 * math.sqrt(2) * end / (2 * z) + 1 / n)
    assert effect.bound(0.025) == pytest.approx(low) and effect.width() == high - low


def test_bootstrap_b_multiplies_counts() -> None:
    rng = np.random.default_rng(0)
    d = rng.integers(-1, 2, size=(6, 4)).astype(float)
    people, companies = stats.resample_counts(6, 50, 1), stats.resample_counts(4, 50, 2)
    effect = stats.bootstrap_people_companies(d, people, companies)
    by_hand = [
        sum(people[r, p] * companies[r, c] * d[p, c] for p in range(6) for c in range(4)) / 6
        for r in range(50)
    ]
    assert effect.draws == pytest.approx(by_hand)


def test_wider_picks_b_when_one_employer_drives_the_effect_and_a_otherwise() -> None:
    people, companies = stats.resample_counts(120, 2000, 1), stats.resample_counts(40, 2000, 2)
    one_employer = np.zeros((120, 40))
    one_employer[:, 0] = 1.0  # nobody differs, but it is all one employer
    assert stats.wider_bootstrap(one_employer, people, companies).method.endswith("company")
    a = stats.Effect(0.0, np.linspace(-2, 2, 101), "a")
    b = stats.Effect(0.0, np.linspace(-1, 1, 101), "b")
    assert stats.wider(a, b) is a and stats.wider(b, a) is a and stats.wider(a, a) is a


def test_no_difference_gives_exactly_zero() -> None:
    people, companies = stats.resample_counts(120, 500, 1), stats.resample_counts(40, 500, 2)
    effect = stats.wider_bootstrap(np.zeros((120, 40)), people, companies)
    assert effect.estimate == 0.0 and np.all(effect.draws == 0.0)


def test_random_sign_flips_average_to_zero() -> None:
    """Unit test only; never published (EVAL_PLAN section 3.1).

    Each flip turns a person's whole row over, then goes through the interval the verdict uses.
    """
    flips, n = 400, 120
    rng = np.random.default_rng(5)
    d = rng.poisson(0.03, size=(n, 40)) - rng.poisson(0.01, size=(n, 40)).astype(float)
    people, companies = stats.resample_counts(n, 200, 1), stats.resample_counts(40, 200, 2)
    effects = [
        stats.wider_bootstrap(d * rng.choice([-1.0, 1.0], size=(n, 1)), people, companies)
        for _ in range(flips)
    ]
    estimates = np.array([effect.estimate for effect in effects])
    error = math.sqrt((d.sum(axis=1) ** 2).sum()) / n  # exact, for independent signs
    # Five Monte Carlo errors each: of a mean of `flips`, and of a standard deviation.
    assert abs(estimates.mean()) < 5 * error / math.sqrt(flips)
    assert estimates.std() == pytest.approx(error, rel=5 / math.sqrt(2 * flips))
    # The draws follow their own estimate, so they average to zero as well. Theirs is the same
    # error plus that of 200 shared draws, whose spread is at most the widest interval / 3.92.
    middle = np.mean([effect.draws.mean() for effect in effects])
    shared = max(effect.width() for effect in effects) / 3.92 / math.sqrt(200)
    assert abs(middle) < 5 * (error / math.sqrt(flips) + shared)


def test_ratio_of_totals() -> None:
    bad, sent = np.array([1.0, 0, 2, 0]), np.array([2.0, 0, 4, 2])
    draws = np.array([[1.0, 1, 1, 1], [0.0, 4, 0, 0], [2.0, 0, 0, 2]])  # the second sends nothing
    effect = stats.bootstrap_ratio(bad, sent, draws)
    assert effect.estimate == pytest.approx(3 / 8)
    assert effect.draws.tolist() == pytest.approx([3 / 8, 2 / 8])
    # The same redrawn people above and below the line, so a share stays a share.
    again = stats.resample_counts(4, 500, 3)
    shares = stats.bootstrap_ratio(bad, sent, again).draws
    by_hand = [
        sum(row[i] * bad[i] for i in range(4)) / sum(row[i] * sent[i] for i in range(4))
        for row in again
        if sum(row[i] * sent[i] for i in range(4)) > 0
    ]
    assert shares == pytest.approx(by_hand)
    assert shares.min() >= 0 and shares.max() <= 1
    with pytest.raises(ValueError):
        stats.bootstrap_ratio(bad, np.zeros(4), stats.resample_counts(4, 10, 0))


def test_empty_streak() -> None:
    sends = [[0, 0, 0, 1, 1], [0, 0, 1, 0, 0], [1, 0, 0, 0, 2], [1, 1, 0, 0, 0], [0, 1, 0, 1, 0]]
    assert stats.empty_streak(sends).tolist() == [True, False, True, True, False]


def test_leave_one_out_ranges() -> None:
    d = np.array([[1.0, 0, 0, 0, 0], [1.0, 0, 0, 0, -1]])  # total 1, two people
    assert stats.leave_one_company_out(d) == pytest.approx((-0.5, 1.0))
    assert stats.leave_one_morning_out(d) == pytest.approx((-0.625, 1.25))


def test_nested_bootstrap_point_estimate_and_hold_everything() -> None:
    # Old policy: no calibration loss, so the loosest point. New: loss 1 from the start.
    old_losses, new_losses = np.zeros((30, 3)), np.ones((30, 3))
    counts = np.tile([1.0, 2.0, 3.0], (12, 1))
    result = stats.nested_bootstrap(
        old_losses, new_losses, {"d_good": (counts, counts)}, 0.10, draws=200, seed=1
    )
    assert (result.old_index, result.new_index) == (2, -1)
    assert result.effects["d_good"].estimate == -3.0  # everything the old policy sent is gone
    assert np.all(result.effects["d_good"].draws == -3.0)
    same = stats.nested_bootstrap(
        old_losses, old_losses, {"d_good": (counts, counts)}, 0.10, draws=200, seed=1
    )
    assert np.all(same.effects["d_good"].draws == 0.0)


def test_nested_bootstrap_pairs_the_calibration_people() -> None:
    """Two policies with the same losses always choose the same threshold, whoever is redrawn."""
    rng = np.random.default_rng(6)
    grid = 21
    # Each person's loss rises at a point of their own, so the threshold moves between redraws.
    start = rng.integers(0, 60, size=(40, 1))
    losses = 0.2 * (np.arange(grid)[None, :] >= start) + 0.2 * (
        np.arange(grid)[None, :] >= start + 5
    )
    counts = rng.poisson(0.2, size=(30, grid)).cumsum(axis=1).astype(float)
    same = stats.nested_bootstrap(losses, losses, {"d": (counts, counts)}, 0.10, 400, seed=1)
    assert np.all(same.effects["d"].draws == 0.0)
    one, two = (
        stats.nested_bootstrap(losses, 0 * losses, {"d": (counts, counts)}, 0.10, 400, seed=seed)
        for seed in (1, 2)
    )
    assert len(np.unique(one.effects["d"].draws)) > 10
    assert not np.array_equal(one.effects["d"].draws, two.effects["d"].draws)
    # The same with everyone alike, so that only the calibration draw can differ.
    alike = np.tile(np.arange(grid, dtype=float), (30, 1))
    first, second = (
        stats.nested_bootstrap(losses, 0 * losses, {"d": (alike, alike)}, 0.10, 400, seed=seed)
        for seed in (1, 2)
    )
    assert not np.array_equal(first.effects["d"].draws, second.effects["d"].draws)


def test_nested_bootstrap_with_a_fixed_threshold_is_bootstrap_a() -> None:
    """With no calibration loss the threshold never moves, so the draws are known exactly."""
    rng = np.random.default_rng(7)
    old, new = rng.poisson(1.0, size=(2, 30, 3)).astype(float)
    none = np.zeros((40, 3))
    found = stats.nested_bootstrap(none, none, {"d": (old, new)}, 0.10, 400, seed=8).effects["d"]
    plain = stats.bootstrap_people((new - old)[:, -1], stats.resample_counts(30, 400, (8, 1)))
    assert found.draws == pytest.approx(plain.draws)


def test_wilson_and_the_bound_beside_a_zero() -> None:
    assert stats.wilson(8, 10) == pytest.approx((0.4902, 0.9433), abs=1e-4)
    assert stats.wilson(0, 20) == pytest.approx((0.0, 0.1611), abs=1e-4)
    assert stats.wilson(20, 20) == pytest.approx((0.8389, 1.0), abs=1e-4)
    assert stats.zero_upper_bound(120) == pytest.approx(0.0247, abs=1e-4)
    assert (1 - stats.zero_upper_bound(120)) ** 120 == pytest.approx(0.05)


def test_one_sided_p_values_and_holm() -> None:
    effect = stats.Effect(0.0, np.arange(1.0, 100.0), "x")  # 1 .. 99
    assert stats.p_above(effect, 0.0) == pytest.approx(0.01)
    assert stats.p_above(effect, 4.0) == pytest.approx(0.05)
    assert stats.p_below(effect, 96.0) == pytest.approx(0.05)
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert stats.holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])
    assert stats.holm([]) == []


def test_quadratic_kappa() -> None:
    assert stats.quadratic_kappa([0, 1, 2, 3], [0, 1, 2, 3]) == 1.0
    assert stats.quadratic_kappa([0, 0, 3, 3], [3, 3, 0, 0]) == -1.0
    # By hand: disagreements cost 1 in one of four pairs; chance cost is 2.75.
    # a = 0,1,2,3 and b = 0,1,2,2: observed 0.25; expected mean((i-j)^2) = 38/16 = 2.375.
    expected = np.mean([(i - j) ** 2 for i in [0, 1, 2, 3] for j in [0, 1, 2, 2]])
    assert stats.quadratic_kappa([0, 1, 2, 3], [0, 1, 2, 2]) == pytest.approx(1 - 0.25 / expected)
    assert math.isnan(stats.quadratic_kappa([2, 2], [2, 2]))


def test_krippendorff_alpha_on_the_published_example() -> None:
    """Krippendorff (2011), four observers, twelve units, missing values: ordinal 0.815."""
    ratings = [
        [1, 2, 3, 3, 2, 1, 4, 1, 2, NAN, NAN, NAN],
        [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, NAN, 3],
        [NAN, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, NAN],
        [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, NAN],
    ]
    assert stats.krippendorff_alpha(ratings) == pytest.approx(0.815, abs=5e-4)
    assert stats.krippendorff_alpha([[1, 2, 3], [1, 2, 3]]) == 1.0
    assert math.isnan(stats.krippendorff_alpha([[1, 1], [1, 1]]))


def _sends(n: int, bad_rate: float, sens: float, spec: float, seed: int) -> tuple[np.ndarray, ...]:
    rng = np.random.default_rng(seed)
    person = np.repeat(np.arange(n), 10)
    morning = np.tile(np.repeat(np.arange(5), 2), n)
    truth = rng.random(10 * n) < bad_rate
    judged = np.where(truth, rng.random(10 * n) < sens, rng.random(10 * n) >= spec)
    return person, morning, judged, truth


@pytest.mark.parametrize("bad_rate", [0.08, 0.40])
def test_corrected_range_undoes_a_known_judge_error(bad_rate: float) -> None:
    """Two sends each morning; the judge catches 80% of bad jobs and passes 95% of good ones.

    The two rates differ so that swapping them shows. The sampling error follows from the
    counts. The share called bad, q = 0.05 + 0.75 * rate, has error sqrt(q (1 - q) / sends);
    undoing the judge divides it by 0.75; and 1 - (1 - rate)^2 multiplies it by 2 (1 - rate).
    The judge's own rates, from 100,000 pairs each, add at most sqrt(0.16 / 100,000) and
    sqrt(0.0475 / 100,000), also over 0.75. Checks allow five errors.
    """
    n, draws, checked = 4000, 400, 100_000
    sens, spec = 0.80, 0.95
    person, morning, judged, _ = _sends(n, bad_rate, sens, spec, 1)
    plain = np.zeros(len(judged), dtype=bool)
    truth = 1 - (1 - bad_rate) ** 2
    called = (1 - spec) + (sens + spec - 1) * bad_rate
    judge_variance = (
        bad_rate**2 * sens * (1 - sens) + (1 - bad_rate) ** 2 * spec * (1 - spec)
    ) / checked
    share_error = math.sqrt(called * (1 - called) / len(judged) + judge_variance) / 0.75
    error = 2 * (1 - bad_rate) * share_error
    uncorrected = 1 - (1 - called) ** 2
    assert abs(uncorrected - truth) > 5 * error  # the correction has something to undo

    def corrected(level: float) -> stats.CorrectedRange:
        found = stats.corrected_range(
            person, morning, judged, plain, n,
            (round(sens * checked), checked), (round(spec * checked), checked),
            draws, 1, level=level,
        )  # fmt: skip
        assert found is not None and found.draws_skipped == 0
        return found

    result = corrected(0.95)
    assert abs((result.low + result.high) / 2 - truth) < 5 * error
    # A 95% range is 3.92 errors wide, itself known to five errors of two quantiles.
    end = math.sqrt(0.025 * 0.975 / draws) / NormalDist().pdf(1.96)
    slack = 5 * math.sqrt(2) * end / 3.92
    assert result.high - result.low == pytest.approx(3.92 * error, rel=slack + 0.1)
    narrower = corrected(0.90)
    assert result.low < narrower.low < narrower.high < result.high


def test_corrected_range_edges() -> None:
    person, morning, judged, _ = _sends(50, 0.1, 0.9, 0.9, 1)
    everything = np.ones(len(judged), dtype=bool)
    certain = stats.corrected_range(
        person, morning, judged, everything, 50, (55, 60), (58, 60), 200, 1
    )
    assert certain is not None and certain.low == pytest.approx(1.0)
    none_sent = stats.corrected_range([], [], [], [], 50, (55, 60), (58, 60), 200, 1)
    assert none_sent is not None and none_sent.high == 0.0  # empty mornings count as zero
    coin = stats.corrected_range(
        person, morning, judged, ~everything, 50, (30, 60), (30, 60), 400, 1
    )
    assert coin is not None and coin.draws_skipped > 100
    assert coin.draws_used + coin.draws_skipped == 400
    useless = stats.corrected_range(
        person, morning, judged, ~everything, 50, (0, 60), (0, 60), 50, 1
    )
    assert useless is None


def test_h1_and_h2_point_estimates_by_hand() -> None:
    # Person 0 has two non-empty mornings, person 1 one, person 2 none.
    # Persons 0 and 1 are both drawn, then one morning each: inclusion 1/2, 1/2, 1.
    h1 = stats.h1_estimates(
        [0, 0, 1],
        [1, 0, 0],
        [1, NAN, 1],
        [0.5, 0.5, 1.0],
        n_people=3,
        draws=200,
        seed=1,
        drawn=[True, False, True],
    )
    assert h1.judge_only.estimate == pytest.approx(1 / 15)
    assert h1.human_only.estimate == pytest.approx((1 / 0.5 + 1 / 1.0) / 15)
    h2 = stats.h2_estimates(
        [0, 0, 1, 2],
        [1, 0, -1, 1],
        [1, NAN, -1, NAN],
        [0.5] * 4,
        n_people=4,
        draws=200,
        seed=1,
        drawn=[True, False, True, False],
    )
    assert h2.judge_only.estimate == pytest.approx(0.25)
    assert h2.human_only.estimate == pytest.approx(0.0)


def test_label_estimates_when_everything_is_labelled_or_nothing_is() -> None:
    everything = stats.h2_estimates(
        [0, 1, 2], [1, 0, 0], [0, 1, 1], [1, 1, 1], 3, 500, 1, drawn=[True] * 3
    )
    assert everything.combined.estimate == pytest.approx(2 / 3)
    assert everything.judge_weight == 0.0
    with pytest.raises(ValueError):
        stats.h2_estimates([0, 1], [1, 0], [NAN, NAN], [1, 1], 2, 100, 1, drawn=[False, False])


def test_skew_correction_moves_the_percentiles() -> None:
    draws = np.linspace(0.0, 1.0, 10_001)
    assert stats.Effect(0.5, draws, "x").bound(0.95) == pytest.approx(0.95)
    # By hand: bias 0.1 and no acceleration give the normal probability of 2 * 0.1 + 1.6449.
    moved = stats.Effect(0.5, draws, "x", bias=0.1)
    assert moved.bound(0.95) == pytest.approx(0.96745, abs=1e-4)
    assert moved.interval(0.90) == (moved.bound(0.05), moved.bound(0.95))
    # A right-skewed estimate leans both bounds upward.
    skewed = stats.Effect(0.5, draws, "x", acceleration=0.05)
    assert skewed.bound(0.95) > 0.95 and skewed.bound(0.05) > 0.05


def test_normal_interval_uses_the_standard_error() -> None:
    draws = np.zeros(100)
    normal = stats.Effect(2.0, draws, "x", standard_error=1.0)
    assert normal.interval() == pytest.approx((2 - 1.959964, 2 + 1.959964))
    assert normal.bound(0.95) == pytest.approx(2 + 1.644854)


def test_h1_is_corrected_for_skew_and_h2_is_normal() -> None:
    rows = ([0, 1, 2, 3], [1, 0, 0, 1], [1, 0, NAN, NAN], [0.5] * 4)
    h1 = stats.h1_estimates(*rows, n_people=6, draws=300, seed=1, drawn=[True, True, False, False])
    h2 = stats.h2_estimates(*rows, n_people=6, draws=300, seed=1, drawn=[True, True, False, False])
    assert h1.human_only.standard_error is None and h1.human_only.acceleration != 0
    for effect in (h2.judge_only, h2.human_only, h2.combined):
        assert effect.acceleration == 0 and effect.standard_error is not None
        assert effect.standard_error >= effect.draws.std()


def test_jackknife_error_of_a_mean_is_the_textbook_one() -> None:
    x = np.array([1.0, 4.0, 4.0, 7.0])
    left_out = (x.sum() - x) / 3
    assert stats._jackknife_error(left_out) == pytest.approx(x.std(ddof=1) / 2)


def test_margin_share() -> None:
    assert stats.margin_share(-0.5, 5.0) == pytest.approx(0.1)
    assert stats.margin_share(0.25, 0.0) is None


def test_combined_estimate_by_hand() -> None:
    """Four people with one changed pair each; the first two are drawn, with chance 1/2.

    Per person: judge f = 1, 0, 1, 1; weighted human grade 2, 0, 0, 0; and the gap between the
    judge on all pairs and on drawn ones -1, 0, 1, 1. The gap has mean 1/4 and variance 11/16,
    and its covariance with the grades is -1/2 - 1/8 = -5/8. So the judge's weight is 10/11, and
    the estimate is 1/2 + 10/11 * (3/4 - 1/2) = 8/11.
    """
    found = stats.h2_estimates(
        [0, 1, 2, 3], [1, 0, 1, 1], [1, 0, NAN, NAN], [0.5] * 4, 4, 200, 1,
        drawn=[True, True, False, False],
    )  # fmt: skip
    assert found.judge_weight == pytest.approx(10 / 11)
    assert found.human_only.estimate == pytest.approx(1 / 2)
    assert found.combined.estimate == pytest.approx(8 / 11)


@pytest.mark.parametrize("estimator", [stats.h1_estimates, stats.h2_estimates])
def test_a_drawn_row_without_a_grade_raises(estimator: Any) -> None:
    """A lost grade must not pass for "not drawn", which would count it as good."""
    rows: tuple[Any, ...] = ([0, 1, 2], [1, 0, 1], [1, NAN, NAN], [0.5] * 3, 3, 100, 1)
    assert estimator(*rows, drawn=[True, False, False]).human_only.estimate > 0
    with pytest.raises(ValueError, match="1 of 2 drawn rows have no grade"):
        estimator(*rows, drawn=[True, True, False])
    with pytest.raises(ValueError, match="not drawn"):
        estimator(*rows, drawn=[False, False, False])
    with pytest.raises(ValueError, match="one entry per row"):
        estimator(*rows, drawn=[True, False])


@pytest.mark.parametrize("estimator", [stats.h1_estimates, stats.h2_estimates])
def test_all_good_grades_give_no_interval(estimator: Any) -> None:
    """75 of 120 rows graded, all good, while the judge flags 11: not "0% to 0%"."""
    judge = np.zeros(120)
    judge[:11] = 1
    human = np.where(np.arange(120) < 75, 0.0, NAN)
    found = estimator(
        np.arange(120), judge, human, np.full(120, 75 / 120), 120, 300, 1, drawn=np.arange(120) < 75
    )
    assert found.human_only.estimate == 0.0
    assert "every redraw" in found.human_only.no_interval
    for ask in (found.human_only.interval, found.human_only.width, found.combined.interval):
        with pytest.raises(ValueError, match="no interval"):
            ask()
    with pytest.raises(ValueError, match="no interval"):
        found.human_only.bound(0.95)
    assert found.judge_only.no_interval is None and found.judge_only.width() > 0


def test_employers_with_changes() -> None:
    bad, good = np.zeros((3, 5)), np.zeros((3, 5))
    bad[0, 1], bad[1, 1] = 1, -1  # cancels in the mean, but the employer still carries changes
    good[2, 4] = -1
    assert stats.employers_with_changes(bad, good) == 2
    assert stats.employers_with_changes(bad) == 1


@pytest.mark.parametrize("estimator", [stats.h1_estimates, stats.h2_estimates])
def test_naming_the_rule_uses_the_returned_grades_with_rescaled_weights(estimator: Any) -> None:
    """Four of six rows drawn, each with chance 2/3, and one grade lost.

    The three returned grades must stand for all four, so each counts as if drawn with chance
    2/3 * 3/4 = 1/2. The rule must be named, and by its right name.
    """
    rows = ([0, 1, 2, 3, 4, 5], [1, 0, 1, 0, 1, 0])
    human = [1, 0, 1, NAN, NAN, NAN]
    drawn = [True] * 4 + [False] * 2
    found = estimator(
        *rows, human, [2 / 3] * 6, 6, 300, 1, drawn=drawn, lost_grades=stats.USE_RETURNED
    )
    same = estimator(*rows, human, [1 / 2] * 6, 6, 300, 1, drawn=[True] * 3 + [False] * 3)
    assert (found.drawn, found.returned, found.lost) == (4, 3, 1)
    assert (same.drawn, same.returned, same.lost) == (3, 3, 0)
    for name in ("judge_only", "human_only", "combined"):
        assert getattr(found, name).estimate == pytest.approx(getattr(same, name).estimate)
        assert getattr(found, name).draws == pytest.approx(getattr(same, name).draws)
    with pytest.raises(ValueError, match="rule"):
        estimator(*rows, human, [2 / 3] * 6, 6, 300, 1, drawn=drawn, lost_grades="as_good")


def test_the_rule_changes_nothing_when_no_grade_is_lost() -> None:
    rows = ([0, 1, 2, 3], [1, 0, 1, 1], [1, 0, NAN, NAN], [0.5] * 4, 4, 200, 1)
    drawn = [True, True, False, False]
    plain = stats.h2_estimates(*rows, drawn=drawn)
    named = stats.h2_estimates(*rows, drawn=drawn, lost_grades=stats.USE_RETURNED)
    assert np.array_equal(plain.combined.draws, named.combined.draws)


def test_lost_grades_are_made_up_for_within_their_own_stratum() -> None:
    """Two strata of three pairs, all drawn. The first is all bad and loses two of its grades.

    Within strata: 3 bad of 6. With one factor for all rows, 1 bad grade of 4 returned would
    stand for 6 * 1/4 = 1.5 bad pairs.
    """
    rows = (list(range(6)), [0] * 6, [1, NAN, NAN, 0, 0, 0], [1.0] * 6, 6, 200, 1)
    rule = {"drawn": [True] * 6, "lost_grades": stats.USE_RETURNED}
    by_stratum = stats.h2_estimates(*rows, **rule, strata=["a", "a", "a", "b", "b", "b"])
    assert by_stratum.human_only.estimate == pytest.approx(3 / 6)
    assert stats.h2_estimates(*rows, **rule).human_only.estimate == pytest.approx(1.5 / 6)
    with pytest.raises(ValueError, match="no grade came back"):
        stats.h2_estimates(*rows, **rule, strata=["a", "b", "b", "a", "a", "a"])


LOST_TOLERANCE = 0.01
"""Fixed before the test below was first run. The audit found 14.9% estimated as about 10% by
humans alone and as 13.3% combined when lost grades counted as good; one point is well under
both errors. The mean over 200 datasets has an error of about 0.3 points."""


def test_a_rater_who_withdraws_does_not_make_the_result_look_better() -> None:
    """The audit's case: a true bad-morning rate of 14.9%, and one of three raters withdraws."""
    truth, filled, n = 0.149, 0.68, 120
    humans, combined, as_good = [], [], []
    for index in range(200):
        rng = np.random.default_rng((41, index))
        # A morning with jobs is bad with chance 0.149 / 0.68, more often for some people.
        chance = rng.beta(4.0, 4.0 * (filled / truth - 1.0), size=(n, 1))
        full = rng.random((n, 5)) < filled
        bad = rng.random((n, 5)) < chance
        person, morning = np.nonzero(full)
        judged = np.where(bad, rng.random((n, 5)) < 0.85, rng.random((n, 5)) < 0.05)
        people = np.unique(person)
        asked = rng.choice(people, size=min(93, len(people)), replace=False)
        drawn = np.zeros(len(person), dtype=bool)
        for who in asked:
            drawn[rng.choice(np.flatnonzero(person == who))] = True
        inclusion = len(asked) / len(people) / np.bincount(person, minlength=n)[person]
        human = np.where(drawn, bad[person, morning], NAN).astype(float)
        human[drawn & (rng.integers(0, 3, len(person)) == 0)] = NAN  # the first rater's rows
        found = stats.h1_estimates(
            person, judged[person, morning], human, inclusion, n, 50, index,
            drawn=drawn, lost_grades=stats.USE_RETURNED,
        )  # fmt: skip
        assert found.lost > 0 and found.drawn == found.returned + found.lost == len(asked)
        humans.append(found.human_only.estimate)
        combined.append(found.combined.estimate)
        as_good.append(np.nansum(human / inclusion) / (5 * n))
    assert abs(np.mean(humans) - truth) < LOST_TOLERANCE
    assert abs(np.mean(combined) - truth) < LOST_TOLERANCE
    assert np.mean(as_good) < truth - 3 * LOST_TOLERANCE  # what the old code reported


def test_lost_grades_are_made_up_for_by_weight_and_not_by_count() -> None:
    """Weights 1, 1, 5 and 5 were drawn, 12 in all. One 5 is lost, so 7 returned stand for 12.

    H2, one pair for each of 4 people: the two bad pairs that came back weigh 1 + 5, and
    6 * 12/7 / 4 = 18/7. By count, 3 of 4, it would be 6 * 4/3 / 4 = 2. H1 divides by five
    mornings as well.
    """
    rows = ([0, 1, 2, 3], [0, 1, 0, 1], [1, 0, 1, NAN], [1.0, 1.0, 0.2, 0.2], 4, 200, 1)
    rule = {"drawn": [True] * 4, "lost_grades": stats.USE_RETURNED}
    assert stats.h2_estimates(*rows, **rule).human_only.estimate == pytest.approx(18 / 7)
    assert stats.h1_estimates(*rows, **rule).human_only.estimate == pytest.approx(18 / 35)
    chance, counts = stats._returned_grades(
        np.array(rows[2], dtype=float), rows[3], [True] * 4, stats.USE_RETURNED, None
    )
    assert (1 / chance[:3]).sum() == pytest.approx(12)
    assert counts == (4, 3, 1)


# --- The label estimators, worked out one redraw at a time by their definition ---


def _sample(kind: str, seed: int, n: int = 25) -> dict[str, Any]:
    """Rows with unequal chances of being drawn; some people have no row or no drawn one."""
    rng = np.random.default_rng(seed)
    person = np.sort(rng.integers(0, n - 3, 60))
    chance = rng.choice([0.3, 0.6, 0.9], 60)
    drawn = rng.random(60) < chance
    sign = np.where(rng.random(60) < 0.5, 1.0, -1.0) if kind == "h2" else np.ones(60)
    bad = rng.random(60) < 0.4
    judge = np.where(rng.random(60) < 0.8, bad, ~bad)
    return {
        "person": person, "judge": sign * judge, "human": np.where(drawn, sign * bad, NAN),
        "inclusion": chance, "drawn": drawn, "n_people": n,
    }  # fmt: skip


def _by_definition(kind: str, rows: dict[str, Any], people: list[int]) -> tuple[float, ...]:
    """Judge only, humans only, combined and the judge's weight, for the people in a list.

    The human total is scaled so that the sampled units stand for the same share of the units
    that could be drawn as in the full data. Units are people for H1 and pairs for H2.
    """
    n = rows["n_people"]
    mine = [np.flatnonzero(rows["person"] == who) for who in range(n)]
    weight = [np.where(rows["drawn"][i], 1 / rows["inclusion"][i], 0.0) for i in mine]
    judged = [float(rows["judge"][i].sum()) for i in mine]
    seen = [float((rows["judge"][i] * w).sum()) for i, w in zip(mine, weight, strict=True)]
    graded = [
        float((np.nan_to_num(rows["human"][i]) * w).sum())
        for i, w in zip(mine, weight, strict=True)
    ]
    if kind == "h1":
        units = [float(len(i) > 0) for i in mine]
        sampled = [float(rows["drawn"][i].sum()) for i in mine]
    else:
        units = [float(len(i)) for i in mine]
        sampled = [float(w.sum()) for w in weight]
    size = len(people) * (5 if kind == "h1" else 1)
    share = sum(sampled) / sum(units)
    factor = share * sum(units[k] for k in people) / sum(sampled[k] for k in people)
    by_judge = sum(judged[k] for k in people) / size
    by_human = factor * sum(graded[k] for k in people) / size
    gaps = [judged[k] - seen[k] for k in people]
    spread = np.cov(gaps, [graded[k] for k in people], bias=True)
    tuned = min(max(-spread[0, 1] / spread[0, 0], 0.0), 1.0)
    correction = by_judge - factor * sum(seen[k] for k in people) / size
    return by_judge, by_human, by_human + tuned * correction, tuned


@pytest.mark.parametrize("kind", ["h1", "h2"])
@pytest.mark.parametrize("seed", range(3))
def test_label_estimates_and_errors_follow_their_definition(kind: str, seed: int) -> None:
    rows, draws = _sample(kind, seed), 60
    estimator = {"h1": stats.h1_estimates, "h2": stats.h2_estimates}[kind]
    found = estimator(**rows, draws=draws, seed=9)
    n = rows["n_people"]
    everyone = list(range(n))
    point = _by_definition(kind, rows, everyone)
    counts = stats.resample_counts(n, draws, 9).astype(int)
    again = [_by_definition(kind, rows, np.repeat(everyone, row).tolist()) for row in counts]
    without = [_by_definition(kind, rows, [k for k in everyone if k != one]) for one in everyone]
    assert found.judge_weight == pytest.approx(point[3])
    for place, name in enumerate(("judge_only", "human_only", "combined")):
        effect = getattr(found, name)
        redraws = np.array([row[place] for row in again])
        assert effect.estimate == pytest.approx(point[place])
        assert effect.draws == pytest.approx(redraws)
        left_out = np.array([row[place] for row in without])
        if kind == "h2":
            jackknife = math.sqrt((n - 1) / n * ((left_out - left_out.mean()) ** 2).sum())
            assert effect.standard_error == pytest.approx(max(redraws.std(), jackknife))
        elif name != "judge_only":
            tied = np.isclose(redraws, point[place], rtol=0, atol=1e-9)
            below = ((redraws < point[place]) & ~tied).sum() + tied.sum() / 2
            assert effect.bias == pytest.approx(NormalDist().inv_cdf(below / draws))
            away = left_out.mean() - left_out
            assert effect.acceleration == pytest.approx(
                (away**3).sum() / (6 * (away**2).sum() ** 1.5)
            )


def test_the_h2_error_is_the_larger_of_two_and_each_can_be_it() -> None:
    larger = set()
    for seed in range(12):
        rows = _sample("h2", seed)
        found = stats.h2_estimates(**rows, draws=60, seed=9).combined
        assert found.standard_error is not None
        larger.add(found.standard_error > float(found.draws.std()) * (1 + 1e-9))
    assert larger == {True, False}


def test_the_weight_of_the_judge_stays_between_0_and_1() -> None:
    """A judge who is always wrong gets no weight; one who says too little gets at most 1."""
    person, drawn = np.arange(12), np.arange(12) < 6
    human = np.where(drawn, np.arange(12) % 2, NAN).astype(float)

    def weight(judge: Any) -> stats.LabelEstimates:
        return stats.h2_estimates(person, judge, human, np.full(12, 0.5), 12, 100, 1, drawn=drawn)

    wrong = weight(1.0 - np.arange(12) % 2)
    assert wrong.judge_weight == 0.0
    assert wrong.combined.estimate == wrong.human_only.estimate
    timid = weight(0.2 * (np.arange(12) % 2))
    assert timid.judge_weight == 1.0


def test_a_redraw_equal_to_the_estimate_but_for_rounding_is_a_tie() -> None:
    """4 of 10 below, 4 the same but for the last bits, 2 above: 4 + 4/2 = 6 of 10.

    Which way the last bits fall depends on the processor, so they may not move a bound. A
    redraw that is a billionth away is not a tie.
    """
    point, just_below, just_above = 0.3, math.nextafter(0.3, 0), 0.1 + 0.2
    assert just_below < point < just_above
    leave_one_out = np.array([0.2, 0.3, 0.4])

    def bias(middle: list[float]) -> float:
        redraws = np.array([0.1] * 4 + middle + [0.5] * 2)
        return stats._skew(point, redraws, leave_one_out)[0]

    for same in (point, just_below, just_above):
        assert bias([same] * 4) == pytest.approx(NormalDist().inv_cdf(0.6))
    assert bias([0.3 - 1e-9] * 4) == pytest.approx(NormalDist().inv_cdf(0.8))
    assert bias([0.3 + 1e-9] * 4) == pytest.approx(NormalDist().inv_cdf(0.4))
