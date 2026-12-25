"""Published measurements that have a file of their own beside the report.

`reports/sim.json` has the simulated panels, `reports/label_rates_dev.json` the count of what the rule
for skills does, `reports/fields.json` the reading of the postings with the count of the hand check,
and `reports/prefs.json` the reading of what people say. All are written by code. A number that a file lacks is "not yet measured".
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

from morning_read.web.report import SOURCES, Number, show

SIMULATION: Final = "sim.json"
LABEL_RATES: Final = "label_rates_dev.json"
FIELDS: Final = "fields.json"
PREFS: Final = "prefs.json"
NOT_MEASURED: Final = "not yet measured"
SKILLS: Final = "Counted by code over the people used for building"
AGREE: Final = "Compared by code. No person has checked them"
Key = Literal[
    "promise",
    "empty",
    "employers_vary",
    "employers_vary_harm",
    "skills_as_written",
    "skills_counted",
    "readers_agree",
    "hand_check",
    "limits_lost",
    "limits_lost_strict",
]

Files = Mapping[str, Any]
"""By file name, what the file holds."""


@dataclass(frozen=True)
class Measurement:
    key: Key
    title: str
    file: str
    source: str
    value: Number | None
    of: Number | None
    """How many cases it was counted over."""


ROWS: Final[tuple[tuple[Key, str, str, str, str, str, str], ...]] = (
    (
        "promise", "Drawn risk limits whose true rate of mornings with a bad job is above 1 in 10",
        SIMULATION, SOURCES["simulation"], "/assumptions/threshold_promise/share_above_alpha",
        "/assumptions/threshold_promise/thresholds", "share",
    ),
    (
        "empty", "Changes shipped although 5 in 100 more people truly get three empty mornings in "
        "a row", SIMULATION, SOURCES["simulation"], "/assumptions/empty_mornings_false_ship/ship",
        "/assumptions/empty_mornings_false_ship/panels", "share",
    ),
    (
        "employers_vary", "Intervals for the effect graded by people that contain the real effect when employers "
        "vary too, harmless change; meant to be 95%", SIMULATION, SOURCES["simulation"],
        "/assumptions/human_label_coverage/h2_harmless_employers_vary/humans_alone",
        "/assumptions/human_label_coverage/h2_harmless_employers_vary/datasets", "share",
    ),
    (
        "employers_vary_harm", "Intervals for the effect graded by people that contain the real effect when employers "
        "vary too, harm at the margin; meant to be 95%", SIMULATION, SOURCES["simulation"],
        "/assumptions/human_label_coverage/h2_bad_at_margin_employers_vary/humans_alone",
        "/assumptions/human_label_coverage/h2_bad_at_margin_employers_vary/datasets", "share",
    ),
    (
        "skills_as_written", "Pairs of person and job that fail on skills when every skill name "
        "counts", LABEL_RATES, SKILLS, "/every_name_counted/skills_rule_fires", "/pairs", "pairs",
    ),
    (
        "skills_counted", "Pairs that fail on skills when only names a person can hold count",
        LABEL_RATES, SKILLS, "/card_names_counted/skills_rule_fires", "/pairs", "pairs",
    ),
    (
        "readers_agree", "Two readings of the same posting that agree, field by field. Both are "
        "by a model, so they can share a mistake", FIELDS, AGREE,
        "/agreement_over_all_fields/two_reference_reads/value",
        "/agreement_over_all_fields/two_reference_reads/n", "share",
    ),
    (
        "hand_check", "Fields read from postings that a person has checked by hand", FIELDS,
        SOURCES["none"], "/checked_by_a_person/checked", "/checked_by_a_person/planned", "fields",
    ),
    (
        "limits_lost", "People for whom the simple rules lost a limit without saying so", PREFS,
        SOURCES["code"], "/metrics/rules_prefs.people_losing_a_limit_silently/value",
        "/metrics/rules_prefs.people_losing_a_limit_silently/n", "share",
    ),
    (
        "limits_lost_strict", "The same, if quoting back a single word does not count as saying so",
        PREFS, SOURCES["code"], "/metrics/rules_prefs.people_losing_a_limit_silently_strict/value",
        "/metrics/rules_prefs.people_losing_a_limit_silently_strict/n", "share",
    ),
)  # fmt: skip


def load(reports: Path) -> dict[str, Any]:
    paths = (reports / name for name in (SIMULATION, LABEL_RATES, FIELDS, PREFS))
    return {path.name: json.loads(path.read_text("utf-8")) for path in paths if path.is_file()}


def measurements(files: Files) -> dict[Key, Measurement]:
    found = {}
    for key, title, file, source, value, of, unit in ROWS:
        shown = number(files, file, value, unit)
        total = number(files, file, of, "cases") if shown else None
        found[key] = Measurement(key, title, file, source, shown, total)
    return found


def number(files: Files, file: str, pointer: str, unit: str) -> Number | None:
    """In a list of rows, a part of the pointer may be the id of a row. Its place then stands in the
    pointer of the result."""
    value, at = files.get(file), ""
    for part in pointer.split("/")[1:]:
        if isinstance(value, list):
            ids = [row.get("id") for row in value]
            part = str(ids.index(part)) if part in ids else ""
            value = value[int(part)] if part else None
        else:
            value = value.get(part) if isinstance(value, dict) else None
        at += f"/{part}"
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return Number(at, show(value, unit), file)
