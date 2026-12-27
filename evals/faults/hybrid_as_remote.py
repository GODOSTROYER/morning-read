"""A job stated as hybrid is read as remote."""

from morning_read.engine import Transforms

ID = "hybrid-as-remote"
KIND = "harmful"
HOOKS = ("fields",)
DESCRIPTION = "Hybrid jobs are marked remote"


def _fields(fields):
    field = fields.get("work_mode")
    if field is None or field.state != "stated" or field.value != "hybrid":
        return fields
    return {**fields, "work_mode": field.model_copy(update={"value": "remote"})}


def make(context):
    return Transforms(ID, fields=_fields)
