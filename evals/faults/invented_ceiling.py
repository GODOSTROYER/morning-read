"""An open-ended minimum of N years is read as "N to N + 1 years", and the ceiling is hard.

The policy allows two years above a stated maximum, and a field cannot say "no tolerance". So the
`fields` hook writes the ceiling, which the risk score then sees, and the `checks` hook holds
people to it. Maximums that a posting really states keep the policy's tolerance.
"""

from collections.abc import Callable, Mapping

from morning_read.checks import Codes
from morning_read.engine import ChecksSeen, Transforms
from morning_read.schemas import CheckName, Experience, MergedField

ID = "invented-ceiling"
KIND = "harmful"
HOOKS = ("fields", "checks")
DESCRIPTION = "An open-ended minimum gets a ceiling one year higher, with no tolerance"
CEILING_YEARS = 1.0

Fields = Mapping[str, MergedField]


def _with_ceiling(above: float) -> Callable[[Fields], Fields]:
    """A `fields` hook that puts a maximum `above` years over every open-ended minimum."""

    def hook(fields: Fields) -> Fields:
        field = fields.get("experience_years")
        if field is None or not isinstance(field.value, Experience):
            return fields
        # `model_copy` does not validate, so `above` may be negative. See `make`.
        alternatives = [
            a.model_copy(update={"max": a.min + above})
            if a.max is None and a.min is not None
            else a
            for a in field.value.alternatives
        ]
        value = field.value.model_copy(update={"alternatives": alternatives})
        return {**fields, "experience_years": field.model_copy(update={"value": value})}

    return hook


def make(context):
    # Lowering the ceiling by the tolerance gives the engine's own check a hard ceiling. Only
    # the check sees these values; the risk score sees the ceiling itself.
    tolerance = context.policy.checks.experience.over_tolerance_years
    hard = context.scene.with_fields(_with_ceiling(CEILING_YEARS - tolerance))

    def checks(seen: ChecksSeen) -> Mapping[CheckName, Codes]:
        return {**seen.codes, "experience": hard.check_codes(context.policy)["experience"]}

    return Transforms(ID, fields=_with_ceiling(CEILING_YEARS), checks=checks)
