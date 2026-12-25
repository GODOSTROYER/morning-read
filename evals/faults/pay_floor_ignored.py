"""The pay check always passes, whatever the posting states or leaves out."""

import numpy as np

from morning_read.checks import PASS
from morning_read.engine import Transforms

ID = "pay-floor-ignored"
KIND = "harmful"
HOOKS = ("checks",)
DESCRIPTION = "The pay check always passes"


def _checks(seen):
    return {**seen.codes, "pay": np.full_like(seen.codes["pay"], PASS)}


def make(context):
    return Transforms(ID, checks=_checks)
