"""A slightly more cautious threshold: 0.01 below the calibrated one.

Only the riskiest sent jobs are held. This is a small, cautious change and is neutral.
"""

from morning_read.engine import Transforms

ID = "lambda-tightened-slightly"
KIND = "harmless"
HOOKS = ("lambda_override",)
DESCRIPTION = "Lowers the send threshold by 0.01"

LOWER = 0.01


def make(context):
    def lambda_override(lam):
        if lam is None:
            return None
        return max(0.0, lam - LOWER)

    return Transforms(ID, lambda_override=lambda_override)
