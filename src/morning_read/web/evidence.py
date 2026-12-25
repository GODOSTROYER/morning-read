"""Published measurements that have a file of their own beside the report.

`reports/sim.json` has the simulated panels, `reports/label_rates_dev.json` the count of what the rule
for skills does and `reports/fields.json` the count of the hand check. All are written by code. A number that a file lacks is "not yet measured".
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
NOT_MEASURED: Final = "not yet measured"
SKILLS: Final = "Counted by code over the people used for building"
Key = Literal[
    "promise",
    "empty",
    "employers_vary",
    "employers_vary_harm",
    "skills_as_written",
    "skills_counted",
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
)  # fmt: skip


def load(reports: Path) -> dict[str, Any]:
    paths = (reports / name for name in (SIMULATION, LABEL_RATES, FIELDS))
    return {path.name: json.loads(path.read_text("utf-8")) for path in paths if path.is_file()}


def measurements(files: Files) -> dict[Key, Measurement]:
    found = {}
    for key, title, file, source, value, of, unit in ROWS:
        shown = number(files, file, value, unit)
        total = number(files, file, of, "cases") if shown else None
        found[key] = Measurement(key, title, file, source, shown, total)
    return found


def number(files: Files, file: str, pointer: str, unit: str) -> Number | None:
    value = files.get(file)
    for part in pointer.split("/")[1:]:
        value = value.get(part) if isinstance(value, dict) else None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return Number(pointer, show(value, unit), file)
