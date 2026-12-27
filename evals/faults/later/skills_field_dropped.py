"""A parser regression drops the skills list of every posting.

Skills feed no check, so nothing that is sent breaks a rule. They do feed skill overlap and the
search score, so the risk model loses its main sign of fit and ranks jobs worse.
"""

from morning_read.engine import Transforms

ID = "skills-field-dropped"
KIND = "harmful"
HOOKS = ("fields",)
DESCRIPTION = "Drops the skills field from every posting, so ranking no longer sees skills"


def make(context):
    def fields(found):
        return {name: field for name, field in found.items() if name != "skills"}

    return Transforms(ID, fields=fields)
