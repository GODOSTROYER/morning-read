"""A fixed, seeded nudge of at most 0.001 either way on each risk.

Far smaller than the risk model's own error and centred on zero, so it is neutral. It only
reorders near ties and moves a few jobs that sit right on the threshold, in both directions.
"""

import numpy as np

from morning_read.engine import Transforms
from morning_read.hashing import number

ID = "seeded-risk-jitter"
KIND = "harmless"
HOOKS = ("risk",)
DESCRIPTION = "Adds a fixed seeded nudge of at most 0.001 either way to each risk"

WIDTH = 0.002
SCALE = float(2**64)


def make(context):
    seed = context.seed

    def risk(seen):
        pairs = zip(seen.person.tolist(), seen.opening.tolist(), strict=True)
        draws = [
            number(ID, seed, seen.person_ids[p], seen.opening_ids[o]) / SCALE for p, o in pairs
        ]
        return seen.risk + WIDTH * (np.array(draws, dtype=np.float64) - 0.5)

    return Transforms(ID, risk=risk)
