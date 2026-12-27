"""Hybrid jobs are read as remote, the mistake of trusting a board's "is remote" flag.

Remote-only people get hybrid jobs, and the remote rule lets jobs in other cities pass the
location check. This breaks rules on the stored fields.
"""

from morning_read.engine import Transforms

ID = "hybrid-read-as-remote"
KIND = "harmful"
HOOKS = ("fields",)
DESCRIPTION = "Reads every stated hybrid job as remote"


def make(context):
    def fields(found):
        mode = found.get("work_mode")
        if mode is None or mode.state != "stated" or mode.value != "hybrid":
            return found
        out = dict(found)
        out["work_mode"] = mode.model_copy(update={"value": "remote"})
        return out

    return Transforms(ID, fields=fields)
