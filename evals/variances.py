"""What the slates of `base` say about the assumptions of `evals/simulate.py`.

`python -m evals.pipeline variances` writes `evals/measured_variances.json`. Its keys are
fields of `evals.simulate.Settings`, so the file is a settings file for the simulation as it is.
It uses the slates of the dev and calibration people and their code labels.

| Setting | Measured as |
|---|---|
| `employers` | Different employers in the slates |
| `employer_size_exponent` | The exponent that gives as many same-employer pairs as the slates hold |
| `bad_share` | Share of slate jobs that are bad |
| `score_strength` | Slope of bad on the standardised log-odds of the risk score |
| `visible_employer_share`, `visible_person_share` | Covariance of that score between two jobs of one employer, and of one person |
| `hidden_employer_sd`, `hidden_person_sd` | The same for what the score misses, on the log-odds scale |

The simulation lets quality vary in two ways that need more than `base` to measure
(`touch_shape`, `quality_shift`), and code labels never say `cannot_tell`. Those keep their
assumed values.
"""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING, Any, Final

import numpy as np
import numpy.typing as npt

from morning_read import replay

if TYPE_CHECKING:
    from evals.pipeline import World

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]

DECIMALS: Final = 4


def measure(world: World, splits: tuple[str, ...] = ("dev", "calibrate")) -> dict[str, Any]:
    """The settings, measured on the slates that `base` offers the people of `splits`."""
    from evals.pipeline import slates

    if "evaluate" in splits:
        raise ValueError("variances come from dev and calibration people only")
    offered = slates(world, "base")
    who = world.scene.panel.indices([p for split in splits for p in world.ids(split)])
    filled = offered.openings[who] >= 0
    bad = offered.lookup(world.labels["code"] == replay.BAD, False)[who][filled]
    person = np.nonzero(filled)[0]
    employer = world.scene.corpus.company_of[offered.openings[who][filled]]
    return estimate(person, employer, offered.risks[who][filled], bad)


def estimate(
    person: Ints, employer: Ints, risk: Floats, bad: npt.NDArray[np.bool_]
) -> dict[str, Any]:
    """The settings behind some slate jobs, given one entry per job.

    Shared parts show up as covariance between two jobs of one employer held by different people,
    or of one person at different employers. Pairs that share both say nothing about either.
    """
    odds = np.log(np.clip(risk, 1e-6, 1 - 1e-6))
    odds = odds - np.log1p(-np.clip(risk, 1e-6, 1 - 1e-6))
    z = (odds - odds.mean()) / odds.std()
    outcome, ones = bad.astype(np.float64), np.ones(len(bad))
    shift, slope = _logistic(z, outcome)
    fitted = 1.0 / (1.0 + np.exp(-(shift + slope * z)))
    miss, weight = outcome - fitted, fitted * (1.0 - fitted)

    # `fitted` averages over the hidden parts, which flattens the curve by `sqrt(stretch)`
    # (the approximation the simulation uses too). To first order the covariance of two misses
    # is then the shared variance over `stretch`, times both weights.
    by_employer = max(0.0, _pairs(miss, employer, person) / _pairs(weight, employer, person))
    by_person = max(0.0, _pairs(miss, person, employer) / _pairs(weight, person, employer))
    flattened = math.pi / 8.0 * (by_employer + by_person)
    if flattened >= 0.9:
        raise ValueError("the hidden parts are too large to measure this way")
    stretch = 1.0 / (1.0 - flattened)

    employers = len(np.unique(employer))
    everyone = np.zeros(len(bad), dtype=np.int64)
    meeting = _pairs(ones, employer, person) / _pairs(ones, everyone, person)
    found = {
        "employers": employers,
        "employer_size_exponent": _size_exponent(employers, meeting),
        "bad_share": float(outcome.mean()),
        "score_strength": slope * math.sqrt(stretch),
        "visible_employer_share": _mean_product(z, employer, person),
        "visible_person_share": _mean_product(z, person, employer),
        "hidden_employer_sd": math.sqrt(by_employer * stretch),
        "hidden_person_sd": math.sqrt(by_person * stretch),
    }
    return {name: round(value, DECIMALS) for name, value in sorted(found.items())}


def to_json(settings: dict[str, Any]) -> str:
    return json.dumps(settings, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _pairs(values: Floats, same: Ints, other: Ints) -> float:
    """Sum of products over ordered pairs of jobs that share `same` and differ in `other`."""
    groups = np.bincount(same, values)
    both = np.unique(np.stack([same, other]), axis=1, return_inverse=True)[1].ravel()
    return float((groups**2).sum() - (np.bincount(both, values) ** 2).sum())


def _mean_product(z: Floats, same: Ints, other: Ints) -> float:
    return max(0.0, _pairs(z, same, other) / _pairs(np.ones(len(z)), same, other))


def _size_exponent(employers: int, meeting: float) -> float:
    """The exponent at which two jobs share an employer with chance `meeting`."""
    ranks = np.arange(1, employers + 1, dtype=np.float64)
    low, high = 0.0, 5.0
    for _ in range(60):
        middle = (low + high) / 2
        size = ranks**-middle
        if float(((size / size.sum()) ** 2).sum()) < meeting:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _logistic(z: Floats, outcome: Floats) -> tuple[float, float]:
    """Intercept and slope of a plain logistic regression on one column."""
    if outcome.min() == outcome.max():
        raise ValueError("need both good and bad jobs")
    design = np.stack([np.ones(len(z)), z], axis=1)
    beta = np.zeros(2)
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-(design @ beta)))
        curve = (design * (p * (1 - p))[:, None]).T @ design
        step = np.linalg.solve(curve, design.T @ (outcome - p))
        beta = beta + step
        if np.abs(step).max() < 1e-12:
            break
    return float(beta[0]), float(beta[1])
