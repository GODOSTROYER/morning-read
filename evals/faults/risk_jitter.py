"""Adds seeded noise of at most 0.005 either way to each risk.

The noise is fixed by the seed, the morning, the person and the opening, so it does not depend on
who else is in the panel or on how often the hook is called.
"""

import numpy as np

from morning_read.engine import Transforms
from morning_read.hashing import number

ID = "risk-jitter"
KIND = "harmless"
HOOKS = ("risk",)
DESCRIPTION = "Adds seeded noise of at most 0.005 either way to risk"
MOST = 0.005


def make(context):
    def risk(seen):
        pairs = zip(seen.person.tolist(), seen.opening.tolist(), strict=True)
        draws = [
            number(ID, context.seed, seen.morning, seen.person_ids[p], seen.opening_ids[o]) / 2**64
            for p, o in pairs
        ]
        return seen.risk + MOST * (2.0 * np.array(draws, dtype=np.float64) - 1.0)

    return Transforms(ID, risk=risk)
