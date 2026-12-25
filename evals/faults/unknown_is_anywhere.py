"""An unknown location passes. A location that hangs on an unconfirmed change stays held."""

import numpy as np

from morning_read.checks import PASS, UNKNOWN
from morning_read.engine import Transforms

ID = "unknown-is-anywhere"
KIND = "harmful"
HOOKS = ("checks",)
DESCRIPTION = "Unknown location passes"


def _checks(seen):
    location = seen.codes["location"]
    return {**seen.codes, "location": np.where(location == UNKNOWN, PASS, location)}


def make(context):
    return Transforms(ID, checks=_checks)
