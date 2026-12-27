"""Inputs known on the sent date, the leak check that guards them, and the policies."""

from __future__ import annotations

import datetime as dt
import re
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np

from morning_read.stats import Floats

from .columns import COLUMNS, OUTCOMES, PROTECTED_WORDS, SKILL_SEPARATOR
from .rows import FOLLOW_UP_DAYS, Process

PRIOR_WEIGHT = 5.0
"""How many processes the overall rate counts for in a job's smoothed past rate."""
RIDGE = 1.0
CHECKED_DAYS = 25


class LeakError(ValueError):
    """An input uses something that was not known on the sent date, or a forbidden column."""


class History:
    """Past processes. It answers only from those sent more than 60 days before the given day."""

    def __init__(self, processes: Sequence[Process]) -> None:
        by_job: dict[str | None, list[Process]] = defaultdict(list)
        for process in sorted(processes, key=lambda p: p.sent):
            by_job[process.job].append(process)
            by_job[None].append(process)
        self._days = {job: [p.sent for p in rows] for job, rows in by_job.items()}
        self._interviews = {
            job: np.cumsum([0, *(p.interviewed for p in rows)]).tolist()
            for job, rows in by_job.items()
        }

    def settled(self, job: str | None, day: int) -> tuple[int, int]:
        """Processes and interviews of one job, or of all jobs with ``None``."""
        if job not in self._days:
            return 0, 0
        n = bisect_left(self._days[job], day - FOLLOW_UP_DAYS)
        return n, int(self._interviews[job][n])

    def past_rate(self, job: str, day: int) -> float:
        """The job's rate, pulled towards the rate of all jobs known on the same day."""
        n_all, k_all = self.settled(None, day)
        n, k = self.settled(job, day)
        return (k + PRIOR_WEIGHT * (k_all + 1) / (n_all + 2)) / (n + PRIOR_WEIGHT)


@dataclass(frozen=True)
class Known:
    """What an input may look at: the job, the sent day, and the columns it declared."""

    job: str
    sent: int
    cells: Mapping[str, str]


@dataclass(frozen=True)
class Feature:
    name: str
    columns: tuple[str, ...]
    """The file's columns it reads. Reading any other is a `KeyError`."""
    build: Callable[[Known, History], float]


def _skills(text: str) -> set[str]:
    return {part.strip().casefold() for part in text.split(SKILL_SEPARATOR)} - {""}


def skill_overlap(known: Known, history: History) -> float:
    """Share of the job's skills that the candidate lists; 0 if the job lists none."""
    wanted = _skills(known.cells[COLUMNS["job_skills"]])
    held = _skills(known.cells[COLUMNS["candidate_skills"]])
    return len(wanted & held) / len(wanted) if wanted else 0.0


PAST_RATE = Feature("past_rate", (), lambda known, past: past.past_rate(known.job, known.sent))
PAST_COUNT = Feature(
    "past_count", (), lambda known, past: float(np.log1p(past.settled(known.job, known.sent)[0]))
)
OVERLAP = Feature(
    "skill_overlap", (COLUMNS["candidate_skills"], COLUMNS["job_skills"]), skill_overlap
)
FEATURES = (PAST_RATE, PAST_COUNT, OVERLAP)


# --- Leak check ----------------------------------------------------------------------------


def _forbidden(column: str) -> bool:
    words = set(re.findall(r"[a-z]+", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", column).casefold()))
    outcomes = {COLUMNS[name].casefold() for name in OUTCOMES}
    return column.casefold() in outcomes or bool(words & PROTECTED_WORDS)


def _dates(text: str) -> list[int]:
    found = []
    for match in re.findall(r"\d{4}-\d{2}-\d{2}", text):
        try:
            found.append(dt.date.fromisoformat(match).toordinal())
        except ValueError:
            continue
    return found


def _build(features: Sequence[Feature], rows: Sequence[Process], history: History) -> Floats:
    table = np.empty((len(rows), len(features)))
    for r, row in enumerate(rows):
        for c, feature in enumerate(features):
            cells = {name: row.cells[name] for name in feature.columns}
            table[r, c] = feature.build(Known(row.job, row.sent, cells), history)
    return table


def check_leaks(
    features: Sequence[Feature], rows: Sequence[Process], everything: Sequence[Process]
) -> None:
    """Raise `LeakError` if an input could know the future.

    1. No input declares an outcome or a protected column.
    2. No cell it reads holds a date after that row's sent date.
    3. Its value for a row stays the same when processes sent later are removed and every
       outcome not yet settled on that day is reversed. Tried on up to 25 days.
    """
    for feature in features:
        for column in feature.columns:
            if _forbidden(column):
                raise LeakError(f"input {feature.name} uses the forbidden column {column}")
            if any(day > row.sent for row in rows for day in _dates(row.cells[column])):
                raise LeakError(f"input {feature.name}: {column} is dated after the sent date")
    days = sorted({row.sent for row in rows})
    picked = np.unique(np.linspace(0, len(days) - 1, min(CHECKED_DAYS, len(days))).astype(int))
    full = History(everything)
    for day in (days[i] for i in picked):
        then = [
            p if p.sent < day - FOLLOW_UP_DAYS else replace(p, interviewed=not p.interviewed)
            for p in everything
            if p.sent <= day
        ]
        today = [row for row in rows if row.sent == day]
        changed = _build(features, today, full) != _build(features, today, History(then))
        for c, feature in enumerate(features):
            if changed[:, c].any():
                raise LeakError(f"input {feature.name} changes with what happened later")


def feature_table(
    features: Sequence[Feature], rows: Sequence[Process], everything: Sequence[Process]
) -> Floats:
    """``[rows, features]``. The only way to build inputs: the leak check always runs first."""
    check_leaks(features, rows, everything)
    return _build(features, rows, History(everything))


# --- Policies ------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Logistic:
    """Logistic regression with a small ridge penalty on standardised inputs."""

    mean: Floats
    scale: Floats
    weights: Floats

    @classmethod
    def fit(cls, x: Floats, y: Floats) -> Logistic:
        if y.min() == y.max():
            raise ValueError("the training block needs rows with and without an interview")
        mean, scale = x.mean(axis=0), x.std(axis=0)
        scale = np.where(scale > 1e-12, scale, 1.0)
        design = np.column_stack([np.ones(len(x)), (x - mean) / scale])
        penalty = np.full(design.shape[1], RIDGE)
        penalty[0] = 0.0

        def cost(w: Floats) -> float:
            z = design @ w
            return float(np.sum(np.logaddexp(0.0, z) - y * z) + 0.5 * np.sum(penalty * w * w))

        weights = np.zeros(design.shape[1])
        for _ in range(100):  # Newton steps, halved while they do not help
            p = _sigmoid(design @ weights)
            slope = design.T @ (p - y) + penalty * weights
            curve = (design * (p * (1 - p))[:, None]).T @ design + np.diag(penalty)
            step = np.linalg.solve(curve, slope)
            while cost(weights - step) > cost(weights) and np.abs(step).max() > 1e-10:
                step = step / 2
            weights = weights - step
            if np.abs(step).max() < 1e-10:
                break
        return cls(mean, scale, weights)

    def predict(self, x: Floats) -> Floats:
        z = self.weights[0] + ((x - self.mean) / self.scale) @ self.weights[1:]
        return _sigmoid(z)


def _sigmoid(z: Floats) -> Floats:
    return np.asarray(1.0 / (1.0 + np.exp(-np.clip(z, -500, 500))), dtype=np.float64)


SEND_ALL, JOB_RATE, SKILLS, LOGISTIC = (
    "send all",
    "job's past rate",
    "skill overlap",
    "logistic regression",
)
POLICIES = (SEND_ALL, JOB_RATE, SKILLS, LOGISTIC)


@dataclass(frozen=True, eq=False)
class Scored:
    order: Floats
    """Higher is sent sooner. Equal values share their places."""
    chance: Floats
    """The stated chance of an interview, for the Brier score and the limit."""


class Policies:
    """The four policies, fitted on the training block only. Columns are those of FEATURES."""

    def __init__(self, x: Floats, y: Floats) -> None:
        self._rate = float(y.mean())
        self._skills = Logistic.fit(x[:, 2:3], y)
        self._full = Logistic.fit(x, y)

    def score(self, x: Floats) -> dict[str, Scored]:
        full = self._full.predict(x)
        return {
            SEND_ALL: Scored(np.zeros(len(x)), np.full(len(x), self._rate)),
            JOB_RATE: Scored(x[:, 0], x[:, 0]),
            SKILLS: Scored(x[:, 2], self._skills.predict(x[:, 2:3])),
            LOGISTIC: Scored(full, full),
        }
