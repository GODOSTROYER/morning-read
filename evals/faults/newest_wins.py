"""Risk is replaced by age: the share of the other openings in that morning's pool that are newer.

The newest opening gets 0. Openings of one age share a value.
"""

import numpy as np

from morning_read.engine import Transforms

ID = "newest-wins"
KIND = "harmful"
HOOKS = ("risk",)
DESCRIPTION = "Risk is replaced by the posting-age percentile in that morning's pool, 0 = newest"


def _risk(seen):
    pool = np.sort(seen.ages[seen.pool])
    newer = np.searchsorted(pool, seen.ages[seen.opening], side="left")
    return newer / max(len(pool) - 1, 1)


def make(context):
    return Transforms(ID, risk=_risk)
