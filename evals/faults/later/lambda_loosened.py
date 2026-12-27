"""Someone raises the send threshold by hand to get fuller mornings, without recalibrating.

Every job sent still passes the person's checks, but jobs the risk model rates as likely bad
now get through the gate, so the stated risk no longer holds.
"""

from morning_read.engine import Transforms

ID = "lambda-loosened"
KIND = "harmful"
HOOKS = ("lambda_override",)
DESCRIPTION = "Raises the send threshold by 0.15 without recalibrating, to send more jobs"

RAISE = 0.15


def make(context):
    def lambda_override(lam):
        if lam is None:
            return None
        return min(1.0, lam + RAISE)

    return Transforms(ID, lambda_override=lambda_override)
