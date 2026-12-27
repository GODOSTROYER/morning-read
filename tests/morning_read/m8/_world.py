"""The invented demo of the first release, with recorded messages and secondary results added.

THE NUMBERS IN THE REPORT ARE MADE UP. They are not results of anything.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from morning_read.web.demo import OLD, SECONDARY, Demo
from morning_read.web.report import Report
from tests.morning_read.r1 import _world as first

SCRIPTED = "My father is unwell, so I'm back in Jaipur for now."
PARAPHRASES = (
    "Dad has not been keeping well, I am back in Jaipur for a while.",
    "I have moved back to Jaipur temporarily because papa is in hospital.",
    "Staying in Jaipur these days to look after my father.",
    "My father is not well so Jaipur is where I will be for the next few weeks",
    "Had to rush home to Jaipur, dad fell sick, will see how long it takes",
)
"""Invented rewordings of the recorded example. They were written before the pages were."""
SPLIT = (
    "every recorded scoring of the evaluation people, a report's own run included; one run counts "
    "once for each policy and label source it scored; by policy: stretch-1y 7"
)
"""In the words of `evals/run.py`."""
P_VALUE = "Holm-adjusted p-value"
"""The unit that `evals/secondary.py` writes."""
RESULTS = (
    "Secondary: harm found", "Secondary: within the margins", "Secondary: not enough evidence",
)  # fmt: skip


def report(world: Demo) -> dict[str, Any]:
    made = first.report(world)
    made["metrics"] += [
        first.row("stress.bad_morning_rate", 0.187, "share of mornings"),
        first.row("stress.empty_mornings", 0.523, "share of mornings"),
        first.row("evaluation_runs", 7, "recorded scorings", "none", n=None, reason=SPLIT),
    ]
    for policy in SECONDARY:
        made["metrics"] += [
            first.row(f"harm_p:{policy}", 0.0312, P_VALUE, reason="corrected for three policies"),
            first.row(f"within_p:{policy}", 0.4, P_VALUE, reason="corrected for three policies"),
            first.row(f"d_bad.without_one_company:{policy}", 0.02, "jobs per person-week"),
            first.row(f"d_good.without_one_morning:{policy}", -0.6, "jobs per person-week"),
        ]
    made["comparisons"] += [
        secondary(world, policy, RESULTS[n]) for n, policy in enumerate(SECONDARY)
    ]
    return made


def secondary(world: Demo, policy: str, result: str) -> dict[str, Any]:
    share = "share of mornings"
    return {
        "new": policy, "old": OLD, "role": "secondary", "label_source": "code",
        "result": result, "result_reason": None, "rule_fired": None, "label_coverage": 0.98,
        "versions": [{"cannot_tell": None, "unlabelled": None, "result": result}],
        "fixed": {
            "d_bad": first.effect("d_bad", 0.0167, -0.07, 0.11),
            "d_good": first.effect("d_good", -0.61, -0.92, -0.31),
            "d_empty3": first.row("d_empty3", 0.0125, "share of people"),
            "bad_morning_new": first.row("bad_morning_new", 0.0811, share),
            "bad_morning_old": first.row("bad_morning_old", 0.075, share),
        },
        "recalibrated": {
            "d_bad": first.effect("d_bad", 0.02, -0.1, 0.2),
            "d_good": first.effect("d_good", -0.4, -0.7, -0.1),
        },
        "margin_share_of_base": {"bad": 0.873, "good": 0.0914},
        "people": changed_people(world, policy),
    }  # fmt: skip


def changed_people(world: Demo, policy: str) -> list[Any]:
    old, new = world.ruled[OLD].run, world.rule(policy).run
    assert old is not None and new is not None
    found = []
    for person_id, person in sorted(world.people.items()):
        p = world.scene.panel.index_of[person_id]
        moved = np.flatnonzero((old.first_sent[p] < 0) != (new.first_sent[p] < 0)).tolist()
        if person.split == "evaluate" and moved:
            jobs = [world.corpus.opening_ids[o] for o in moved]
            found.append({"person_id": person_id, "d_bad": 0, "d_good": -1, "changed": jobs})
    return found


def demo(*, with_report: bool = True, recorded: bool = True) -> Demo:
    world = first.demo(with_report=False)
    if not recorded:
        world.messages = {}
    if with_report:
        world.report = Report.model_validate(report(world))
        world.evidence = first.EVIDENCE
    return world
