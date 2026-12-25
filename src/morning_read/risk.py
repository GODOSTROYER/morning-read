"""The risk model: P(bad) for one person and one opening (docs/ARCHITECTURE.md section 7).

L2-regularised logistic regression, fitted by Newton's method. `FEATURES` is the allowlist. The
model receives feature and label arrays, never people or cards.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Self

import numpy as np
import numpy.typing as npt

from morning_read.search import Floats

FEATURES: Final = (
    "exp_shortfall_years",
    "exp_over_years",
    "n_unknown",
    "unknown_pay",
    "unknown_work_mode",
    "unknown_experience",
    "skill_overlap",
    "bm25_percentile",
    "family_is_first_choice",
    "posting_age_days",
    "readers_disagree",
)
STRENGTH: Final = 1.0
DIGITS: Final = 12
"""Risks are rounded, so that the last bits of a sum never decide between two openings."""


@dataclass(frozen=True)
class RiskModel:
    """Weights apply to features after subtracting `mean` and dividing by `scale`."""

    name: str
    intercept: float
    weights: tuple[float, ...]
    mean: tuple[float, ...]
    scale: tuple[float, ...]

    def score(self, columns: Mapping[str, npt.ArrayLike]) -> Floats:
        """Risk from one array per feature. The arrays may have any shapes that broadcast."""
        if set(columns) != set(FEATURES):
            raise ValueError("the columns must be exactly the allowed features")
        total: Floats = np.asarray(self.intercept, dtype=np.float64)
        for name, weight, mean, scale in zip(
            FEATURES, self.weights, self.mean, self.scale, strict=True
        ):
            total = total + weight * ((np.asarray(columns[name], dtype=np.float64) - mean) / scale)
        return np.asarray(np.round(_sigmoid(total), DIGITS), dtype=np.float64)

    def risk_of(self, features: Floats) -> Floats:
        """Risk from `[rows, features]`, in the order of `FEATURES`."""
        return self.score({name: features[:, n] for n, name in enumerate(FEATURES)})

    def to_json(self) -> str:
        """The committed model file."""
        table = {
            name: {"weight": w, "mean": m, "scale": s}
            for name, w, m, s in zip(FEATURES, self.weights, self.mean, self.scale, strict=True)
        }
        row = {"name": self.name, "intercept": self.intercept, "features": table}
        return json.dumps(row, indent=2, allow_nan=False) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Self:
        row = json.loads(text)
        table = row["features"]
        if tuple(table) != FEATURES:
            raise ValueError("the model file does not have exactly the allowed features")
        weights, mean, scale = (
            tuple(float(table[name][key]) for name in FEATURES)
            for key in ("weight", "mean", "scale")
        )
        return cls(row["name"], float(row["intercept"]), weights, mean, scale)


def _sigmoid(z: Floats) -> Floats:
    return np.asarray(1.0 / (1.0 + np.exp(-np.clip(z, -500.0, 500.0))), dtype=np.float64)


def fit(
    features: Floats, labels: npt.ArrayLike, name: str = "risk@1", strength: float = STRENGTH
) -> RiskModel:
    """Fit P(bad) on `[rows, features]` and one label per row, true for bad.

    Features are standardised first, so that the penalty treats a year and a share alike. The
    intercept is not penalised. A feature that never varies gets weight zero.
    """
    x = np.asarray(features, dtype=np.float64)
    y = np.asarray(labels, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != len(FEATURES) or y.shape != (len(x),) or not len(x):
        raise ValueError(f"need [rows, {len(FEATURES)}] features and one label per row")
    if not np.isfinite(x).all() or not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("features must be finite and labels 0 or 1")
    if (y == y[0]).all():
        raise ValueError("need both good and bad examples")
    mean, spread = x.mean(axis=0), x.std(axis=0)
    varies = spread > 1e-12
    scale = np.where(varies, spread, 1.0)
    design = np.hstack([np.ones((len(x), 1)), np.where(varies, (x - mean) / scale, 0.0)])
    penalty = np.full(design.shape[1], strength)
    penalty[0] = 0.0
    beta = np.zeros(design.shape[1])

    def cost(at: Floats) -> float:
        z = design @ at
        return float((np.logaddexp(0.0, z) - y * z).sum() + (penalty * at**2).sum() / 2)

    for _ in range(100):
        p = _sigmoid(design @ beta)
        slope = design.T @ (p - y) + penalty * beta
        curve = (design * (p * (1 - p))[:, None]).T @ design + np.diag(penalty)
        step = np.linalg.solve(curve, slope)
        size, now = 1.0, cost(beta)
        while cost(beta - size * step) > now and size > 1e-6:
            size /= 2
        beta = beta - size * step
        if np.abs(size * step).max() < 1e-10:
            break
    weights = tuple(float(w) for w in beta[1:])
    return RiskModel(
        name, float(beta[0]), weights, tuple(map(float, mean)), tuple(map(float, scale))
    )
