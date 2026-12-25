"""False-verdict simulation: how often the complete check is wrong when the truth is known.

``make sim`` writes ``reports/sim.json``. Every panel redraws employers, calibration people and
evaluation people, chooses the threshold with the real ``gate``, and applies the real verdict
with every rule in ``evals/verdict_rule.yaml``. MODEL below is the generative model in words; it
is copied into the report as printed assumptions.

Run: ``python -m evals.simulate [--settings FILE] [--out FILE] [--panels N] [--workers N]``.
A settings file overrides any field of ``Settings``, so later milestones can rerun the same
code with measured variances. The result does not depend on the number of workers.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import math
import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, fields, replace
from functools import partial
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import yaml

from morning_read import gate, stats

Floats = npt.NDArray[np.float64]
Bools = npt.NDArray[np.bool_]
Ints = npt.NDArray[np.int64]

ROOT = Path(__file__).resolve().parents[1]
RULE_PATH = ROOT / "evals" / "verdict_rule.yaml"
REPORT_PATH = ROOT / "reports" / "sim.json"
MORNINGS, SLOTS = 5, 3
WEEK = MORNINGS * SLOTS
PROMISE_PARTS = 5  # of 4,000 new people each, to measure one threshold's true rate

MODEL = {
    "people": (
        "Each person has five mornings of three filled slate slots. People differ in a part of "
        "job quality the score sees and in a part it does not see."
    ),
    "employers": (
        "Every slate job belongs to one of a fixed number of employers of unequal size, shared by "
        "all people in the panel and redrawn for each panel. Employers also differ in a part the "
        "score sees and a part it does not see. Those shared parts make bad jobs cluster."
    ),
    "risk_score": (
        "The score is the chance of a bad job given only the visible part, so it is roughly "
        "calibrated on average and wrong for particular employers and people."
    ),
    "change_harmless": (
        "The new policy swaps some slate jobs for other jobs drawn from the same distribution. "
        "How much each employer is touched varies between employers, and swapped-in jobs are "
        "better at some employers and worse at others. Both average to nothing over employers, so "
        "the true mean effect on bad and on good jobs sent is exactly zero at every threshold."
    ),
    "change_bad_at_margin": (
        "On top of harmless swaps, some jobs the old policy holds are replaced by truly bad jobs "
        "scored under the threshold. The rate is worked out for each panel, after its threshold "
        "is chosen, from the exact chance that a job is held, so the mean effect over people and "
        "employers is exactly the margin whatever the threshold. No good job is lost, which is "
        "the hardest case for a false SHIP on bad jobs."
    ),
    "change_good_at_margin": (
        "On top of harmless swaps, some truly good jobs the old policy sends are replaced by jobs "
        "scored above the threshold. The rate comes from the exact chance (numerical integration) "
        "that a job is sent and good at the chosen threshold, so the mean effect is exactly the "
        "margin whatever the threshold. The mean effect on bad jobs is zero."
    ),
    "harm_by_employer": (
        "Added harm falls unevenly on employers, with an intensity of mean one drawn for each. "
        "The stated effect is therefore the mean over employers as well as people; in one panel "
        "the harm at its own employers can be smaller or larger."
    ),
    "changed_jobs": (
        "Changed jobs per person-week counts jobs sent under one policy and not the other. The "
        "swap rate is fixed for each case from the average share of slots sent in pilot panels."
    ),
    "labels": (
        "Labels are the truth, except that a random share of pairs is cannot_tell. Calibration "
        "counts those as bad, as for full labels. Label coverage is 100% and there are no rule "
        "breaks, so rule B1 and the missing-label versions are never used here."
    ),
    "verdict": (
        "The complete rule on the fixed comparison: B2 to B4, both margins, the empty-streak and "
        "bad-morning conditions, the wider of bootstraps A and B, and agreement of both codings."
    ),
    "judge_errors": (
        "The main cases assume that every grade is the truth. Extra cases use the lowest judge "
        "quality that EVAL_PLAN 2.3 accepts for full-label verdicts: it catches 51 of 60 bad jobs "
        "and passes 57 of 60 good ones, with independent errors, one grade for each pair, in "
        "calibration and evaluation alike. They are published and decide no gate."
    ),
    "empty_at_margin": (
        "An extra case for the third limit. On top of harmless swaps, some people without three "
        "empty mornings in a row get three, because every job on those mornings is held. The "
        "chance comes from 4,000 reference people for each panel: on average 5 in 100 more. They "
        "also lose those mornings' good jobs, so BLOCK is likelier than from empty mornings "
        "alone. Published, never a gate."
    ),
    "threshold_promise": (
        "For each of many drawn sets of employers and calibration people, the threshold is "
        "chosen as usual and its true bad-morning rate is measured on 20,000 new people with the "
        "same employers. Uncertain grades count as bad, as they do in calibration. Because "
        "20,000 is finite, each measured rate has an error of about 0.2 points."
    ),
    "secondary": (
        "Three harmless changes on the same people and slates, judged together by the secondary "
        "rule as it stands. Any label of harm found is false."
    ),
    "baseline": (
        "Worse of two: the worse of the fixed verdict and the same rule applied to the "
        "recalibrated effect as if both thresholds were known constants."
    ),
    "not_reachable": (
        "Added harm and swaps are capped at three times their average for any employer. If so few "
        "jobs are sent that a case would need more than that, the case is listed as not "
        "reachable, with no rates. It is never dropped silently and never counts as a pass."
    ),
}


@dataclass(frozen=True)
class Settings:
    """Everything the simulation assumes. Standard deviations are on the log-odds scale."""

    calibration_people: int = 80
    evaluation_people: int = 120
    employers: int = 48
    employer_size_exponent: float = 0.5  # size of the k-th employer is k ** -exponent
    alpha: float = 0.10
    bad_share: float = 0.25
    score_strength: float = 1.75  # log-odds of a bad job per standard deviation of the visible part
    visible_employer_share: float = 0.10  # share of the visible part's variance
    visible_person_share: float = 0.15
    hidden_employer_sd: float = 0.5
    hidden_person_sd: float = 0.5
    touch_shape: float = 0.5  # employer intensity is 3 * Beta(shape, 2 * shape): mean 1, at most 3
    quality_shift: float = 1.0  # swapped-in p becomes p + t * p * (1 - p), t uniform on +-shift
    cannot_tell: float = 0.05
    harmless_changed: tuple[float, ...] = (1.2, 2.0, 3.1)
    margin_changed: float = 1.2
    judge_sensitivity: float = 51 / 60  # the lowest EVAL_PLAN 2.3 accepts
    judge_specificity: float = 57 / 60
    human_slots: int = 240
    label_changed: float = 2.0
    label_panels: int = 400
    label_sets: int = 1000  # datasets for each coverage check of the human-label intervals
    label_reference: int = 200_000  # people used to work out each true value
    pilot_panels: int = 1000
    draws: int = 10_000
    panels: int = 2000
    seed: int = 20261225

    def __post_init__(self) -> None:
        shares = (
            self.bad_share, self.cannot_tell, self.alpha, self.judge_sensitivity,
            self.judge_specificity, self.visible_employer_share, self.visible_person_share,
            self.visible_employer_share + self.visible_person_share,
        )  # fmt: skip
        sizes = (self.score_strength, self.hidden_employer_sd, self.hidden_person_sd)
        if not all(0.0 <= share <= 1.0 for share in shares) or not 0.0 < self.bad_share < 1.0:
            raise ValueError("a share is outside 0 to 1, or the visible shares add to more than 1")
        if not all(0.0 <= size < math.inf for size in sizes) or self.employers < 1:
            raise ValueError("a spread is negative or not finite, or there are no employers")

    @property
    def people(self) -> int:
        return self.calibration_people + self.evaluation_people

    @staticmethod
    def load(path: Path) -> Settings:
        given = json.loads(path.read_text(encoding="utf-8"))
        unknown = set(given) - {field.name for field in fields(Settings)}
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        if "harmless_changed" in given:
            given["harmless_changed"] = tuple(given["harmless_changed"])
        return replace(Settings(), **given)


class NotReachable(ValueError):
    """The stated effect or number of changes cannot be had from so few sends."""


@dataclass(frozen=True)
class Case:
    id: str
    changed_per_week: float
    d_bad: float = 0.0
    d_good: float = 0.0
    d_empty3: float = 0.0
    judged: bool = False  # grades come from an imperfect judge, not from the truth

    @property
    def key(self) -> str:
        return f"{self.id}@{self.changed_per_week}"


def cases(s: Settings, rule: dict[str, Any]) -> list[Case]:
    ship = rule["ship"]
    return [
        *(Case("harmless", level) for level in s.harmless_changed),
        Case("bad_at_margin", s.margin_changed, d_bad=ship["d_bad"]["at_most"]),
        Case("good_at_margin", s.margin_changed, d_good=ship["d_good"]["at_least"]),
    ]


def extra_cases(s: Settings, rule: dict[str, Any]) -> list[Case]:
    """Published beside the main cases; they decide no gate."""
    ship, level = rule["ship"], s.margin_changed
    return [
        Case("harmless_judge_errors", level, judged=True),
        Case("bad_at_margin_judge_errors", level, d_bad=ship["d_bad"]["at_most"], judged=True),
        Case("good_at_margin_judge_errors", level, d_good=ship["d_good"]["at_least"], judged=True),
        Case("empty_at_margin", level, d_empty3=ship["d_empty3"]["estimate_below"]),
    ]


# --- The generative model ------------------------------------------------------------------

_NODES, _WEIGHTS = np.polynomial.hermite_e.hermegauss(15)
_WEIGHTS = _WEIGHTS / _WEIGHTS.sum()


def _sigmoid(x: Floats) -> Floats:
    return 1.0 / (1.0 + np.exp(-x))


def _phi(x: Floats) -> Floats:
    """Standard normal distribution function."""
    values = [0.5 * (1.0 + math.erf(value / math.sqrt(2.0))) for value in x.tolist()]
    return np.array(values, dtype=np.float64)


def intercept(s: Settings) -> float:
    """Log-odds intercept that makes the overall share of bad jobs ``bad_share``."""
    spread = math.sqrt(s.score_strength**2 + s.hidden_employer_sd**2 + s.hidden_person_sd**2)
    low, high = -20.0, 20.0
    for _ in range(80):
        middle = (low + high) / 2
        if float(_WEIGHTS @ _sigmoid(middle + spread * _NODES)) < s.bad_share:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _score_line(s: Settings) -> tuple[float, float]:
    """Risk is sigmoid(shift + slope * z): the hidden parts averaged out (probit approximation)."""
    hidden = s.hidden_employer_sd**2 + s.hidden_person_sd**2
    shrink = 1.0 / math.sqrt(1.0 + math.pi * hidden / 8.0)
    return intercept(s) * shrink, s.score_strength * shrink


def risk_of(z: Floats, s: Settings) -> Floats:
    shift, slope = _score_line(s)
    return _sigmoid(shift + slope * z)


def z_of(risk: float, s: Settings) -> float:
    """The visible part at which the score equals ``risk``."""
    if risk <= 0.0 or risk >= 1.0:
        return -math.inf if risk <= 0.0 else math.inf
    shift, slope = _score_line(s)
    return (math.log(risk / (1.0 - risk)) - shift) / slope


@dataclass(frozen=True, eq=False)
class Employers:
    share: Floats  # chance that a slate job is theirs
    visible: Floats
    hidden: Floats
    touch: Floats  # how much a change touches them, mean 1
    shift: Floats  # quality of swapped-in jobs, mean 0
    harm: Floats  # intensity of added harm, mean 1


def draw_employers(s: Settings, rng: np.random.Generator) -> Employers:
    size = np.arange(1, s.employers + 1, dtype=np.float64) ** -s.employer_size_exponent
    k = s.employers
    return Employers(
        share=size / size.sum(),
        visible=rng.standard_normal(k),
        hidden=rng.standard_normal(k),
        touch=3.0 * rng.beta(s.touch_shape, 2 * s.touch_shape, k),
        shift=s.quality_shift * rng.uniform(-1.0, 1.0, k),
        harm=3.0 * rng.beta(s.touch_shape, 2 * s.touch_shape, k),
    )


@dataclass(frozen=True, eq=False)
class Slates:
    """Slate jobs of a set of people, each array ``[people, mornings, slots]``."""

    employer: Ints
    risk: Floats
    bad: Bools
    unsure: Bools  # cannot_tell
    called_bad: Bools  # the grade: the truth, unless the case has an imperfect judge

    def part(self, rows: slice) -> Slates:
        return Slates(
            self.employer[rows], self.risk[rows], self.bad[rows], self.unsure[rows],
            self.called_bad[rows],
        )  # fmt: skip

    def bad_if(self, coding: str) -> Bools:
        """Bad under the coding that counts cannot_tell as ``bad`` or as ``good``."""
        if coding == "bad":
            return self.called_bad | self.unsure
        return self.called_bad & ~self.unsure


@dataclass(frozen=True, eq=False)
class People:
    visible: Floats
    hidden: Floats


def draw_people(n: int, rng: np.random.Generator) -> People:
    return People(rng.standard_normal(n), rng.standard_normal(n))


def draw_jobs(
    s: Settings, employers: Employers, people: People, rng: np.random.Generator, swapped_in: bool
) -> Slates:
    shape = (len(people.visible), MORNINGS, SLOTS)
    edges = np.cumsum(employers.share)
    employer = np.minimum(np.searchsorted(edges, rng.random(shape), "right"), s.employers - 1)
    own = 1.0 - s.visible_employer_share - s.visible_person_share
    z = (
        math.sqrt(s.visible_employer_share) * employers.visible[employer]
        + math.sqrt(s.visible_person_share) * people.visible[:, None, None]
        + math.sqrt(own) * rng.standard_normal(shape)
    )
    p = _sigmoid(
        intercept(s)
        + s.score_strength * z
        + s.hidden_employer_sd * employers.hidden[employer]
        + s.hidden_person_sd * people.hidden[:, None, None]
    )
    if swapped_in:
        p = p + employers.shift[employer] * p * (1.0 - p)
    bad = rng.random(shape) < p
    return Slates(employer, risk_of(z, s), bad, rng.random(shape) < s.cannot_tell, bad)


def judge_calls(s: Settings, bad: Bools, rng: np.random.Generator) -> Bools:
    draw = rng.random(bad.shape)
    return np.where(bad, draw < s.judge_sensitivity, draw >= s.judge_specificity)


def chance_sent(s: Settings, employers: Employers, lam: float) -> tuple[Floats, Floats]:
    """For each employer, the exact chance that a base slate job is sent, and sent and good.

    Averages over people. The first is closed form, the second integrates over the visible part
    (midpoint rule) and the hidden person part (Gauss-Hermite).
    """
    cut = z_of(lam, s)
    centre = math.sqrt(s.visible_employer_share) * employers.visible
    spread = math.sqrt(1.0 - s.visible_employer_share)
    sent = _phi((cut - centre) / spread)
    step = 16.0 / 400
    unit = -8.0 + step * (np.arange(400) + 0.5)
    density = np.exp(-0.5 * unit**2) / math.sqrt(2.0 * math.pi)
    z = centre[:, None] + spread * unit[None, :]
    inside = np.clip((cut - centre[:, None]) / spread - (unit - step / 2), 0.0, step)
    base = intercept(s) + s.score_strength * z + s.hidden_employer_sd * employers.hidden[:, None]
    good = np.zeros_like(z)
    for node, weight in zip(_NODES, _WEIGHTS, strict=True):
        good += weight * (1.0 - _sigmoid(base + s.hidden_person_sd * node))
    return sent, np.asarray((good * density * inside).sum(axis=1), dtype=np.float64)


def _rate(case: Case, harm: float, open_to_harm: float) -> float:
    """Chance per open slot that gives ``harm`` a week on average; exact only if capped at 1."""
    if harm * 3.0 > WEEK * open_to_harm:
        raise NotReachable(f"{case.key}: too few jobs are open to the added harm")
    return harm / (WEEK * open_to_harm)


def apply_change(
    s: Settings,
    case: Case,
    swap: float,
    lam: float,
    employers: Employers,
    people: People,
    old: Slates,
    rng: np.random.Generator,
) -> Slates:
    """The new policy's slates. ``swap`` is the average chance that a slate job is swapped."""
    fresh = draw_jobs(s, employers, people, rng, swapped_in=True)
    shape = old.risk.shape
    swapped = rng.random(shape) < swap * employers.touch[old.employer]
    kept = 1.0 - swap * employers.touch
    sent, sent_good = chance_sent(s, employers, lam)
    replaced = np.zeros(shape, dtype=np.bool_)
    risk, bad = fresh.risk, fresh.bad
    if case.d_bad:
        # The harm belongs to the employer of the job that arrives, drawn apart from the slot.
        held = float((employers.share * kept * (1.0 - sent)).sum())
        rate = _rate(case, case.d_bad, held)
        chance = rate * employers.harm[fresh.employer]
        replaced = ~swapped & (old.risk > lam) & (rng.random(shape) < chance)
        bad = np.where(replaced, True, bad)
        risk = np.where(replaced, lam * rng.random(shape), risk)
    if case.d_good:
        rate = _rate(case, -case.d_good, float((employers.share * kept * sent_good).sum()))
        chance = rate * employers.harm[old.employer]
        replaced = ~swapped & (old.risk <= lam) & ~old.bad & (rng.random(shape) < chance)
        risk = np.where(replaced, lam + (1.0 - lam) * (1.0 - rng.random(shape)), risk)
    change = swapped | replaced
    called = judge_calls(s, bad, rng) if case.judged else bad
    risk = np.where(change, risk, old.risk)
    if case.d_empty3:
        risk = _empty_three_mornings(s, case, lam, employers, risk, rng)
    return Slates(
        np.where(change, fresh.employer, old.employer),
        risk,
        np.where(change, bad, old.bad),
        np.where(change, fresh.unsure, old.unsure),
        np.where(change, called, old.called_bad),
    )


def _empty_three_mornings(
    s: Settings, case: Case, lam: float, employers: Employers, risk: Floats,
    rng: np.random.Generator,
) -> Floats:  # fmt: skip
    """Hold every job on three mornings in a row, for some people who had no such run."""
    reference = draw_jobs(s, employers, draw_people(4000, rng), rng, swapped_in=False)
    already = float(stats.empty_streak((reference.risk <= lam).sum(axis=2)).mean())
    if case.d_empty3 > 1.0 - already:
        raise NotReachable(f"{case.key}: almost everyone already has three empty mornings")
    n = len(risk)
    has_run = stats.empty_streak((risk <= lam).sum(axis=2))
    hit = ~has_run & (rng.random(n) < case.d_empty3 / (1.0 - already))
    first = rng.integers(0, MORNINGS - 2, n)
    day = np.arange(MORNINGS)[None, :]
    emptied = hit[:, None] & (day >= first[:, None]) & (day < first[:, None] + 3)
    above = lam + (1.0 - lam) * (1.0 - rng.random(risk.shape))
    return np.where(emptied[:, :, None] & (risk <= lam), above, risk)


# --- One panel -----------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Panel:
    """One simulated release: both policies over calibration and evaluation people."""

    employers: Employers
    lam: float  # the old policy's threshold; -1 when nothing may be sent
    old: Slates
    new: Slates


def choose(s: Settings, slates: Slates) -> float:
    calibration = slates.part(slice(0, s.calibration_people))
    chosen = gate.choose_lambda(calibration.risk, calibration.bad_if("bad"), s.alpha)
    return -1.0 if chosen is None else chosen


def draw_panel(s: Settings, case: Case, swap: float, seed: stats.Seed) -> Panel:
    rng = np.random.default_rng(seed)
    employers = draw_employers(s, rng)
    people = draw_people(s.people, rng)
    old = draw_jobs(s, employers, people, rng, swapped_in=False)
    if case.judged:
        old = replace(old, called_bad=judge_calls(s, old.bad, rng))
    lam = choose(s, old)
    new = old if lam < 0 else apply_change(s, case, swap, lam, employers, people, old, rng)
    return Panel(employers, lam, old, new)


def pilot_panel(s: Settings, judged: bool, index: int) -> tuple[float, float]:
    """Share of evaluation slots sent, and the threshold, under the old policy alone."""
    rng = np.random.default_rng((s.seed, 0, index))
    slates = draw_jobs(s, draw_employers(s, rng), draw_people(s.people, rng), rng, False)
    if judged:
        slates = replace(slates, called_bad=judge_calls(s, slates.bad, rng))
    lam = choose(s, slates)
    return float((slates.risk[s.calibration_people :] <= lam).mean()), lam


def threshold_rate(s: Settings, index: int) -> tuple[float, float]:
    """One threshold, and its true bad-morning rate on new people with the same employers."""
    rng = np.random.default_rng((s.seed, 16, index))
    employers = draw_employers(s, rng)
    lam = choose(s, draw_jobs(s, employers, draw_people(s.calibration_people, rng), rng, False))
    if lam < 0:
        return lam, 0.0
    rates = []
    for _ in range(PROMISE_PARTS):  # in parts, to keep memory small
        new = draw_jobs(s, employers, draw_people(4000, rng), rng, swapped_in=False)
        rates.append(((new.risk <= lam) & new.bad_if("bad")).any(axis=2).mean())
    return lam, float(np.mean(rates))


def promise_summary(s: Settings, found: list[tuple[float, float]]) -> dict[str, Any]:
    """How often a drawn threshold breaks the stated risk, and by how much. Never a gate."""
    rates = np.array([rate for _, rate in found])
    excess = rates[rates > s.alpha] - s.alpha
    low, high = stats.wilson(len(excess), len(rates))
    return {
        "thresholds": len(rates),
        "alpha": s.alpha,
        "above_alpha": len(excess),
        "share_above_alpha": len(excess) / len(rates),
        "share_above_alpha_interval": [round(low, 4), round(high, 4)],
        "mean_rate": float(rates.mean()),
        "median_excess_when_above": float(np.median(excess)) if len(excess) else None,
        "largest_excess": float(excess.max()) if len(excess) else None,
        "new_people_per_threshold": 4000 * PROMISE_PARTS,
    }


def swap_rate(case: Case, sent: float) -> float:
    """Swaps give ``2 * WEEK * swap * sent`` changed jobs; added harm gives the rest."""
    swapped = case.changed_per_week - abs(case.d_bad) - abs(case.d_good)
    if swapped < 0:
        raise ValueError(f"{case.key}: the added harm alone changes more jobs than stated")
    most = 2 * WEEK * sent / 3.0
    if swapped > most:
        raise NotReachable(
            f"{case.key}: with {sent:.1%} of slots sent, swaps change at most {most:.2f} jobs a "
            f"week, and this case needs {swapped:.2f}"
        )
    return swapped / (2 * WEEK * sent)


def _counts(slates: Slates, chosen: Bools, s: Settings) -> Floats:
    """``[people, employers]`` counts of the chosen jobs."""
    n = slates.risk.shape[0]
    person = np.broadcast_to(np.arange(n)[:, None, None], slates.risk.shape)
    cell = (person * s.employers + slates.employer)[chosen]
    return np.bincount(cell, minlength=n * s.employers).reshape(n, s.employers).astype(np.float64)


def _versions(
    s: Settings, rule: dict[str, Any], old: Slates, new: Slates, sent_old: Bools, sent_new: Bools,
    people: Floats, companies: Floats | None,
) -> list[stats.VersionInputs]:  # fmt: skip
    """Effects under both codings of cannot_tell. Without ``companies``, bootstrap A alone."""

    def effect(by_employer: Floats) -> stats.Effect:
        if companies is None:
            return stats.bootstrap_people(by_employer.sum(axis=1), people)
        return stats.wider_bootstrap(by_employer, people, companies)

    streak_old = stats.empty_streak(sent_old.sum(axis=2)).astype(np.float64)
    streak_new = stats.empty_streak(sent_new.sum(axis=2)).astype(np.float64)
    streaks = stats.bootstrap_people(streak_new - streak_old, people)
    versions = []
    for coding in rule["label_uncertainty"]["cannot_tell"]:
        bad_old, bad_new = old.bad_if(coding), new.bad_if(coding)
        versions.append(
            stats.VersionInputs(
                d_bad=effect(
                    _counts(new, sent_new & bad_new, s) - _counts(old, sent_old & bad_old, s)
                ),
                d_good=effect(
                    _counts(new, sent_new & ~bad_new, s) - _counts(old, sent_old & ~bad_old, s)
                ),
                d_empty3=streaks,
                bad_morning_new=float((sent_new & bad_new).any(axis=2).mean()),
                bad_morning_old=float((sent_old & bad_old).any(axis=2).mean()),
                cannot_tell=coding,
            )
        )
    return versions


def _judge(
    s: Settings, rule: dict[str, Any], old: Slates, new: Slates, lam_old: float, lam_new: float,
    weights: tuple[Floats, Floats],
) -> tuple[stats.Verdict, stats.Verdict, dict[str, float]]:  # fmt: skip
    """The real verdict on evaluation people, the same with bootstrap A alone, and facts."""
    people, companies = weights
    sent_old, sent_new = old.risk <= lam_old, new.risk <= lam_new
    versions = _versions(s, rule, old, new, sent_old, sent_new, people, companies)
    people_only = _versions(s, rule, old, new, sent_old, sent_new, people, None)
    # A slate slot that differs holds a different opening, so its sends never cancel.
    differs = (new.risk != old.risk) | (new.employer != old.employer)
    if lam_old == lam_new:
        changed = int((sent_old & differs).sum() + (sent_new & differs).sum())
    else:
        same = ~differs
        changed = int(
            (sent_old & differs).sum()
            + (sent_new & differs).sum()
            + (same & (sent_old != sent_new)).sum()
        )
    d_true_bad = (sent_new & new.bad).sum() - (sent_old & old.bad).sum()
    d_true_good = (sent_new & ~new.bad).sum() - (sent_old & ~old.bad).sum()
    n = len(old.risk)
    alone = people_only[0].d_bad.width()
    facts = {
        "wider_is_b": float(versions[0].d_bad.method == "bootstrap_person_company"),
        "width_over_a": versions[0].d_bad.width() / alone if alone > 0 else 1.0,
        "changed": changed / n,
        "true_d_bad": float(d_true_bad / n),
        "true_d_good": float(d_true_good / n),
        "true_d_empty3": versions[0].d_empty3.estimate,
        "true_bad_morning": float((sent_old & old.bad).any(axis=2).mean()),
        "bad_morning": versions[0].bad_morning_old,
        "coverage": float(sent_old.mean()),
        "empty_mornings": float((~sent_old.any(axis=2)).mean()),
        "good_kept": float((sent_old & ~old.bad).sum() / (~old.bad).sum()),
        "bad_share_of_sent": float(
            (sent_old & old.bad_if("bad")).sum() / max(1, int(sent_old.sum()))
        ),
    }
    decide = partial(
        stats.verdict, rule, changed_openings=changed, rule_breaks=0, label_source="full",
        label_coverage=1.0,
    )  # fmt: skip
    return decide(versions=versions), decide(versions=people_only), facts


_SEVERITY = [stats.NO_CHANGE, stats.SHIP, stats.NOT_ENOUGH, stats.BLOCK]


def run_panel(s: Settings, case_index: int, swap: float, index: int) -> dict[str, Any]:
    rule = load_rule()
    case = [*cases(s, rule), *extra_cases(s, rule)][case_index]
    try:
        panel = draw_panel(s, case, swap, (s.seed, 1, case_index, index))
    except NotReachable as error:
        return {"not_reachable": str(error)}
    evaluation = slice(s.calibration_people, None)
    old, new = panel.old.part(evaluation), panel.new.part(evaluation)
    weights = (
        stats.resample_counts(s.evaluation_people, s.draws, (s.seed, 2, case_index, index)),
        stats.resample_counts(s.employers, s.draws, (s.seed, 3, case_index, index)),
    )
    fixed, people_only, facts = _judge(s, rule, old, new, panel.lam, panel.lam, weights)
    own_lam = choose(s, panel.new)
    recalibrated, _, _ = _judge(s, rule, old, new, panel.lam, own_lam, weights)
    # On its own: no matter what the other conditions and the BLOCK rules say. Sends do not depend
    # on how labels are coded, so neither does this.
    limit = rule["ship"]["d_empty3"]["estimate_below"]
    third = facts["true_d_empty3"] < limit - stats._ROUNDING
    worse = max(fixed.result, recalibrated.result, key=_SEVERITY.index)
    return {
        **facts,
        "lambda": panel.lam,
        "result": fixed.result,
        "third_condition_met": third,
        "rule_fired": fixed.rule_fired,
        "worse_of_two": worse,
        "people_only": people_only.result,
    }


def run_secondary_panel(s: Settings, swap: float, index: int) -> dict[str, Any] | None:
    """Three harmless secondary policies on one panel: which get "harm found", all falsely.

    ``alone`` is each policy judged as if it were the only one, ``adjusted`` all three together
    with Holm's correction, ``any`` whether any of the three was. None if nothing is sent.
    """
    rule = load_rule()
    rng = np.random.default_rng((s.seed, 13, index))
    employers = draw_employers(s, rng)
    people = draw_people(s.people, rng)
    old = draw_jobs(s, employers, people, rng, swapped_in=False)
    lam = choose(s, old)
    if lam < 0:
        return None
    case = Case("harmless", s.label_changed)
    weights = (
        stats.resample_counts(s.evaluation_people, s.draws, (s.seed, 14, index)),
        stats.resample_counts(s.employers, s.draws, (s.seed, 15, index)),
    )
    evaluation = slice(s.calibration_people, None)
    before = old.part(evaluation)
    policies = {}
    for name in ("a", "b", "c"):
        other = draw_employers(s, rng)  # each change touches employers in its own way
        touched = replace(employers, touch=other.touch, shift=other.shift)
        new = apply_change(s, case, swap, lam, touched, people, old, rng).part(evaluation)
        versions = _versions(s, rule, before, new, before.risk <= lam, new.risk <= lam, *weights)
        policies[name] = stats.SecondaryInputs(0, "full", 1.0, versions)
    label = rule["secondary"]["labels"]["harm"]
    together = stats.secondary_results(rule, policies)
    adjusted = [together[name].label == label for name in policies]
    alone = [
        stats.secondary_results(rule, {name: inputs})[name].label == label
        for name, inputs in policies.items()
    ]
    return {"any": any(adjusted), "alone": alone, "adjusted": adjusted}


# --- Human labels --------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class LabelSample:
    """Rows for one estimator. ``human`` is NaN where a row was not drawn."""

    person: Ints
    judge: Floats
    human: Floats
    inclusion: Floats
    drawn: Bools


def draw_h1(sent: Bools, truth: Bools, judge: Bools, pairs: int, rng: np.random.Generator) -> LabelSample:  # fmt: skip
    """H1 of EVAL_PLAN 2.4: draw people with a non-empty morning, then one morning of each."""
    nonempty = sent.any(axis=2)
    person, morning = np.nonzero(nonempty)
    per_person = nonempty.sum(axis=1)
    able = np.flatnonzero(per_person)
    size = min(len(able), int(pairs // (sent.sum() / nonempty.sum())))
    human = np.full(len(person), np.nan)
    for who in rng.choice(able, size=size, replace=False):
        row = rng.choice(np.flatnonzero(person == who))
        human[row] = float((sent & truth)[who, morning[row]].any())
    seen = (sent & judge).any(axis=2)[person, morning].astype(np.float64)
    return LabelSample(person, seen, human, size / len(able) / per_person[person], ~np.isnan(human))


def draw_h2(
    person: Ints, judge: Floats, truth: Floats, pairs: int, rng: np.random.Generator
) -> LabelSample:
    """H2: a simple random sample of changed pairs, with signed values."""
    size = min(pairs, len(person))
    human = np.full(len(person), np.nan)
    drawn = rng.choice(len(person), size=size, replace=False)
    human[drawn] = truth[drawn]
    inclusion = np.full(len(person), size / len(person))
    return LabelSample(person, judge, human, inclusion, ~np.isnan(human))


def h1_sample(
    s: Settings, slates: Slates, lam: float, slots: int, rng: np.random.Generator
) -> LabelSample:
    return draw_h1(slates.risk <= lam, slates.bad, judge_calls(s, slates.bad, rng), slots, rng)


def changed_pairs(old: Slates, new: Slates, lam: float) -> tuple[Ints, Floats, Bools]:
    """Person, sign (-1 removed, +1 added) and truth of each pair changed at one threshold."""
    differs = new.risk != old.risk
    out, into = (old.risk <= lam) & differs, (new.risk <= lam) & differs
    who = np.concatenate([np.nonzero(out)[0], np.nonzero(into)[0]])
    sign = np.concatenate([np.full(int(out.sum()), -1.0), np.full(int(into.sum()), 1.0)])
    return who, sign, np.concatenate([old.bad[out], new.bad[into]])


def run_label_panel(s: Settings, swap: float, index: int) -> dict[str, float] | None:
    """Half-widths of the H1 and H2 intervals on one harmless panel. None if nothing is sent,
    or if the grades drawn are all alike and give no interval."""
    case = Case("harmless", s.label_changed)
    panel = draw_panel(s, case, swap, (s.seed, 4, index))
    rng = np.random.default_rng((s.seed, 5, index))
    evaluation = slice(s.calibration_people, None)
    old, new = panel.old.part(evaluation), panel.new.part(evaluation)
    sent = old.risk <= panel.lam
    who, sign, bad = changed_pairs(old, new, panel.lam)
    if not sent.any() or not len(who):
        return None
    h1 = h1_sample(s, old, panel.lam, s.human_slots // 2, rng)
    drawn = ~np.isnan(h1.human)
    person, morning = np.nonzero(sent.any(axis=2))
    used = int(sent[person[drawn], morning[drawn]].sum())
    h2 = draw_h2(who, sign * judge_calls(s, bad, rng), sign * bad, s.human_slots - used, rng)
    n = s.evaluation_people
    first = stats.h1_estimates(
        h1.person, h1.judge, h1.human, h1.inclusion, n, 2000, (s.seed, 6, index), drawn=h1.drawn
    )
    second = stats.h2_estimates(
        h2.person, h2.judge, h2.human, h2.inclusion, n, 2000, (s.seed, 7, index), drawn=h2.drawn
    )
    rows = (first.human_only, first.combined, second.human_only, second.combined)
    if any(row.no_interval is not None for row in rows):
        return None
    out = {"changed_pairs": float(len(who)), "h1_pairs": float(used)}
    for name, found in (("h1", first), ("h2_d_bad", second)):
        out[f"{name}_humans_alone"] = found.human_only.width() / 2
        out[f"{name}_combined"] = found.combined.width() / 2
    return out


@dataclass(frozen=True)
class LabelCheck:
    """One setting in which the human-label intervals are tested against a known truth."""

    id: str
    lam: float
    slots: int
    case: Case | None = None  # None for H1, which needs no change
    swap: float = 0.0
    new_employers: bool = False  # draw employers again for each dataset; the truth is then exact


LABEL_WORLDS = 5
"""Each check spreads its datasets over this many sets of employers, each with its own truth."""


def label_world(check: LabelCheck, index: int) -> int:
    """Which set of employers a dataset uses: one of a few, or one of its own."""
    return LABEL_WORLDS + index if check.new_employers else index % LABEL_WORLDS


def _label_world(
    s: Settings, check: LabelCheck, world: int, n: int, seed: stats.Seed
) -> tuple[Slates, Slates, np.random.Generator]:
    """Both policies for ``n`` new people; the employers of a world and the threshold stay fixed."""
    employers = draw_employers(s, np.random.default_rng((s.seed, 8, world)))
    rng = np.random.default_rng(seed)
    people = draw_people(n, rng)
    old = draw_jobs(s, employers, people, rng, swapped_in=False)
    if check.case is None:
        return old, old, rng
    return old, apply_change(s, check.case, check.swap, check.lam, employers, people, old, rng), rng


def label_truth(s: Settings, check: LabelCheck, world: int) -> float | str:
    """The true value from a large reference population, or why it cannot be had."""
    try:
        old, new, _ = _label_world(s, check, world, s.label_reference, (s.seed, 9, world))
    except NotReachable as error:
        return str(error)
    if check.case is None:
        return float(((old.risk <= check.lam) & old.bad).any(axis=2).mean())
    _, sign, bad = changed_pairs(old, new, check.lam)
    return float((sign * bad).sum() / s.label_reference)


def run_label_check(
    s: Settings, check: LabelCheck, truths: tuple[float, ...], index: int
) -> tuple[bool, bool] | None:
    """Do the human-only and the combined interval cover the truth on one dataset?"""
    world = label_world(check, index)
    n = s.evaluation_people
    try:
        old, new, rng = _label_world(s, check, world, n, (s.seed, 10, world, index))
    except NotReachable:
        return None
    seed = (s.seed, 11, index)
    if check.case is None:
        if not (old.risk <= check.lam).any():
            return None
        h1 = h1_sample(s, old, check.lam, check.slots, rng)
        found = stats.h1_estimates(
            h1.person, h1.judge, h1.human, h1.inclusion, n, 2000, seed, drawn=h1.drawn
        )
    else:
        who, sign, bad = changed_pairs(old, new, check.lam)
        if not len(who):
            return None
        h2 = draw_h2(who, sign * judge_calls(s, bad, rng), sign * bad, check.slots, rng)
        found = stats.h2_estimates(
            h2.person, h2.judge, h2.human, h2.inclusion, n, 2000, seed, drawn=h2.drawn
        )
    truth = truths[index % len(truths)]

    def covers(effect: stats.Effect) -> bool:
        if effect.no_interval is not None:  # a withheld interval holds nothing
            return False
        low, high = effect.interval()
        return low <= truth <= high

    return covers(found.human_only), covers(found.combined)


def label_checks(s: Settings, rule: dict[str, Any], lam: float, sent: float) -> list[LabelCheck]:
    """H1 at the usual threshold, at a rate near 2% and with half the labels; H2 with and
    without true harm, for fixed employers and for employers drawn again each time."""
    rng = np.random.default_rng((s.seed, 12))
    some = draw_jobs(s, draw_employers(s, rng), draw_people(20_000, rng), rng, swapped_in=False)
    rates = gate.loss_matrix(some.risk, some.bad).mean(axis=0)
    low = float(gate.GRID[max(int(np.searchsorted(rates, 0.02, side="right")) - 1, 1)])
    half = s.human_slots // 2
    checks = [
        LabelCheck("h1", lam, half),
        LabelCheck("h1_rate_near_2_percent", low, half),
        LabelCheck("h1_half_the_labels", lam, half // 2),
    ]
    harm = rule["ship"]["d_bad"]["at_most"]
    for name, case in (
        ("h2_harmless", Case("harmless", s.label_changed)),
        ("h2_bad_at_margin", Case("bad_at_margin", s.label_changed, d_bad=harm)),
    ):
        try:
            swap = swap_rate(case, sent)
        except NotReachable:
            swap = math.nan
        checks.append(LabelCheck(name, lam, half, case, swap))
        checks.append(LabelCheck(f"{name}_employers_vary", lam, half, case, swap, True))
    return checks


# --- Report --------------------------------------------------------------------------------


def load_rule() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(RULE_PATH.read_text(encoding="utf-8"))
    return loaded


def input_hash(s: Settings) -> str:
    """Hash of the code and settings that decide the result.

    Whole files, except ``gate``: only its threshold functions and grid, because the SEND / ASK
    / HOLD decision is added to that file later and does not touch the simulation. Files are
    read as text, which turns every line ending into a plain newline first, so the hash is the
    same on every machine.
    """
    digest = hashlib.sha256()
    for path in (Path(stats.__file__), Path(__file__), RULE_PATH):
        digest.update(path.read_text(encoding="utf-8").encode() + b"\0")
    parts: list[Callable[..., Any]] = [gate.loss_matrix, gate.choose_index, gate.choose_lambda]
    for function in parts:
        digest.update(inspect.getsource(function).encode() + b"\0")
    digest.update(gate.GRID.tobytes())
    digest.update(repr(gate._ROUNDING).encode())
    digest.update(json.dumps(asdict(s), sort_keys=True).encode())
    return "sha256:" + digest.hexdigest()


def _share(rows: list[dict[str, Any]], key: str, value: str) -> float:
    return sum(row[key] == value for row in rows) / len(rows)


def _summary(case: Case, rows: list[dict[str, Any]], s: Settings) -> dict[str, Any]:
    def mean(key: str) -> float:
        return round(float(np.mean([row[key] for row in rows])), 4)

    fired: dict[str, int] = {}
    for row in rows:
        if row["rule_fired"]:
            fired[row["rule_fired"]] = fired.get(row["rule_fired"], 0) + 1
    block = _share(rows, "result", stats.BLOCK)
    low, high = stats.wilson(round(block * len(rows)), len(rows))
    ship = _share(rows, "result", stats.SHIP)
    above = sum(1 for row in rows if row["bad_morning"] > s.alpha + 1e-12)
    nothing = sum(1 for row in rows if row["lambda"] < 0)
    ship_low, ship_high = stats.wilson(round(ship * len(rows)), len(rows))

    def counts(key: str) -> dict[str, int]:
        return {name: sum(row[key] == name for row in rows) for name in _SEVERITY}

    return {
        "stated_true_d_bad": case.d_bad,
        "stated_true_d_good": case.d_good,
        "mean_true_d_bad": mean("true_d_bad"),
        "mean_true_d_good": mean("true_d_good"),
        "stated_true_d_empty3": case.d_empty3,
        "mean_true_d_empty3": mean("true_d_empty3"),
        "mean_changed_per_week": mean("changed"),
        "counts": counts("result"),
        "worse_of_two_counts": counts("worse_of_two"),
        "bootstrap_a_alone_counts": counts("people_only"),
        "third_condition_met": sum(row["third_condition_met"] for row in rows),
        "rules_fired": dict(sorted(fired.items())),
        "shares": {
            "ship": ship,
            "not_enough": _share(rows, "result", stats.NOT_ENOUGH),
            "block": block,
        },
        "block_interval": [round(low, 4), round(high, 4)],
        "ship_interval": [round(ship_low, 4), round(ship_high, 4)],
        "worse_of_two_block": _share(rows, "worse_of_two", stats.BLOCK),
        "worse_of_two_ship": _share(rows, "worse_of_two", stats.SHIP),
        "bootstrap_a_alone_block": _share(rows, "people_only", stats.BLOCK),
        "bootstrap_a_alone_ship": _share(rows, "people_only", stats.SHIP),
        "share_of_panels_where_b_is_wider_for_d_bad": mean("wider_is_b"),
        "mean_width_over_a_for_d_bad": mean("width_over_a"),
        "mean_bad_morning_rate": mean("bad_morning"),
        "mean_true_bad_morning_rate": mean("true_bad_morning"),
        "panels_with_bad_morning_rate_above_alpha": above / len(rows),
        "panels_sending_nothing": nothing / len(rows),
        "mean_coverage": mean("coverage"),
        "mean_empty_mornings": mean("empty_mornings"),
        "mean_good_jobs_kept": mean("good_kept"),
        "mean_bad_share_of_sent": mean("bad_share_of_sent"),
    }


LIMITS = {"false_block": 0.07, "false_ship": 0.05}


def gate_status(report: dict[str, Any]) -> dict[str, str]:
    """Each engineering gate: ``met``, ``missed`` or ``not reachable``.

    A gate is met only if every case it covers was measured and is within the limit.
    """
    gates = {"harmless", "bad_at_margin", "good_at_margin"}  # the extra cases decide nothing
    gone = [case["id"] for case in report["assumptions"]["not_reachable"]]
    missing = [name for name in gone if name in gates]
    status = {}
    for name, share, harmless in (("false_block", "block", True), ("false_ship", "ship", False)):
        found = [c[share] for c in report["cases"] if (c["id"] == "harmless") == harmless]
        if any(value > LIMITS[name] for value in found):
            status[name] = "missed"
        elif not found or any((case == "harmless") == harmless for case in missing):
            status[name] = "not reachable"
        else:
            status[name] = "met"
    return status


def _empty_false_ship(extra: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The uncontrolled false-SHIP rate of the third limit, under a name of its own."""
    for key, value in extra.items():
        if key.startswith("empty_at_margin@"):
            return {
                "true_extra_people": value["stated_true_d_empty3"],
                "true_good_jobs_change": value["mean_true_d_good"],
                "third_condition_alone_met": value["third_condition_met"],
                "third_condition_alone_share": value["third_condition_met"]
                / sum(value["counts"].values()),
                "panels": sum(value["counts"].values()),
                "ship": value["shares"]["ship"],
                "ship_interval": value["ship_interval"],
            }
    return {"not_reachable": "the case with 5 in 100 more people cannot be reached"}


def _promise_limit(promise: dict[str, Any]) -> str:
    text = (
        "The promise about bad mornings holds on average over calibration draws, not for each "
        f"threshold: {promise['share_above_alpha']:.1%} of {promise['thresholds']:,} drawn "
        f"thresholds have a true rate above {promise['alpha']:.0%}"
    )
    if promise["above_alpha"]:
        text += f", typically by {100 * promise['median_excess_when_above']:.1f} points"
    return text + f". The mean rate is {promise['mean_rate']:.1%}."


def _limits_beside_the_gates(
    details: dict[str, dict[str, Any]],
    labels: dict[str, Any],
    extra: dict[str, dict[str, Any]],
    secondary: dict[str, Any],
) -> list[str]:
    out = []
    short = {key.split("@")[0]: value["shares"] for key, value in extra.items()}
    main = {key.split("@")[0]: value["shares"] for key, value in reversed(details.items())}
    text = "The false BLOCK and false SHIP rates assume correct grades."
    if "harmless_judge_errors" in short:
        text += (
            " With the lowest judge quality the plan accepts, false BLOCK is "
            f"{short['harmless_judge_errors']['block']:.1%}"
        )
        for name, words in (("bad", "bad jobs"), ("good", "good jobs")):
            if f"{name}_at_margin_judge_errors" in short and f"{name}_at_margin" in main:
                judged, exact = short[f"{name}_at_margin_judge_errors"], main[f"{name}_at_margin"]
                text += (
                    f"; harm exactly at the margin for {words} gets SHIP in {judged['ship']:.1%} "
                    f"and BLOCK in {judged['block']:.0%} of panels, against {exact['block']:.0%}"
                )
        text += "."
    out.append(text)
    empty = _empty_false_ship(extra)
    if "ship" in empty:
        out.append(
            "The limit on people with three empty mornings in a row has no controlled error. A "
            f"change that truly leaves 5 in 100 more people there gets SHIP in {empty['ship']:.1%} "
            "of panels. These people also lose good jobs, which blocks some of the changes. The "
            f"third condition alone is met in {empty['third_condition_alone_share']:.1%}."
        )
    for name, words in (
        ("h2_harmless", "no true harm"),
        ("h2_bad_at_margin", "harm at the margin"),
    ):
        found = labels.get(f"{name}_employers_vary")
        if isinstance(found, dict):
            out.append(
                "The interval for H2 is made for one fixed set of employers. When employers vary "
                f"too, with {words}, a nominal 95% interval holds the truth in "
                f"{found['humans_alone']:.1%} of datasets for humans alone and "
                f"{found['combined']:.1%} combined."
            )
    if "any" in secondary:
        out.append(
            f"With three harmless secondary policies, at least one is wrongly labelled harm found "
            f"in {secondary['any']:.1%} of panels. One policy judged alone is in "
            f"{secondary['alone']:.1%}. The rule takes three times the smallest of three "
            "p-values, which pays for choosing among three."
        )
    return out


def stated_limits(
    cases_found: list[dict[str, Any]],
    details: dict[str, dict[str, Any]],
    labels: dict[str, Any],
    gone: list[dict[str, Any]],
    extra: dict[str, dict[str, Any]],
    secondary: dict[str, Any],
    promise: dict[str, Any],
) -> list[str]:
    """What the simulation does not show, in words, with every number taken from its results."""
    harmless = {key: value for key, value in details.items() if key.startswith("harmless@")}
    out = []
    if harmless:
        fired: dict[str, int] = {}
        for value in harmless.values():
            for name, count in value["rules_fired"].items():
                fired[name] = fired.get(name, 0) + count
        parts = ", ".join(f"{count} by {name}" for name, count in sorted(fired.items()))
        out.append(
            f"BLOCK verdicts on harmless changes, by the rule that fired: {parts or 'none'}."
        )
        width = np.mean([value["mean_width_over_a_for_d_bad"] for value in harmless.values()])
        wider = np.mean(
            [value["share_of_panels_where_b_is_wider_for_d_bad"] for value in harmless.values()]
        )
        out.append(
            f"The interval for bad jobs comes from bootstrap B in {wider:.1%} of harmless panels "
            f"and is on average {width:.2f} times as wide as bootstrap A. That is cautious."
        )
        most = max(value["bootstrap_a_alone_block"] for value in harmless.values())
        ships = [
            value["bootstrap_a_alone_ship"] for key, value in details.items() if key not in harmless
        ]
        text = f"Under these settings bootstrap A alone would give at most {most:.1%} false BLOCK"
        if ships:
            text += f" and at most {max(ships):.1%} false SHIP"
        if most <= LIMITS["false_block"] and max(ships, default=0.0) <= LIMITS["false_ship"]:
            text += ", so this simulation does not show that B is needed for the gates"
        out.append(text + ".")
        last = [case for case in cases_found if case["id"] == "harmless"][-1]
        alone = details[f"harmless@{last['changed_per_week']}"]["bootstrap_a_alone_ship"]
        out.append(
            f"The cost of caution is power: a harmless change of {last['changed_per_week']} jobs a "
            f"week gets SHIP in {last['ship']:.0%} of panels, against {alone:.0%} with A alone."
        )
    for name, found in sorted(labels.items()):  # the order the file will have
        if name.endswith("_employers_vary"):
            continue  # stated below in its own words
        if isinstance(found, dict) and min(found["humans_alone"], found["combined"]) < 0.92:
            out.append(
                f"Human-label intervals cover too rarely in the check {name}: a nominal 95% "
                f"interval holds the truth in {found['humans_alone']:.1%} of datasets for humans "
                f"alone and {found['combined']:.1%} combined."
            )
    out.append(_promise_limit(promise))
    out += _limits_beside_the_gates(details, labels, extra, secondary)
    out += [f"Not reachable at this coverage: {case['reason']}." for case in gone]
    return out


def simulate(s: Settings, workers: int) -> dict[str, Any]:
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"  # read by the workers when they import numpy
    rule = load_rule()
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:

        def run(job: Callable[[int], Any], count: int) -> list[Any]:
            return list(pool.map(job, range(count), chunksize=max(1, min(20, count // 50))))

        pilot = run(partial(pilot_panel, s, False), s.pilot_panels)
        sent = float(np.mean([row[0] for row in pilot]))
        judged = run(partial(pilot_panel, s, True), s.pilot_panels)
        sent_judged = float(np.mean([row[0] for row in judged]))
        lam = float(np.quantile([row[1] for row in pilot], 0.5, method="lower"))
        summaries: list[dict[str, Any]] = []
        details: dict[str, dict[str, Any]] = {}
        gone: list[dict[str, Any]] = []
        extra: dict[str, dict[str, Any]] = {}
        main_cases = cases(s, rule)
        for position, case in enumerate([*main_cases, *extra_cases(s, rule)]):
            slots = sent_judged if case.judged else sent
            named = {"id": case.id, "changed_per_week": case.changed_per_week}
            try:
                rows = run(partial(run_panel, s, position, swap_rate(case, slots)), s.panels)
                stuck = [row["not_reachable"] for row in rows if "not_reachable" in row]
                if stuck:
                    raise NotReachable(f"{stuck[0]} in {len(stuck)} of {len(rows)} panels")
            except NotReachable as error:
                gone.append({**named, "reason": str(error)})
                print(json.dumps(gone[-1]), flush=True)
                continue
            if position >= len(main_cases):
                extra[case.key] = _summary(case, rows, s)
                print(json.dumps({**named, **extra[case.key]["shares"]}), flush=True)
                continue
            summaries.append(
                {
                    **named,
                    "ship": _share(rows, "result", stats.SHIP),
                    "not_enough": _share(rows, "result", stats.NOT_ENOUGH),
                    "block": _share(rows, "result", stats.BLOCK),
                }
            )
            details[case.key] = _summary(case, rows, s)
            print(json.dumps(summaries[-1]), flush=True)

        promise = promise_summary(s, run(partial(threshold_rate, s), s.panels))
        print(json.dumps(promise), flush=True)

        secondary: dict[str, Any]
        try:
            swap = swap_rate(Case("harmless", s.label_changed), sent)
            trios = [row for row in run(partial(run_secondary_panel, s, swap), s.panels) if row]
            secondary = {"panels": len(trios), "changed_per_week": s.label_changed}
            if trios:
                low, high = stats.wilson(sum(row["any"] for row in trios), len(trios))
                secondary |= {
                    "any_count": sum(row["any"] for row in trios),
                    "adjusted_count": sum(sum(row["adjusted"]) for row in trios),
                    "alone_count": sum(sum(row["alone"]) for row in trios),
                    "any": sum(row["any"] for row in trios) / len(trios),
                    "any_interval": [round(low, 4), round(high, 4)],
                    "adjusted": float(np.mean([row["adjusted"] for row in trios])),
                    "alone": float(np.mean([row["alone"] for row in trios])),
                }
        except NotReachable as error:
            secondary = {"panels": 0, "not_reachable": str(error)}

        widths: dict[str, Any]
        try:
            swap = swap_rate(Case("harmless", s.label_changed), sent)
            found = [row for row in run(partial(run_label_panel, s, swap), s.label_panels) if row]
            widths = {"panels": len(found), "panels_without_interval": s.label_panels - len(found)}
            if found:
                means = {key: np.mean([row[key] for row in found]) for key in found[0]}
                widths |= {key: round(float(value), 4) for key, value in means.items()}
        except NotReachable as error:
            widths = {"panels": 0, "not_reachable": str(error)}

        coverage: dict[str, Any] = {}
        for check in label_checks(s, rule, lam, sent) if lam >= 0 else []:
            if math.isnan(check.swap):
                coverage[check.id] = "not reachable"
                continue
            truths: list[float | str]
            if check.new_employers and check.case is not None:
                truths = [check.case.d_bad]  # the mean over employers is exact by construction
            else:
                truths = [label_truth(s, check, world) for world in range(LABEL_WORLDS)]
            numbers = tuple(value for value in truths if not isinstance(value, str))
            if len(numbers) < len(truths):
                coverage[check.id] = "not reachable"
                continue
            hits = [
                row for row in run(partial(run_label_check, s, check, numbers), s.label_sets) if row
            ]
            coverage[check.id] = {
                "datasets": len(hits),
                "threshold": round(check.lam, 4),
                "labels": check.slots,
                "mean_true_value": round(float(np.mean(numbers)), 4),
                "humans_alone_count": sum(row[0] for row in hits),
                "combined_count": sum(row[1] for row in hits),
                "humans_alone": round(sum(row[0] for row in hits) / max(1, len(hits)), 4),
                "combined": round(sum(row[1] for row in hits) / max(1, len(hits)), 4),
            }
            if check.new_employers:  # a quality target, printed and never a gate
                found_here = coverage[check.id]
                found_here["target"] = 0.95
                found_here["result"] = {
                    row: "PASS" if found_here[row] >= 0.95 else "MISSED"
                    for row in ("humans_alone", "combined")
                }
    report = {
        "input_hash": input_hash(s),
        "assumptions": {
            "model": MODEL,
            "settings": asdict(s),
            "pilot_share_of_slots_sent": round(sent, 4),
            "pilot_share_of_slots_sent_with_judge_errors": round(sent_judged, 4),
            "case_details": details,
            "extra_cases": extra,
            "secondary_false_harm": secondary,
            "threshold_promise": promise,
            "empty_mornings_false_ship": _empty_false_ship(extra),
            "not_reachable": gone,
            "human_label_half_widths": widths,
            "human_label_coverage": coverage,
            "stated_limits": stated_limits(
                summaries, details, coverage, gone, extra, secondary, promise
            ),
        },
        "panels": s.panels,
        "cases": summaries,
    }
    report["assumptions"]["gates"] = gate_status(report)  # type: ignore[index]
    return report


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--out", type=Path, default=REPORT_PATH)
    parser.add_argument("--panels", type=int)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    s = Settings.load(args.settings) if args.settings else Settings()
    if args.panels:
        s = replace(s, panels=args.panels)
    report = simulate(s, args.workers)
    print(json.dumps(report["assumptions"]["gates"]))
    write_report(args.out, report)


if __name__ == "__main__":
    main()
