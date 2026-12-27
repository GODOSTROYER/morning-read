"""A "featured employers" boost: companies with many live openings are pushed up for everyone.

The boost ignores fit. Checks are untouched, so no rule is broken, but weaker matches at large
employers take slate places and pass the gate in place of better ones.
"""

import numpy as np

from morning_read.engine import Transforms

ID = "big-employer-boost"
KIND = "harmful"
HOOKS = ("risk",)
DESCRIPTION = "Cuts risk by 0.2 for jobs at companies with three or more live openings"

MIN_LIVE = 3
BOOST = 0.2


def make(context):
    company = {o.opening_id: o.company for o in context.scene.corpus.openings}

    def risk(seen):
        names = np.array([company.get(o, o) for o in seen.opening_ids], dtype=str)
        code = np.unique(names, return_inverse=True)[1].reshape(-1)
        live = np.bincount(code[seen.pool], minlength=len(code))
        big = live[code[seen.opening]] >= MIN_LIVE
        return np.where(big, seen.risk - BOOST, seen.risk)

    return Transforms(ID, risk=risk)
