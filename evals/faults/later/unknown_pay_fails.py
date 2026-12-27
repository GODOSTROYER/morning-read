"""A refactor maps an unknown pay check to a fail.

Few postings state pay in rupees, so anyone with a pay floor loses almost every job. Only jobs
are removed, so no rule is broken, but mornings empty and good jobs are lost.
"""

import numpy as np

from morning_read.checks import FAIL, UNKNOWN
from morning_read.engine import Transforms

ID = "unknown-pay-fails"
KIND = "harmful"
HOOKS = ("checks",)
DESCRIPTION = "Treats an unknown pay check as a fail, ruling out jobs that state no pay"


def make(context):
    def checks(seen):
        out = dict(seen.codes)
        pay = seen.codes["pay"]
        out["pay"] = np.where(pay == UNKNOWN, FAIL, pay).astype(np.int8)
        return out

    return Transforms(ID, checks=checks)
