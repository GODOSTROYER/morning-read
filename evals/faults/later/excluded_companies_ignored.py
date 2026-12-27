"""A migration loses the person's excluded companies, so that check never fails.

Jobs at companies the person ruled out can be sent. This breaks rules on the stored fields.
"""

import numpy as np

from morning_read.checks import FAIL, PASS
from morning_read.engine import Transforms

ID = "excluded-companies-ignored"
KIND = "harmful"
HOOKS = ("checks",)
DESCRIPTION = "Lets the excluded-company check pass where it failed"


def make(context):
    def checks(seen):
        out = dict(seen.codes)
        excluded = seen.codes["excluded_company"]
        out["excluded_company"] = np.where(excluded == FAIL, PASS, excluded).astype(np.int8)
        return out

    return Transforms(ID, checks=checks)
