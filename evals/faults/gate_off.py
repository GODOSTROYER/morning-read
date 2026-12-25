"""The threshold is 1, whatever was chosen, so every slate place is sent."""

from morning_read.engine import Transforms

ID = "gate-off"
KIND = "harmful"
HOOKS = ("lambda_override",)
DESCRIPTION = "The threshold is 1, so nothing in the slate is held for risk"


def make(context):
    return Transforms(ID, lambda_override=lambda _: 1.0)
