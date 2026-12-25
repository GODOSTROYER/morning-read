"""The send gate: choosing the risk threshold (docs/EVAL_PLAN.md section 4).

The threshold is chosen by conformal risk control on calibration people. For each person the
loss at a threshold is the share of mornings with at least one bad job sent. The slate is fixed
before the threshold is applied, so a looser threshold can only add sends and the loss can only
rise.

The SEND / ASK / HOLD decision joins this file in M6.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

Floats = npt.NDArray[np.float64]
Bools = npt.NDArray[np.bool_]

GRID: Floats = np.linspace(0.0, 1.0, 201)
"""The fixed 201-point grid, from strict to loose."""

_ROUNDING = 1e-12


def loss_matrix(risks: Floats, bad: Bools, grid: Floats = GRID) -> Floats:
    """Loss of each person at each grid point: the share of mornings with a bad send.

    ``risks`` is ``[people, mornings, slots]`` with NaN for an empty slot, and ``bad`` has the
    same shape. A slot is sent when its risk is at or below the threshold. The number of
    mornings is read from the array, so the stress test can pass fewer than five.
    """
    risks = np.asarray(risks, dtype=np.float64)
    bad = np.asarray(bad, dtype=np.bool_)
    if risks.ndim != 3 or risks.shape != bad.shape:
        raise ValueError("risks and bad must both be [people, mornings, slots]")
    lowest_bad = np.where(bad & ~np.isnan(risks), risks, np.inf).min(axis=2, initial=np.inf)
    hit = lowest_bad[:, :, None] <= grid[None, None, :]
    return np.asarray(hit.mean(axis=1), dtype=np.float64)


def choose_index(losses: Floats, alpha: float) -> int | None:
    """Last grid position that passes before the first failure, or None if the first fails."""
    n = losses.shape[0]
    if n == 0:
        raise ValueError("no calibration people")
    passes = (losses.sum(axis=0) + 1.0) / (n + 1.0) <= alpha + _ROUNDING
    if passes.all():
        return len(passes) - 1
    first_failure = int(np.argmin(passes))
    return first_failure - 1 if first_failure > 0 else None


def choose_lambda(risks: Floats, bad: Bools, alpha: float, grid: Floats = GRID) -> float | None:
    """The chosen threshold, or None when no grid point qualifies (hold everything)."""
    index = choose_index(loss_matrix(risks, bad, grid), alpha)
    return None if index is None else float(grid[index])
