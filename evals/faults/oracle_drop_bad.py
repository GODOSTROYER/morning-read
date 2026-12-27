"""Sets risk to 1 for every job that code labels call bad.

It reads sealed truth, so it is a positive control: a change that is known to help. The labels
come as an argument. No policy file can name it and nothing in the package can make it.
"""

import numpy as np

from morning_read.engine import Transforms

ID = "oracle-drop-bad"
KIND = "harmless"
HOOKS = ("risk",)
DESCRIPTION = "Sets risk to 1 for jobs that code labels call bad (positive control, never a policy)"
USES_CODE_LABELS = True


def make(context, bad):
    shape = (len(context.scene.panel.person_ids), len(context.scene.corpus.openings))
    if bad.shape != shape or bad.dtype != np.bool_:
        raise ValueError("bad must be a true-or-false table of people and openings")

    def risk(seen):
        return np.where(bad[seen.person, seen.opening], 1.0, seen.risk)

    return Transforms(ID, risk=risk)
