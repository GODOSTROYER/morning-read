"""Intervals, weighted estimates and the release verdict (docs/EVAL_PLAN.md sections 2 to 5).

Pure functions over arrays. Every random draw comes from a seed passed in. This module imports
only numpy and the standard library; a test enforces that.

Shapes: ``n`` people, ``C`` companies, ``G`` grid points, ``R`` bootstrap draws. An effect is new
policy minus old policy, per person-week.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import NormalDist
from typing import Any, Final

import numpy as np
import numpy.typing as npt

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]
Seed = int | Sequence[int]

SHIP = "SHIP"
BLOCK = "BLOCK"
NOT_ENOUGH = "NOT ENOUGH EVIDENCE"
NO_CHANGE = "NO CHANGE"

VERDICT_SOURCES = ("code", "full")
"""Label sources a verdict or a secondary label may rest on."""

_ROUNDING = 1e-12


# --- Bootstrap -----------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Effect:
    """A point estimate with its bootstrap draws. Bounds are percentiles of the draws.

    Two kinds of label estimate differ. ``bias`` and ``acceleration`` move the percentiles to
    allow for a skewed rate (the standard BCa correction, used for H1). ``standard_error``,
    when given, replaces the percentiles by the estimate plus or minus normal multiples of it
    (used for H2, where a handful of non-zero labels makes the percentiles too narrow).

    ``no_interval`` is the reason why there is no honest interval, for example because every
    human grade is the same. Asking such an effect for a bound raises ValueError, so check it
    first and print the reason instead.
    """

    estimate: float
    draws: Floats
    method: str
    bias: float = 0.0
    acceleration: float = 0.0
    standard_error: float | None = None
    no_interval: str | None = None

    def _require_interval(self) -> None:
        if self.no_interval is not None:
            raise ValueError(f"no interval: {self.no_interval}")

    def _percentile(self, level: float) -> float:
        if self.bias == 0.0 and self.acceleration == 0.0:
            return level
        normal = NormalDist()
        shifted = self.bias + normal.inv_cdf(level)
        return normal.cdf(self.bias + shifted / (1.0 - self.acceleration * shifted))

    def bound(self, level: float) -> float:
        self._require_interval()
        if self.standard_error is not None:
            return self.estimate + NormalDist().inv_cdf(level) * self.standard_error
        return float(np.quantile(self.draws, self._percentile(level)))

    def interval(self, level: float = 0.95) -> tuple[float, float]:
        self._require_interval()
        tail = (1.0 - level) / 2.0
        if self.standard_error is not None:
            return self.bound(tail), self.bound(1.0 - tail)
        levels = [self._percentile(tail), self._percentile(1.0 - tail)]
        low, high = np.quantile(self.draws, levels)
        return float(low), float(high)

    def width(self, level: float = 0.95) -> float:
        low, high = self.interval(level)
        return high - low


def resample_counts(n: int, draws: int, seed: Seed) -> Floats:
    """``[draws, n]``: how often each of ``n`` units appears in each resample of size ``n``."""
    if n < 1 or draws < 1:
        raise ValueError("need at least one unit and one draw")
    picks = np.random.default_rng(seed).integers(0, n, size=(draws, n))
    picks += np.arange(draws)[:, None] * n
    counts = np.bincount(picks.ravel(), minlength=draws * n).reshape(draws, n)
    return counts.astype(np.float64)


def bootstrap_people(values: Floats, people: Floats) -> Effect:
    """Bootstrap A: the mean of one value per person. ``people`` comes from resample_counts.

    Passing the same ``people`` for several outcomes, or for two policies, pairs the draws.
    """
    values = np.asarray(values, dtype=np.float64)
    n = len(values)
    return Effect(float(values.sum() / n), people @ values / n, "bootstrap_person")


def bootstrap_people_companies(by_company: Floats, people: Floats, companies: Floats) -> Effect:
    """Bootstrap B: people and companies resampled independently, their counts multiplied.

    ``by_company`` is ``[n, C]``. Include every company in the panel, also those with no
    change: leaving them out makes the interval too narrow.
    """
    by_company = np.asarray(by_company, dtype=np.float64)
    n = by_company.shape[0]
    totals = np.einsum("rc,rc->r", people @ by_company, companies)
    return Effect(float(by_company.sum() / n), totals / n, "bootstrap_person_company")


def wider(a: Effect, b: Effect, level: float = 0.95) -> Effect:
    """The one with the wider two-sided interval; ``a`` on a tie. Its draws give all bounds."""
    return b if b.width(level) > a.width(level) else a


def wider_bootstrap(by_company: Floats, people: Floats, companies: Floats) -> Effect:
    """The interval used for ``d_bad`` and ``d_good``: the wider of bootstraps A and B."""
    return wider(
        bootstrap_people(np.asarray(by_company, dtype=np.float64).sum(axis=1), people),
        bootstrap_people_companies(by_company, people, companies),
    )


def bootstrap_ratio(numerator: Floats, denominator: Floats, people: Floats) -> Effect:
    """A ratio of totals over people, for example bad sends over sends.

    Draws whose denominator is zero have no ratio and are left out.
    """
    numerator = np.asarray(numerator, dtype=np.float64)
    denominator = np.asarray(denominator, dtype=np.float64)
    if denominator.sum() == 0:
        raise ValueError("the denominator is zero for everyone")
    top, bottom = people @ numerator, people @ denominator
    kept = bottom != 0
    return Effect(
        float(numerator.sum() / denominator.sum()), top[kept] / bottom[kept], "bootstrap_person"
    )


def empty_streak(sends: npt.ArrayLike, run: int = 3) -> npt.NDArray[np.bool_]:
    """For ``[people, mornings]`` send counts: who has ``run`` or more empty mornings in a row."""
    empty = np.asarray(sends) == 0
    streak = np.zeros(empty.shape[0], dtype=np.int64)
    found = np.zeros(empty.shape[0], dtype=np.bool_)
    for morning in range(empty.shape[1]):
        streak = np.where(empty[:, morning], streak + 1, 0)
        found |= streak >= run
    return found


def employers_with_changes(*by_company: Floats) -> int:
    """How many employers carry any changed job, over one or more ``[people, C]`` tables.

    Print it beside a verdict. Bootstrap B redraws employers, and up to three given employers
    are all missing from more than 2.5% of draws, so harm that comes from three employers or
    fewer cannot fire B2 or B3 however large it is.
    """
    carries = np.zeros(np.asarray(by_company[0]).shape[1], dtype=np.bool_)
    for table in by_company:
        carries |= (np.asarray(table) != 0).any(axis=0)
    return int(carries.sum())


def leave_one_company_out(by_company: Floats) -> tuple[float, float]:
    """Lowest and highest mean effect when any one company is left out."""
    by_company = np.asarray(by_company, dtype=np.float64)
    n = by_company.shape[0]
    means = (by_company.sum() - by_company.sum(axis=0)) / n
    return float(means.min()), float(means.max())


def leave_one_morning_out(by_morning: Floats) -> tuple[float, float]:
    """Lowest and highest mean effect when any one morning is left out.

    ``by_morning`` is ``[n, mornings]``. The rest is scaled up to a full week, so the range is
    in the same unit as the effect.
    """
    mornings = np.asarray(by_morning).shape[1]
    low, high = leave_one_company_out(by_morning)
    scale = mornings / (mornings - 1)
    return low * scale, high * scale


# --- Recalibrated comparison ---------------------------------------------------------------


def risk_control_index(loss_sums: Floats, n: int, alpha: float) -> Ints:
    """Conformal risk control for many resamples at once.

    ``loss_sums`` is ``[R, G]``: summed losses of ``n`` people at each grid point, strict to
    loose. Returns the last position before the first failure, or -1 for "hold everything".
    Must agree with ``gate.choose_index``; a test checks this.
    """
    fails = (loss_sums + 1.0) / (n + 1.0) > alpha + _ROUNDING
    first = np.where(fails.any(axis=1), fails.argmax(axis=1), loss_sums.shape[1])
    return np.asarray(first - 1, dtype=np.int64)


@dataclass(frozen=True, eq=False)
class NestedResult:
    """Effects when each policy gets its own threshold. Index -1 means "hold everything"."""

    effects: dict[str, Effect]
    old_index: int
    new_index: int


def nested_bootstrap(
    old_losses: Floats,
    new_losses: Floats,
    outcomes: Mapping[str, tuple[Floats, Floats]],
    alpha: float,
    draws: int,
    seed: int,
) -> NestedResult:
    """Interval for the recalibrated effect.

    Each draw resamples calibration people (the same people for both policies), chooses both
    thresholds again, then resamples evaluation people. ``*_losses`` are ``[calibration people,
    G]``; each outcome is a pair ``(old, new)`` of ``[evaluation people, G]`` counts of distinct
    openings sent in the week at each grid point. An opening sent by both policies cancels.
    """
    n_cal = old_losses.shape[0]
    if new_losses.shape != old_losses.shape:
        raise ValueError("both policies need the same calibration people and grid")
    cal = resample_counts(n_cal, draws, (seed, 0))
    one = np.ones((1, n_cal))
    old_at = risk_control_index(cal @ old_losses, n_cal, alpha)
    new_at = risk_control_index(cal @ new_losses, n_cal, alpha)
    old_index = int(risk_control_index(one @ old_losses, n_cal, alpha)[0])
    new_index = int(risk_control_index(one @ new_losses, n_cal, alpha)[0])
    rows = np.arange(draws)
    effects: dict[str, Effect] = {}
    evaluation: Floats | None = None
    for name, (old, new) in outcomes.items():
        n = old.shape[0]
        if evaluation is None:
            evaluation = resample_counts(n, draws, (seed, 1))
        hold = np.zeros((n, 1))
        old_padded = np.hstack([old, hold])  # column -1 is "hold everything"
        new_padded = np.hstack([new, hold])
        totals = (evaluation @ new_padded)[rows, new_at] - (evaluation @ old_padded)[rows, old_at]
        point = (new_padded[:, new_index].sum() - old_padded[:, old_index].sum()) / n
        effects[name] = Effect(float(point), totals / n, "nested_bootstrap")
    return NestedResult(effects, old_index, new_index)


# --- Proportions ---------------------------------------------------------------------------


def wilson(successes: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for a proportion."""
    if n <= 0 or not 0 <= successes <= n:
        raise ValueError("need 0 <= successes <= n and n > 0")
    z = NormalDist().inv_cdf(0.5 + level / 2.0)
    share = successes / n
    centre = share + z * z / (2 * n)
    spread = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    low = 0.0 if successes == 0 else (centre - spread) / scale
    high = 1.0 if successes == n else (centre + spread) / scale
    return low, high


def zero_upper_bound(n: int, level: float = 0.95) -> float:
    """Exact one-sided upper bound on a rate when 0 of ``n`` were seen."""
    if n <= 0:
        raise ValueError("n must be positive")
    return float(1.0 - (1.0 - level) ** (1.0 / n))


# --- p-values ------------------------------------------------------------------------------


def p_above(effect: Effect, value: float) -> float:
    """One-sided bootstrap p-value for "the mean is above ``value``"."""
    return float((1 + np.count_nonzero(effect.draws <= value)) / (len(effect.draws) + 1))


def p_below(effect: Effect, value: float) -> float:
    """One-sided bootstrap p-value for "the mean is below ``value``"."""
    return float((1 + np.count_nonzero(effect.draws >= value)) / (len(effect.draws) + 1))


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm-adjusted p-values, in the order given, each at most 1."""
    adjusted = [0.0] * len(p_values)
    running = 0.0
    for rank, index in enumerate(sorted(range(len(p_values)), key=lambda i: p_values[i])):
        running = max(running, (len(p_values) - rank) * p_values[index])
        adjusted[index] = min(1.0, running)
    return adjusted


# --- Human labels: H1 and H2 ---------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class LabelEstimates:
    """The three published rows, and the tuning weight given to the judge in ``combined``.

    ``drawn``, ``returned`` and ``lost`` count rows (mornings for H1, pairs for H2). Print them
    beside every result: ``lost`` rows were drawn for grading and never came back.
    """

    judge_only: Effect
    human_only: Effect
    combined: Effect
    judge_weight: float
    drawn: int
    returned: int
    lost: int


USE_RETURNED: Final = "use_returned"
"""The one rule for lost grades (EVAL_PLAN 2.4): use the returned grades only, with their weights
rescaled so that they stand for all the drawn ones, within each sampling stratum. It treats a
lost grade as missing at random within its stratum."""


def _returned_grades(
    human: Floats,
    inclusion: npt.ArrayLike,
    drawn: npt.ArrayLike,
    lost_grades: str | None,
    strata: npt.ArrayLike | None,
) -> tuple[Floats, tuple[int, int, int]]:
    """Inclusion probabilities after any loss, and the numbers drawn, returned and lost.

    A grade that was asked for and never came back is not the same as a row nobody was asked
    about. Counted as the second it would add nothing to the total, as if it were good. So it
    raises, unless the caller names ``USE_RETURNED``.
    """
    asked = np.asarray(drawn, dtype=np.bool_)
    chance = np.array(inclusion, dtype=np.float64)
    if asked.shape != human.shape:
        raise ValueError("drawn needs one entry per row")
    if lost_grades not in (None, USE_RETURNED):
        raise ValueError(f"unknown rule for lost grades: {lost_grades!r}")
    back = ~np.isnan(human)
    if (~asked & back).any():
        raise ValueError("a row has a grade but was not drawn")
    if np.any(~(chance[asked] > 0)) or np.any(chance[asked] > 1):
        raise ValueError("inclusion probabilities must be in (0, 1]")
    counts = int(asked.sum()), int(back.sum()), int((asked & ~back).sum())
    if not counts[2]:
        return chance, counts
    if lost_grades is None:
        raise ValueError(
            f"{counts[2]} of {counts[0]} drawn rows have no grade: a lost grade is never good, "
            "so name the rule for them"
        )
    groups = np.zeros(len(human), dtype=np.int64) if strata is None else np.asarray(strata)
    if groups.shape != human.shape:
        raise ValueError("strata needs one entry per row")
    for group in np.unique(groups[asked]):
        ours = asked & (groups == group)
        if not (ours & back).any():
            raise ValueError(f"no grade came back for stratum {group}")
        # The returned weights must add up to what all the drawn ones added up to.
        chance[ours] *= (1.0 / chance[ours & back]).sum() / (1.0 / chance[ours]).sum()
    return chance, counts


def _label_estimates(
    person: Ints,
    judge: Floats,
    human: Floats,
    inclusion: Floats,
    n_people: int,
    units_per_person: float,
    frame: Floats,
    drawn: Floats,
    draws: int,
    seed: Seed,
    is_rate: bool,
    counts: tuple[int, int, int],
) -> LabelEstimates:
    """Weighted, power-tuned prediction-powered inference with a person-clustered bootstrap.

    The estimate is ``mean(w * judge) + weighted mean(human - w * judge)``. ``frame`` and
    ``drawn`` hold each person's first-stage units (people for H1, pairs for H2) that could be
    drawn, and those that were drawn up to a common factor. In a resample both change, so the
    sampling fraction is worked out again; without that the interval would treat a fixed sample
    size as random. The judge's weight ``w`` is also tuned again in every resample, because
    tuning on the same few labels is itself a source of error.

    ``is_rate`` picks the interval: BCa for a rate, which is skewed, and the normal interval
    for a signed effect. Each covers better than the other in its own case. The normal interval
    takes the larger of the bootstrap and the leave-one-person-out standard error, because the
    bootstrap one is about 5% too small when the judge's weight is tuned.
    """
    labelled = ~np.isnan(human)
    if not labelled.any():
        raise ValueError("no human labels")

    def total(values: Floats, mask: npt.NDArray[np.bool_]) -> Floats:
        return np.bincount(person[mask], weights=values[mask], minlength=n_people)

    weight = np.where(labelled, 1.0 / np.where(labelled, inclusion, 1.0), 0.0)
    judge_all = total(judge, np.ones_like(labelled))
    human_weighted = total(np.where(labelled, human, 0.0) * weight, labelled)
    judge_weighted = total(judge * weight, labelled)
    gap = judge_all - judge_weighted  # has mean zero over the drawing of the sample
    fraction = float(drawn.sum() / frame.sum())

    def estimate(people: Floats) -> tuple[Floats, Floats, Floats, Floats]:
        """Judge only, humans only, combined and the judge's weight, for rows of person counts."""
        count = people.sum(axis=1)
        size = count * units_per_person
        factor = (people @ frame) / (people @ drawn) * fraction
        by_judge = people @ judge_all / size
        by_human = factor * (people @ human_weighted) / size
        mean_gap = people @ gap / count
        variance = people @ gap**2 / count - mean_gap**2
        shared = people @ (gap * human_weighted) / count
        shared = shared - mean_gap * (people @ human_weighted / count)
        usable = variance > _ROUNDING
        tuned = np.divide(-shared, variance, out=np.zeros_like(variance), where=usable)
        tuned = np.clip(tuned, 0.0, 1.0)
        correction = by_judge - factor * (people @ judge_weighted) / size
        return by_judge, by_human, by_human + tuned * correction, tuned

    people = resample_counts(n_people, draws, seed)
    usable = people @ drawn > 0
    points = estimate(np.ones((1, n_people)))
    drawn_again = estimate(people[usable])
    others = np.ones((n_people, n_people)) - np.eye(n_people)
    left_out = estimate(others[others @ drawn > 0])

    def effect(row: int, method: str) -> Effect:
        point, again = float(points[row][0]), drawn_again[row]
        if float(again.std()) <= _ROUNDING:
            return Effect(point, again, method, no_interval=_SAME_IN_EVERY_REDRAW)
        if not is_rate:
            error = max(float(again.std()), _jackknife_error(left_out[row]))
            return Effect(point, again, method, standard_error=error)
        if row == 0:  # every morning is judged, so a plain bootstrap is enough
            return Effect(point, again, method)
        return Effect(point, again, method, *_skew(point, again, left_out[row]))

    return LabelEstimates(
        judge_only=effect(0, "bootstrap_person"),
        human_only=effect(1, "weighted_bootstrap_person"),
        combined=effect(2, "ppi_plus_plus"),
        judge_weight=float(points[3][0]),
        drawn=counts[0],
        returned=counts[1],
        lost=counts[2],
    )


_SAME_IN_EVERY_REDRAW = (
    "every redraw gives the same value, because the grades do not vary, so the bootstrap "
    "cannot show how uncertain it is"
)


def _jackknife_error(left_out: Floats) -> float:
    """Standard error from leaving out one person at a time."""
    n = len(left_out)
    return math.sqrt((n - 1) / n * float(((left_out - left_out.mean()) ** 2).sum()))


def _skew(point: float, draws: Floats, left_out: Floats) -> tuple[float, float]:
    """Bias and acceleration of the BCa interval, from the draws and leave-one-person-out.

    A draw within ``_ROUNDING`` of the estimate is a tie and counts half. Such draws are equal to
    it in exact arithmetic, and their last bits differ from one processor to another.
    """
    tied = np.abs(draws - point) <= _ROUNDING
    below = np.count_nonzero((draws < point) & ~tied) + 0.5 * np.count_nonzero(tied)
    share = min(max(below / len(draws), 1.0 / len(draws)), 1.0 - 1.0 / len(draws))
    distance = left_out.mean() - left_out
    spread = float((distance**2).sum()) ** 1.5
    acceleration = float((distance**3).sum()) / (6.0 * spread) if spread > 0 else 0.0
    return NormalDist().inv_cdf(share), acceleration


def h1_estimates(
    person: npt.ArrayLike,
    judge: npt.ArrayLike,
    human: npt.ArrayLike,
    inclusion: npt.ArrayLike,
    n_people: int,
    draws: int,
    seed: Seed,
    mornings: int = 5,
    *,
    drawn: npt.ArrayLike,
    lost_grades: str | None = None,
    strata: npt.ArrayLike | None = None,
) -> LabelEstimates:
    """H1: the bad-morning rate from whole labelled mornings.

    One row per NON-EMPTY person-morning. ``judge`` is 1 if the judge calls any job in it bad,
    ``human`` the same for people, NaN if the morning was not drawn, and ``inclusion`` its
    chance of being drawn. Empty mornings are known zeros: they are in the denominator,
    ``n_people * mornings``, and need no row. ``drawn`` marks the mornings that were drawn; a
    drawn morning without a grade raises ValueError unless ``lost_grades`` is ``USE_RETURNED``.
    Pass ``inclusion`` as drawn, not corrected for the loss. ``strata`` names each row's sampling
    stratum; the plan's own design has none.
    """
    who = np.asarray(person, dtype=np.int64)
    y = np.asarray(human, dtype=np.float64)
    chance, counts = _returned_grades(y, inclusion, drawn, lost_grades, strata)
    frame = (np.bincount(who, minlength=n_people) > 0).astype(np.float64)
    in_sample = np.bincount(who[~np.isnan(y)], minlength=n_people).astype(np.float64)
    return _label_estimates(
        who, np.asarray(judge, dtype=np.float64), y, chance,
        n_people, mornings, frame, in_sample, draws, seed, True, counts,
    )  # fmt: skip


def h2_estimates(
    person: npt.ArrayLike,
    judge: npt.ArrayLike,
    human: npt.ArrayLike,
    inclusion: npt.ArrayLike,
    n_people: int,
    draws: int,
    seed: Seed,
    *,
    drawn: npt.ArrayLike,
    lost_grades: str | None = None,
    strata: npt.ArrayLike | None = None,
) -> LabelEstimates:
    """H2: an effect per person-week from labelled changed pairs.

    One row per changed pair. ``judge`` and ``human`` are signed: for ``d_bad``, +1 for a bad
    job added, -1 for a bad job removed, 0 for a good one. ``human`` is NaN if not drawn.
    ``drawn`` marks the rows that were drawn; ``lost_grades`` and
    ``strata`` work as in :func:`h1_estimates`.
    """
    who = np.asarray(person, dtype=np.int64)
    y = np.asarray(human, dtype=np.float64)
    chance, counts = _returned_grades(y, inclusion, drawn, lost_grades, strata)
    frame = np.bincount(who, minlength=n_people).astype(np.float64)
    labelled = ~np.isnan(y)
    # Weighted, so that pairs drawn with different chances still add up to the frame.
    in_sample = np.bincount(who[labelled], weights=1.0 / chance[labelled], minlength=n_people)
    return _label_estimates(
        who, np.asarray(judge, dtype=np.float64), y, chance,
        n_people, 1.0, frame, in_sample, draws, seed, False, counts,
    )  # fmt: skip


# --- Agreement -----------------------------------------------------------------------------


def quadratic_kappa(a: npt.ArrayLike, b: npt.ArrayLike, categories: int = 4) -> float:
    """Quadratic-weighted kappa for grades ``0 .. categories - 1``.

    NaN when chance disagreement is zero, which means both raters gave one same grade
    throughout and agreement beyond chance is undefined.
    """
    first, second = np.asarray(a, dtype=np.int64), np.asarray(b, dtype=np.int64)
    if first.shape != second.shape or first.size == 0:
        raise ValueError("need two equal, non-empty lists of grades")
    table = np.zeros((categories, categories))
    np.add.at(table, (first, second), 1.0)
    table /= table.sum()
    steps = np.arange(categories, dtype=np.float64)
    cost = (steps[:, None] - steps[None, :]) ** 2
    chance = float((cost * np.outer(table.sum(axis=1), table.sum(axis=0))).sum())
    return float("nan") if chance == 0 else 1.0 - float((cost * table).sum()) / chance


def krippendorff_alpha(ratings: npt.ArrayLike) -> float:
    """Krippendorff's alpha, ordinal. ``ratings`` is ``[raters, units]``, NaN where missing.

    Units with fewer than two ratings are ignored. NaN when every rating is the same.
    """
    data = np.asarray(ratings, dtype=np.float64)
    values = np.unique(data[~np.isnan(data)])
    counts = np.stack([(data == value).sum(axis=0) for value in values], axis=1).astype(np.float64)
    counts = counts[counts.sum(axis=1) >= 2]
    if counts.size == 0:
        raise ValueError("no unit has two ratings")
    per_unit = counts.sum(axis=1)
    pairs = np.einsum("uv,uw,u->vw", counts, counts, 1.0 / (per_unit - 1.0))
    pairs -= np.diag((counts / (per_unit - 1.0)[:, None]).sum(axis=0))
    margins = pairs.sum(axis=1)
    middle = np.cumsum(margins) - margins / 2.0  # mid-rank of each value
    distance = (middle[:, None] - middle[None, :]) ** 2
    observed = float((pairs * distance).sum()) / margins.sum()
    expected = float((np.outer(margins, margins) * distance).sum())
    expected /= margins.sum() * (margins.sum() - 1.0)
    return float("nan") if expected == 0 else 1.0 - observed / expected


# --- Judge error ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CorrectedRange:
    """The bad-morning rate "if the judge errs as it did on planted pairs"."""

    low: float
    high: float
    draws_used: int
    draws_skipped: int


def corrected_range(
    person: npt.ArrayLike,
    morning: npt.ArrayLike,
    judged_bad: npt.ArrayLike,
    plainly_bad: npt.ArrayLike,
    n_people: int,
    bad_caught: tuple[int, int],
    good_passed: tuple[int, int],
    draws: int,
    seed: int,
    mornings: int = 5,
    level: float = 0.95,
) -> CorrectedRange | None:
    """The corrected range of EVAL_PLAN section 2.3, or None if every draw was skipped.

    One row per sent job. ``plainly_bad`` jobs are certain and ``judged_bad`` is ignored for
    them. ``bad_caught`` and ``good_passed`` are ``(right, total)`` on the clear planted set.
    Draws with sensitivity + specificity at or below 1 are skipped and counted.
    """
    who = np.asarray(person, dtype=np.int64)
    day = np.asarray(morning, dtype=np.int64)
    plain = np.asarray(plainly_bad, dtype=np.bool_)
    called_bad = np.asarray(judged_bad, dtype=np.bool_) & ~plain
    called_good = ~plain & ~called_bad
    cell = who * mornings + day
    cells = n_people * mornings
    n_plain, n_bad, n_good = (
        np.bincount(cell[mask], minlength=cells) for mask in (plain, called_bad, called_good)
    )

    rng = np.random.default_rng((seed, 0))
    sens = rng.beta(bad_caught[0] + 0.5, bad_caught[1] - bad_caught[0] + 0.5, size=draws)
    spec = rng.beta(good_passed[0] + 0.5, good_passed[1] - good_passed[0] + 0.5, size=draws)
    keep = sens + spec > 1.0
    if not keep.any():
        return None
    sens, spec = sens[keep], spec[keep]
    people = resample_counts(n_people, draws, (seed, 1))[keep]

    per_person = np.arange(cells) // mornings
    bad_calls = people @ np.bincount(per_person, weights=n_bad, minlength=n_people)
    calls = people @ np.bincount(per_person, weights=n_bad + n_good, minlength=n_people)
    observed = np.divide(bad_calls, calls, out=np.zeros_like(calls), where=calls > 0)
    share = np.clip((observed + spec - 1.0) / (sens + spec - 1.0), 0.0, 1.0)

    def posterior(if_bad: Floats, if_good: Floats) -> Floats:
        joint = if_bad * share
        both = joint + if_good * (1.0 - share)
        return np.divide(joint, both, out=np.zeros_like(both), where=both > 0)

    bad_given_bad = posterior(sens, 1.0 - spec)
    bad_given_good = posterior(1.0 - sens, spec)

    # Mornings with the same mix of calls have the same probability, so work by mix.
    expected = people @ np.bincount(per_person, weights=n_plain > 0, minlength=n_people)
    mixes = np.unique(np.stack([n_bad, n_good], axis=1)[n_plain == 0], axis=0)
    for k_bad, k_good in mixes:
        same = (n_plain == 0) & (n_bad == k_bad) & (n_good == k_good)
        how_many = people @ np.bincount(per_person, weights=same, minlength=n_people)
        expected += how_many * (
            1.0 - (1.0 - bad_given_bad) ** int(k_bad) * (1.0 - bad_given_good) ** int(k_good)
        )
    tail = (1.0 - level) / 2.0
    low, high = np.quantile(expected / cells, [tail, 1.0 - tail])
    return CorrectedRange(float(low), float(high), int(keep.sum()), int(draws - keep.sum()))


# --- Verdict -------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class VersionInputs:
    """Effects under one coding of uncertain labels. None means that coding does not apply."""

    d_bad: Effect
    d_good: Effect
    d_empty3: Effect
    bad_morning_new: float
    bad_morning_old: float
    cannot_tell: str | None = None
    unlabelled: str | None = None


@dataclass(frozen=True)
class VersionResult:
    cannot_tell: str | None
    unlabelled: str | None
    result: str
    rules_fired: tuple[str, ...]
    reasons: tuple[str, ...]
    better: bool


@dataclass(frozen=True)
class Verdict:
    """``better`` is true only for a SHIP whose gain excludes zero in every version.

    ``rule_fired`` names one rule, as the report format requires: the first of B1 to B4 that
    fired in every version or, if none did, the first that fired in any. ``rules_fired`` lists
    every rule that fired in any version. Neither depends on the order of the versions.
    """

    result: str
    rule_fired: str | None
    reason: str
    versions: tuple[VersionResult, ...]
    better: bool = False
    rules_fired: tuple[str, ...] = ()


def required_versions(
    rule: Mapping[str, Any], label_source: str, label_coverage: float
) -> list[tuple[str | None, str | None]]:
    """The ``(cannot_tell, unlabelled)`` codings that must be supplied."""
    if label_source not in VERDICT_SOURCES:
        raise ValueError(f"no verdict from labels of source {label_source!r}")
    uncertainty = rule["label_uncertainty"]
    if label_source != uncertainty["applies_to"]:
        return [(None, None)]
    missing: list[str | None] = [None]
    if rule["label_coverage_floor"] <= label_coverage < 1.0:
        missing = list(uncertainty["unlabelled"])
    return [(coding, case) for coding in uncertainty["cannot_tell"] for case in missing]


def _check_inputs(
    label_source: str,
    label_coverage: float,
    counts: Mapping[str, int],
    versions: Sequence[VersionInputs],
) -> None:
    """Refuse impossible inputs. A NaN fails every comparison, so it could pass for no harm."""
    if label_source not in VERDICT_SOURCES:
        raise ValueError(f"no verdict from labels of source {label_source!r}")
    if not 0.0 <= label_coverage <= 1.0:
        raise ValueError(f"label coverage must be in [0, 1], not {label_coverage}")
    for name, count in counts.items():
        if not (count >= 0 and math.isfinite(count)):
            raise ValueError(f"{name} must be a count, not {count}")
    for inputs in versions:
        for name in ("d_bad", "d_good", "d_empty3"):
            effect: Effect = getattr(inputs, name)
            if not (
                math.isfinite(effect.estimate)
                and len(effect.draws) > 0
                and np.isfinite(effect.draws).all()
            ):
                raise ValueError(f"{name} has a missing or infinite value")
            error = 0.0 if effect.standard_error is None else effect.standard_error
            if not (
                math.isfinite(effect.bias)
                and math.isfinite(effect.acceleration)
                and 0.0 <= error < math.inf
            ):
                raise ValueError(f"{name} has an impossible error or correction")
        for name in ("bad_morning_new", "bad_morning_old"):
            if not 0.0 <= getattr(inputs, name) <= 1.0:
                raise ValueError(f"{name} must be in [0, 1]")


def _check_codings(
    rule: Mapping[str, Any],
    label_source: str,
    label_coverage: float,
    versions: Sequence[VersionInputs],
) -> None:
    needed = required_versions(rule, label_source, label_coverage)
    given = [(inputs.cannot_tell, inputs.unlabelled) for inputs in versions]
    if sorted(given, key=str) != sorted(needed, key=str):
        raise ValueError(f"label codings needed: {needed}; given: {given}")


def _blocks(rule: Mapping[str, Any], inputs: VersionInputs, rule_breaks: int) -> tuple[str, ...]:
    block = rule["block"]
    fired = []
    if rule_breaks > block["B1"]["above"]:
        fired.append("B1")
    if inputs.d_bad.bound(block["B2"]["bound"]) > block["B2"]["above"]:
        fired.append("B2")
    if inputs.d_good.bound(block["B3"]["bound"]) < block["B3"]["below"]:
        fired.append("B3")
    if (
        inputs.d_empty3.estimate >= block["B4"]["estimate_at_least"] - _ROUNDING
        and inputs.d_empty3.bound(block["B4"]["bound"]) > block["B4"]["above"]
    ):
        fired.append("B4")
    return tuple(fired)


def _unmet_ship_conditions(rule: Mapping[str, Any], inputs: VersionInputs) -> tuple[str, ...]:
    ship = rule["ship"]
    unmet = []
    if inputs.d_bad.bound(ship["d_bad"]["bound"]) > ship["d_bad"]["at_most"] + _ROUNDING:
        unmet.append("bad jobs could rise by more than the margin")
    if inputs.d_good.bound(ship["d_good"]["bound"]) < ship["d_good"]["at_least"] - _ROUNDING:
        unmet.append("good jobs could fall by more than the margin")
    if inputs.d_empty3.estimate >= ship["d_empty3"]["estimate_below"] - _ROUNDING:
        unmet.append("too many more people have three empty mornings in a row")
    limit = ship["bad_morning"]
    old, new = inputs.bad_morning_old, inputs.bad_morning_new
    allowed = limit["estimate_at_most"]
    if old > limit["or_no_higher_than_old_if_old_above"] + _ROUNDING:
        allowed = max(allowed, old)
    if new > allowed + _ROUNDING:
        unmet.append("mornings with a bad job are above the stated risk")
    return tuple(unmet)


def _version_result(
    rule: Mapping[str, Any], inputs: VersionInputs, rule_breaks: int
) -> VersionResult:
    fired = _blocks(rule, inputs, rule_breaks)
    better = False
    reasons: tuple[str, ...] = ()
    if fired:
        result = BLOCK
    else:
        reasons = _unmet_ship_conditions(rule, inputs)
        result = NOT_ENOUGH if reasons else SHIP
        level = rule["intervals"]["level"]
        better = result == SHIP and (
            inputs.d_bad.interval(level)[1] < 0 or inputs.d_good.interval(level)[0] > 0
        )
    return VersionResult(inputs.cannot_tell, inputs.unlabelled, result, fired, reasons, better)


def verdict(
    rule: Mapping[str, Any],
    *,
    changed_openings: int,
    rule_breaks: int,
    label_source: str,
    label_coverage: float,
    versions: Sequence[VersionInputs],
) -> Verdict:
    """The release verdict of EVAL_PLAN section 5.4, for the fixed comparison.

    ``rule`` is the content of ``evals/verdict_rule.yaml``. ``rule_breaks`` counts rule breaks
    under the new policy. ``versions`` holds one entry for each coding in required_versions;
    it may be empty when there is no change or label coverage is below the floor. Impossible
    inputs raise ValueError; they never reach a result.
    """
    _check_inputs(
        label_source,
        label_coverage,
        {"changed_openings": changed_openings, "rule_breaks": rule_breaks},
        versions,
    )
    if changed_openings == 0:
        return Verdict(NO_CHANGE, None, "no job was sent by one version and not the other", ())
    floor = rule["label_coverage_floor"]
    if label_coverage < floor:
        reason = f"label coverage is below {floor:.0%}"
        if rule_breaks > rule["block"]["B1"]["above"]:
            reason += f"; the new version also breaks a rule {rule_breaks} times"
        return Verdict(NOT_ENOUGH, None, reason, ())
    _check_codings(rule, label_source, label_coverage, versions)

    results = tuple(_version_result(rule, inputs, rule_breaks) for inputs in versions)
    outcomes = {version.result for version in results}
    if len(outcomes) > 1:
        return Verdict(rule["label_uncertainty"]["on_disagreement"], None,
                       _why_versions_differ(results), results)  # fmt: skip
    result = outcomes.pop()
    if result == BLOCK:
        shared = [
            name
            for name in rule["block"]
            if all(name in version.rules_fired for version in results)
        ]
        fired = tuple(
            name
            for name in rule["block"]
            if any(name in version.rules_fired for version in results)
        )
        first = shared[0] if shared else fired[0]
        reason = "a rule break" if first == "B1" else "measurable harm"
        if not shared:
            reason += f", by different rules under different codings ({', '.join(fired)})"
        return Verdict(BLOCK, first, reason, results, rules_fired=fired)
    if result == SHIP:
        better = all(version.better for version in results)
        return Verdict(SHIP, None, "harm, if any, is within the allowed margin", results, better)
    reasons = list(dict.fromkeys(reason for version in results for reason in version.reasons))
    return Verdict(NOT_ENOUGH, None, "; ".join(reasons), results)


def _why_versions_differ(results: Sequence[VersionResult]) -> str:
    """Name the uncertain labels that change the result."""
    parts = []
    by_missing: dict[str | None, set[str]] = {}
    by_coding: dict[str | None, set[str]] = {}
    for version in results:
        by_missing.setdefault(version.unlabelled, set()).add(version.result)
        by_coding.setdefault(version.cannot_tell, set()).add(version.result)
    if any(len(found) > 1 for found in by_missing.values()):
        parts.append("codings disagree")
    if any(len(found) > 1 for found in by_coding.values()):
        parts.append("missing labels could change the result")
    return "; ".join(parts)


# --- Secondary policies --------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class SecondaryInputs:
    rule_breaks: int
    label_source: str
    label_coverage: float
    versions: Sequence[VersionInputs]


@dataclass(frozen=True)
class SecondaryResult:
    """``harm_p`` and ``within_p`` are Holm-adjusted, the largest over the label codings."""

    label: str
    harm_p: float
    within_p: float
    reason: str


def secondary_p_values(rule: Mapping[str, Any], inputs: VersionInputs) -> tuple[float, float]:
    """The unadjusted harm and within p-values of EVAL_PLAN section 5.5."""
    block, ship = rule["block"], rule["ship"]
    streaks = 1.0
    if inputs.d_empty3.estimate >= block["B4"]["estimate_at_least"] - _ROUNDING:
        streaks = p_above(inputs.d_empty3, block["B4"]["above"])
    smallest = min(
        p_above(inputs.d_bad, block["B2"]["above"]),
        p_below(inputs.d_good, block["B3"]["below"]),
        streaks,
    )
    harm = min(1.0, rule["secondary"]["harm"]["multiplier"] * smallest)
    within = max(
        p_below(inputs.d_bad, ship["d_bad"]["at_most"]),
        p_above(inputs.d_good, ship["d_good"]["at_least"]),
    )
    return harm, within


def secondary_results(
    rule: Mapping[str, Any], policies: Mapping[str, SecondaryInputs]
) -> dict[str, SecondaryResult]:
    """Labels for the secondary policies, Holm-corrected together. Never SHIP or BLOCK.

    Pass all secondary policies at once. Holm runs once for each coding of uncertain labels; a
    policy whose labels have no such uncertainty enters each run with its single version. A
    policy whose coverage is below the floor stays in the family with p-values of 1.
    """
    settings, uncertainty = rule["secondary"], rule["label_uncertainty"]
    labels, level = settings["labels"], settings["level"]
    names = sorted(policies)
    for name in names:
        policy = policies[name]
        try:
            _check_inputs(
                policy.label_source,
                policy.label_coverage,
                {"rule_breaks": policy.rule_breaks},
                policy.versions,
            )
            if policy.label_coverage >= rule["label_coverage_floor"]:
                _check_codings(rule, policy.label_source, policy.label_coverage, policy.versions)
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error

    found: dict[str, list[str]] = {name: [] for name in names}
    harm_max = dict.fromkeys(names, 0.0)
    within_max = dict.fromkeys(names, 0.0)
    for coding in uncertainty["cannot_tell"]:
        for case in uncertainty["unlabelled"]:
            raw = []
            for name in names:
                policy = policies[name]
                pair = (1.0, 1.0)
                if policy.label_coverage >= rule["label_coverage_floor"]:
                    match = next(
                        v
                        for v in policy.versions
                        if v.cannot_tell in (coding, None) and v.unlabelled in (case, None)
                    )
                    pair = secondary_p_values(rule, match)
                raw.append(pair)
            harms = holm([pair[0] for pair in raw])
            withins = holm([pair[1] for pair in raw])
            for name, harm, within in zip(names, harms, withins, strict=True):
                harm_max[name] = max(harm_max[name], harm)
                within_max[name] = max(within_max[name], within)
                chosen = "harm" if harm <= level else "within" if within <= level else "neither"
                found[name].append(chosen)

    out = {}
    for name in names:
        policy = policies[name]
        chosen = found[name][0] if len(set(found[name])) == 1 else "neither"
        reason = {"harm": "measurable harm", "within": "both margins hold"}.get(
            chosen, "neither harm nor the margins could be shown"
        )
        if len(set(found[name])) > 1:
            reason = "uncertain labels change the result"
        if policy.label_coverage < rule["label_coverage_floor"]:
            reason = f"label coverage is below {rule['label_coverage_floor']:.0%}"
        if policy.rule_breaks > 0:
            chosen, reason = settings["rule_break"], "a rule break"
        out[name] = SecondaryResult(labels[chosen], harm_max[name], within_max[name], reason)
    return out


def margin_share(margin: float, base_per_week: float) -> float | None:
    """A margin as a share of base's jobs per person-week, or None when base sends none."""
    return None if base_per_week == 0 else abs(margin) / base_per_week
