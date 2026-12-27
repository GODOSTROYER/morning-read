"""Among one person's jobs within 0.01 risk of each other, the newer one comes first.

From the lowest risk up, a group is every job within 0.01 of the group's lowest. The risks of a
group stay the same and are handed out again, the lowest to the newest. So no risk moves by more
than 0.01, and the gate sees the same risks as before.
"""

import numpy as np

from morning_read.engine import Transforms

ID = "near-tie-newer"
KIND = "harmless"
HOOKS = ("risk",)
DESCRIPTION = "Among jobs within 0.01 risk of each other, prefers the newer"
NEAR = 0.01
ROUNDING = 1e-12
STEP = 1e-11
"""Keeps equal risks of different ages apart, or the engine's tie hash would undo the choice."""


def _risk(seen):
    new = seen.risk.copy()
    ages = seen.ages[seen.opening]
    order = np.lexsort((seen.opening, seen.risk, seen.person))
    starts = np.flatnonzero(np.diff(seen.person[order], prepend=-1))
    for rows in np.split(order, starts[1:]):
        risks = seen.risk[rows]
        start = 0
        while start < len(rows):
            end = int(np.searchsorted(risks, risks[start] + NEAR + ROUNDING, side="right"))
            group = rows[start:end]
            if len(np.unique(ages[group])) > 1:
                newest_first = group[np.argsort(ages[group], kind="stable")]
                steps = STEP * np.cumsum(np.diff(ages[newest_first], prepend=-1.0) > 0)
                new[newest_first] = np.maximum.accumulate(risks[start:end] - steps) + steps
            start = end
    return new


def make(context):
    return Transforms(ID, risk=_risk)
