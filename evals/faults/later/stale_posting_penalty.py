"""A small extra caution for postings open two months or more, which are more often filled.

The penalty only raises risk, slightly, on old postings. It is neutral to mildly helpful.
"""

import numpy as np

from morning_read.engine import Transforms

ID = "stale-posting-penalty"
KIND = "harmless"
HOOKS = ("risk",)
DESCRIPTION = "Adds 0.03 to the risk of postings published 60 or more days ago"

OLD_DAYS = 60.0
PENALTY = 0.03


def make(context):
    def risk(seen):
        old = seen.ages[seen.opening] >= OLD_DAYS
        return np.where(old, seen.risk + PENALTY, seen.risk)

    return Transforms(ID, risk=risk)
