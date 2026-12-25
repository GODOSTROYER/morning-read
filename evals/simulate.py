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
    "baseline": (
        "Worse of two: the worse of the fixed verdict and the same rule applied to the "
        "recalibrated effect as if both thresholds were known constants."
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
    judge_sensitivity: float = 0.85
    judge_specificity: float = 0.95
    human_slots: int = 240
    label_changed: float = 2.0
    label_panels: int = 400
    pilot_panels: int = 1000
    draws: int = 10_000
    panels: int = 2000
    seed: int = 20261225

    @property
    def people(self) -> int:
        return self.calibration_people + self.evaluation_people

    @staticmethod
    def load(path: Path) -> Settings:
        given = json.loads(path.read_text())
        unknown = set(given) - {field.name for field in fields(Settings)}
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        if "harmless_changed" in given:
            given["harmless_changed"] = tuple(given["harmless_changed"])
        return replace(Settings(), **given)


@dataclass(frozen=True)
class Case:
    id: str  # "harmless", "bad_at_margin" or "good_at_margin"
    changed_per_week: float
    d_bad: float = 0.0
    d_good: float = 0.0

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

    def part(self, rows: slice) -> Slates:
        return Slates(self.employer[rows], self.risk[rows], self.bad[rows], self.unsure[rows])

    def bad_if(self, coding: str) -> Bools:
        """Bad under the coding that counts cannot_tell as ``bad`` or as ``good``."""
        return self.bad | self.unsure if coding == "bad" else self.bad & ~self.unsure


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
    return Slates(employer, risk_of(z, s), rng.random(shape) < p, rng.random(shape) < s.cannot_tell)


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
        rate = case.d_bad / (WEEK * held)
        chance = rate * employers.harm[fresh.employer]
        replaced = ~swapped & (old.risk > lam) & (rng.random(shape) < chance)
        bad = np.where(replaced, True, bad)
        risk = np.where(replaced, lam * rng.random(shape), risk)
    if case.d_good:
        rate = -case.d_good / (WEEK * float((employers.share * kept * sent_good).sum()))
        chance = rate * employers.harm[old.employer]
        replaced = ~swapped & (old.risk <= lam) & ~old.bad & (rng.random(shape) < chance)
        risk = np.where(replaced, lam + (1.0 - lam) * (1.0 - rng.random(shape)), risk)
    if (case.d_bad or case.d_good) and rate * 3.0 > 1.0:
        raise ValueError("harm rate above one: the effect would not be exact")
    change = swapped | replaced
    return Slates(
        np.where(change, fresh.employer, old.employer),
        np.where(change, risk, old.risk),
        np.where(change, bad, old.bad),
        np.where(change, fresh.unsure, old.unsure),
    )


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
    lam = choose(s, old)
    new = old if lam < 0 else apply_change(s, case, swap, lam, employers, people, old, rng)
    return Panel(employers, lam, old, new)


def share_sent(s: Settings, index: int) -> float:
    rng = np.random.default_rng((s.seed, 0, index))
    slates = draw_jobs(s, draw_employers(s, rng), draw_people(s.people, rng), rng, False)
    return float((slates.risk[s.calibration_people :] <= choose(s, slates)).mean())


def swap_rate(case: Case, sent: float) -> float:
    """Swaps give ``2 * WEEK * swap * sent`` changed jobs; added harm gives the rest."""
    swap = (case.changed_per_week - abs(case.d_bad) - abs(case.d_good)) / (2 * WEEK * sent)
    if not 0.0 <= 3.0 * swap <= 1.0:
        raise ValueError(f"{case.key}: swap rate out of range")
    return swap


def _counts(slates: Slates, chosen: Bools, s: Settings) -> Floats:
    """``[people, employers]`` counts of the chosen jobs."""
    n = slates.risk.shape[0]
    person = np.broadcast_to(np.arange(n)[:, None, None], slates.risk.shape)
    cell = (person * s.employers + slates.employer)[chosen]
    return np.bincount(cell, minlength=n * s.employers).reshape(n, s.employers).astype(np.float64)


def _judge(
    s: Settings, rule: dict[str, Any], old: Slates, new: Slates, lam_old: float, lam_new: float,
    weights: tuple[Floats, Floats],
) -> tuple[stats.Verdict, dict[str, float]]:  # fmt: skip
    """The real verdict on evaluation people, and facts about the panel."""
    people, companies = weights
    sent_old, sent_new = old.risk <= lam_old, new.risk <= lam_new
    streak_old = stats.empty_streak(sent_old.sum(axis=2)).astype(np.float64)
    streak_new = stats.empty_streak(sent_new.sum(axis=2)).astype(np.float64)
    streaks = stats.bootstrap_people(streak_new - streak_old, people)
    versions = []
    facts: dict[str, float] = {}
    for coding in rule["label_uncertainty"]["cannot_tell"]:
        bad_old, bad_new = old.bad_if(coding), new.bad_if(coding)
        d_bad = _counts(new, sent_new & bad_new, s) - _counts(old, sent_old & bad_old, s)
        d_good = _counts(new, sent_new & ~bad_new, s) - _counts(old, sent_old & ~bad_old, s)
        versions.append(
            stats.VersionInputs(
                d_bad=stats.wider_bootstrap(d_bad, people, companies),
                d_good=stats.wider_bootstrap(d_good, people, companies),
                d_empty3=streaks,
                bad_morning_new=float((sent_new & bad_new).any(axis=2).mean()),
                bad_morning_old=float((sent_old & bad_old).any(axis=2).mean()),
                cannot_tell=coding,
            )
        )
        facts[f"d_bad_{coding}"] = float(d_bad.sum() / len(d_bad))
        facts[f"d_good_{coding}"] = float(d_good.sum() / len(d_good))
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
    facts |= {
        "changed": changed / n,
        "true_d_bad": float(d_true_bad / n),
        "true_d_good": float(d_true_good / n),
        "bad_morning": versions[0].bad_morning_old,
        "coverage": float(sent_old.mean()),
        "empty_mornings": float((~sent_old.any(axis=2)).mean()),
        "good_kept": float((sent_old & ~old.bad).sum() / (~old.bad).sum()),
        "bad_share_of_sent": float(
            (sent_old & old.bad_if("bad")).sum() / max(1, int(sent_old.sum()))
        ),
    }
    result = stats.verdict(
        rule, changed_openings=changed, rule_breaks=0, label_source="full", label_coverage=1.0,
        versions=versions,
    )  # fmt: skip
    return result, facts


_SEVERITY = [stats.NO_CHANGE, stats.SHIP, stats.NOT_ENOUGH, stats.BLOCK]


def run_panel(s: Settings, case_index: int, swap: float, index: int) -> dict[str, Any]:
    rule = load_rule()
    case = cases(s, rule)[case_index]
    panel = draw_panel(s, case, swap, (s.seed, 1, case_index, index))
    evaluation = slice(s.calibration_people, None)
    old, new = panel.old.part(evaluation), panel.new.part(evaluation)
    weights = (
        stats.resample_counts(s.evaluation_people, s.draws, (s.seed, 2, case_index, index)),
        stats.resample_counts(s.employers, s.draws, (s.seed, 3, case_index, index)),
    )
    fixed, facts = _judge(s, rule, old, new, panel.lam, panel.lam, weights)
    own_lam = choose(s, panel.new)
    recalibrated, _ = _judge(s, rule, old, new, panel.lam, own_lam, weights)
    worse = max(fixed.result, recalibrated.result, key=_SEVERITY.index)
    return {
        **facts,
        "lambda": panel.lam,
        "result": fixed.result,
        "rule_fired": fixed.rule_fired,
        "worse_of_two": worse,
    }


# --- Human labels --------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class LabelSample:
    """Rows for one estimator: person, judge value, human value (NaN if not drawn), inclusion."""

    person: Ints
    judge: Floats
    human: Floats
    inclusion: Floats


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
    return LabelSample(person, seen, human, size / len(able) / per_person[person])


def draw_h2(
    person: Ints, judge: Floats, truth: Floats, pairs: int, rng: np.random.Generator
) -> LabelSample:
    """H2: a simple random sample of changed pairs, with signed values."""
    size = min(pairs, len(person))
    human = np.full(len(person), np.nan)
    drawn = rng.choice(len(person), size=size, replace=False)
    human[drawn] = truth[drawn]
    return LabelSample(person, judge, human, np.full(len(person), size / len(person)))


def judge_calls(s: Settings, bad: Bools, rng: np.random.Generator) -> Bools:
    draw = rng.random(bad.shape)
    return np.where(bad, draw < s.judge_sensitivity, draw >= s.judge_specificity)


def run_label_panel(s: Settings, swap: float, index: int) -> dict[str, float]:
    """Half-widths of the H1 and H2 intervals on one harmless panel."""
    case = Case("harmless", s.label_changed)
    panel = draw_panel(s, case, swap, (s.seed, 4, index))
    rng = np.random.default_rng((s.seed, 5, index))
    evaluation = slice(s.calibration_people, None)
    old, new = panel.old.part(evaluation), panel.new.part(evaluation)
    sent_old, sent_new = old.risk <= panel.lam, new.risk <= panel.lam
    calls = judge_calls(s, old.bad, rng)
    h1 = draw_h1(sent_old, old.bad, calls, s.human_slots // 2, rng)
    drawn = ~np.isnan(h1.human)
    person, morning = np.nonzero(sent_old.any(axis=2))
    used = int(sent_old[person[drawn], morning[drawn]].sum())

    differs = new.risk != old.risk
    parts = [(-1.0, old, sent_old & differs), (1.0, new, sent_new & differs)]
    who = np.concatenate([np.nonzero(mask)[0] for _, _, mask in parts])
    truth: Floats = np.concatenate([sign * slates.bad[mask] for sign, slates, mask in parts])
    seen: Floats = np.concatenate(
        [sign * judge_calls(s, slates.bad[mask], rng) for sign, slates, mask in parts]
    )
    h2 = draw_h2(who, seen, truth, s.human_slots - used, rng)
    n = s.evaluation_people
    first = stats.h1_estimates(
        h1.person, h1.judge, h1.human, h1.inclusion, n, 2000, (s.seed, 6, index)
    )
    second = stats.h2_estimates(
        h2.person, h2.judge, h2.human, h2.inclusion, n, 2000, (s.seed, 7, index)
    )
    out = {"changed_pairs": float(len(who)), "h1_pairs": float(used)}
    for name, found in (("h1", first), ("h2_d_bad", second)):
        out[f"{name}_humans_alone"] = found.human_only.width() / 2
        out[f"{name}_combined"] = found.combined.width() / 2
    return out


# --- Report --------------------------------------------------------------------------------


def load_rule() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(RULE_PATH.read_text())
    return loaded


def input_hash(s: Settings) -> str:
    """Hash of the code and settings that decide the result.

    Whole files, except ``gate``: only its threshold functions and grid, because the SEND / ASK
    / HOLD decision is added to that file later and does not touch the simulation.
    """
    digest = hashlib.sha256()
    for path in (Path(stats.__file__), Path(__file__), RULE_PATH):
        digest.update(path.read_bytes() + b"\0")
    parts: list[Callable[..., Any]] = [gate.loss_matrix, gate.choose_index, gate.choose_lambda]
    for function in parts:
        digest.update(inspect.getsource(function).encode() + b"\0")
    digest.update(gate.GRID.tobytes())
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
    return {
        "stated_true_d_bad": case.d_bad,
        "stated_true_d_good": case.d_good,
        "mean_true_d_bad": mean("true_d_bad"),
        "mean_true_d_good": mean("true_d_good"),
        "mean_changed_per_week": mean("changed"),
        "counts": {name: sum(row["result"] == name for row in rows) for name in _SEVERITY},
        "rules_fired": dict(sorted(fired.items())),
        "block_interval": [round(low, 4), round(high, 4)],
        "ship_interval": [round(ship_low, 4), round(ship_high, 4)],
        "worse_of_two_block": _share(rows, "worse_of_two", stats.BLOCK),
        "worse_of_two_ship": _share(rows, "worse_of_two", stats.SHIP),
        "mean_bad_morning_rate": mean("bad_morning"),
        "panels_with_bad_morning_rate_above_alpha": above / len(rows),
        "panels_sending_nothing": nothing / len(rows),
        "mean_coverage": mean("coverage"),
        "mean_empty_mornings": mean("empty_mornings"),
        "mean_good_jobs_kept": mean("good_kept"),
        "mean_bad_share_of_sent": mean("bad_share_of_sent"),
    }


def simulate(s: Settings, workers: int) -> dict[str, Any]:
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"  # read by the workers when they import numpy
    rule = load_rule()
    listed = cases(s, rule)
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        sent = float(
            np.mean(list(pool.map(partial(share_sent, s), range(s.pilot_panels), chunksize=20)))
        )
        summaries, details = [], {}
        for position, case in enumerate(listed):
            job = partial(run_panel, s, position, swap_rate(case, sent))
            rows = list(pool.map(job, range(s.panels), chunksize=10))
            summaries.append(
                {
                    "id": case.id,
                    "changed_per_week": case.changed_per_week,
                    "ship": _share(rows, "result", stats.SHIP),
                    "not_enough": _share(rows, "result", stats.NOT_ENOUGH),
                    "block": _share(rows, "result", stats.BLOCK),
                }
            )
            details[case.key] = _summary(case, rows, s)
            print(json.dumps(summaries[-1]), flush=True)
        swap = swap_rate(Case("harmless", s.label_changed), sent)
        labels = list(
            pool.map(partial(run_label_panel, s, swap), range(s.label_panels), chunksize=5)
        )
    widths = {key: round(float(np.mean([row[key] for row in labels])), 4) for key in labels[0]}
    return {
        "input_hash": input_hash(s),
        "assumptions": {
            "model": MODEL,
            "settings": asdict(s),
            "pilot_share_of_slots_sent": round(sent, 4),
            "case_details": details,
            "human_label_half_widths": {"panels": s.label_panels, **widths},
        },
        "panels": s.panels,
        "cases": summaries,
    }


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
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
