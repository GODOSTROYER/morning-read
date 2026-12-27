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

from morning_read.web.report import BY_CODE, SOURCES, Number, show

SIMULATION: Final = "sim.json"
POWER: Final = "power.json"
ASSUMED: Final = f"Simulated with assumed variances. {BY_CODE}"
MEASURED: Final = f"Simulated with measured variances. {BY_CODE}"
LABEL_RATES: Final = "label_rates_dev.json"
FIELDS: Final = "fields.json"
PREFS: Final = "prefs.json"
NOT_MEASURED: Final = "not yet measured"
SKILLS: Final = "Counted by code over the people used for building"
AGREE: Final = "Compared by code. No person has checked them"
Key = Literal[
    "promise",
    "promise_measured",
    "empty",
    "empty_alone",
    "grades_right",
    "judge_errs",
    "employers_vary",
    "employers_vary_combined",
    "employers_vary_harm",
    "employers_vary_harm_combined",
    "few_labels",
    "few_labels_combined",
    "rare_bad",
    "rare_bad_combined",
    "skills_as_written",
    "skills_counted",
    "readers_agree",
    "listing_against_text",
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
    note: str


@dataclass(frozen=True)
class Line:
    """Where a measurement stands: `value` of `of`, as pointers into `file`."""

    key: Key
    title: str
    file: str
    source: str
    value: str
    of: str
    unit: str = "share"
    note: str = ""


_COVERAGE: Final = "/assumptions/human_label_coverage"
_VARY: Final = "contain the real effect when employers vary too"
_ERRS: Final = "/assumptions/extra_cases/bad_at_margin_judge_errors@1.2"


def _covers(key: Key, title: str, check: str, who: str, note: str = "") -> Line:
    at = f"{_COVERAGE}/{check}"
    return Line(
        key, f"{title}; meant to be 95%", SIMULATION, ASSUMED, f"{at}/{who}",
        f"{at}/datasets", note=note,
    )  # fmt: skip


_ALONE: Final = "Intervals from people's grades alone that"
_BOTH: Final = "Intervals from people's grades and the model judge together that"
_PROMISE: Final = "/assumptions/threshold_promise"
_ABOVE: Final = "Drawn risk limits whose true rate of mornings with a bad job is above 1 in 10"

ROWS: Final[tuple[Line, ...]] = (
    Line(
        "promise", f"{_ABOVE}, with assumed variances", SIMULATION, ASSUMED,
        f"{_PROMISE}/share_above_alpha", f"{_PROMISE}/thresholds",
    ),
    Line(
        "promise_measured", f"{_ABOVE}, with measured variances", POWER, MEASURED,
        f"{_PROMISE}/share_above_alpha", f"{_PROMISE}/thresholds",
    ),
    Line(
        "empty", "Changes shipped although 5 in 100 more people truly get three empty mornings in "
        "a row", SIMULATION, ASSUMED, "/assumptions/empty_mornings_false_ship/ship",
        "/assumptions/empty_mornings_false_ship/panels",
        note="This is for the third condition for shipping, a plain estimate with no allowance for "
        "chance. In this simulated case those people also lose good jobs, which stops some of the "
        "changes. For this harm alone the share is at least as high; the next line has it.",
    ),
    Line(
        "empty_alone", "The third condition for shipping met by itself, in the same case",
        SIMULATION, ASSUMED,
        "/assumptions/empty_mornings_false_ship/third_condition_alone_share",
        "/assumptions/empty_mornings_false_ship/panels",
        note="This is the share for this harm alone.",
    ),
    Line(
        "grades_right", "Changes with harm exactly at the margin for bad jobs that are blocked, "
        "when every grade is correct", SIMULATION, ASSUMED,
        "/cases/bad_at_margin/block", "/panels",
    ),
    Line(
        "judge_errs", "The same, with the weakest model judge that would be accepted", SIMULATION,
        ASSUMED, f"{_ERRS}/shares/block", "/panels",
    ),
    _covers("employers_vary", f"{_ALONE} {_VARY}, harmless change", "h2_harmless_employers_vary", "humans_alone"),
    _covers("employers_vary_combined", f"{_BOTH} {_VARY}, harmless change", "h2_harmless_employers_vary", "combined"),
    _covers("employers_vary_harm", f"{_ALONE} {_VARY}, harm at the margin", "h2_bad_at_margin_employers_vary", "humans_alone"),
    _covers("employers_vary_harm_combined", f"{_BOTH} {_VARY}, harm at the margin", "h2_bad_at_margin_employers_vary", "combined"),
    _covers("few_labels", f"{_ALONE} contain the real share of mornings with a bad job, with half of the grades", "h1_half_the_labels", "humans_alone"),
    _covers("few_labels_combined", f"{_BOTH} contain that share, with half of the grades", "h1_half_the_labels", "combined"),
    _covers("rare_bad", f"{_ALONE} contain that share when bad mornings are rare", "h1_rate_near_2_percent", "humans_alone"),
    _covers("rare_bad_combined", f"{_BOTH} contain that share when bad mornings are rare", "h1_rate_near_2_percent", "combined"),
    Line(
        "skills_as_written", "Pairs of person and job that fail on skills when every skill name "
        "counts", LABEL_RATES, SKILLS, "/every_name_counted/skills_rule_fires", "/pairs", "pairs",
    ),
    Line(
        "skills_counted", "Pairs that fail on skills when only names a person can hold count",
        LABEL_RATES, SKILLS, "/card_names_counted/skills_rule_fires", "/pairs", "pairs",
    ),
    Line(
        "readers_agree", "Two readings of the same posting that agree, field by field. Both are "
        "by a model, so they can share a mistake", FIELDS, AGREE,
        "/agreement_over_all_fields/two_reference_reads/value",
        "/agreement_over_all_fields/two_reference_reads/n",
    ),
    Line(
        "listing_against_text", "Jobs whose listing gives another way of working than their text, "
        "of those where both state it", FIELDS, SOURCES["none"],
        "/listing_field_against_text/work_mode/differ",
        "/listing_field_against_text/work_mode/both_state_it", "jobs",
    ),
    Line(
        "hand_check", "Fields read from postings that a person has checked by hand", FIELDS,
        SOURCES["none"], "/checked_by_a_person/checked", "/checked_by_a_person/planned", "fields",
    ),
    Line(
        "limits_lost", "People for whom the simple rules lost a limit without saying so", PREFS,
        SOURCES["code"], "/metrics/rules_prefs.people_losing_a_limit_silently/value",
        "/metrics/rules_prefs.people_losing_a_limit_silently/n",
    ),
    Line(
        "limits_lost_strict", "The same, if quoting back a single word does not count as saying so",
        PREFS, SOURCES["code"], "/metrics/rules_prefs.people_losing_a_limit_silently_strict/value",
        "/metrics/rules_prefs.people_losing_a_limit_silently_strict/n",
    ),
)  # fmt: skip


def load(reports: Path) -> dict[str, Any]:
    paths = (reports / name for name in (SIMULATION, POWER, LABEL_RATES, FIELDS, PREFS))
    return {path.name: json.loads(path.read_text("utf-8")) for path in paths if path.is_file()}


def measurements(files: Files) -> dict[Key, Measurement]:
    found = {}
    for line in ROWS:
        shown = number(files, line.file, line.value, line.unit)
        total = number(files, line.file, line.of, "cases") if shown else None
        found[line.key] = Measurement(
            line.key, line.title, line.file, line.source, shown, total, line.note
        )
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
