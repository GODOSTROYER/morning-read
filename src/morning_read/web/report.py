"""`reports/report.json`, and the one way a published number gets onto a page.

Pages never compute a result. Each number is taken from the report together with the place it was
read from, as a JSON pointer, so that a test can look up every number it finds on a page.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, ConfigDict

from morning_read.schemas import Comparison, LabelSource, MetricRow, Scored, SelfTest

BY_CODE: Final = "Scored by code, not by a person or a model judge"
SOURCES: Final[Mapping[str, str]] = {
    "code": BY_CODE,
    "full": "Judged by a model, not by a person",
    "human": "Graded by people",
    "combined": "Judged by a model, corrected with grades from people",
    "simulation": f"Simulated. {BY_CODE}",
    "none": "Counted. No job was scored for this",
}
NOT_YET: Final = "not yet run"
_METHODS: Final[Mapping[str, str]] = {
    "bootstrap_person": "redrawing the people many times",
    "bootstrap_person_company": "redrawing the people and the companies many times",
    "nested_bootstrap": "redrawing the people who set the risk limit, then the people tested",
    "leave_one_company_out": "leaving out one company at a time",
    "leave_one_morning_out": "leaving out one morning at a time",
    "wilson": "the Wilson formula for a share",
}


class OpeningExample(BaseModel):
    """The job that the first page opens on, chosen by `example.choose`."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    person_id: str
    opening_id: str
    morning: int
    decision_changed: bool
    event_id: str | None = None


class Report(BaseModel):
    """What the pages use. The writer may add keys, which are ignored here."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    metrics: list[MetricRow] = []
    comparisons: list[Comparison] = []
    scored: Scored | None = None
    selftest: SelfTest | None = None
    opening_example: OpeningExample | None = None


def load_report(path: Path) -> Report | None:
    """None if no report has been written yet. A report that does not fit its format is an error."""
    if not path.is_file():
        return None
    return Report.model_validate(json.loads(path.read_text("utf-8")))


@dataclass(frozen=True)
class Number:
    """One published number as shown, and where it stands."""

    pointer: str
    text: str
    file: str = "report.json"
    """The file under `reports/` that holds it."""


@dataclass(frozen=True)
class Figure:
    """One metric row, ready to show."""

    pointer: str
    row: MetricRow
    value: Number | None
    low: Number | None
    high: Number | None
    n: Number | None
    href: str
    """The rows behind the number."""

    @property
    def source(self) -> str:
        return SOURCES[self.row.label_source]

    @property
    def method(self) -> str | None:
        name = self.row.interval_method
        return None if name is None else _METHODS.get(name, name.replace("_", " "))

    @property
    def missing(self) -> str:
        """What to show instead of a value."""
        return {"not_run": NOT_YET, "withheld": "withheld"}.get(self.row.status, NOT_YET)


def is_share(unit: str) -> bool:
    return unit.startswith("share")


def is_p_value(unit: str) -> bool:
    return unit.endswith("p-value")


def show(value: float, unit: str, *, signed: bool = False) -> str:
    """A share as a percentage, a count as a whole number, anything else to two decimals.

    A p-value has three, also when they are zeros.
    """
    if is_p_value(unit):
        return f"{value:.3f}"
    scale, digits, end = (100.0, 1, "%") if is_share(unit) else (1.0, 2, "")
    number = round(value * scale, digits) + 0.0  # never "-0"
    text = f"{abs(number):,.{digits}f}"
    if "." in text and (end or number == int(number)) and text.endswith("0" * digits):
        text = text.partition(".")[0]
    sign = "\u2212" if number < 0 else "+" if signed and number > 0 else ""
    return f"{sign}{text}{end}"


def figure(pointer: str, row: MetricRow, href: str, *, signed: bool = False) -> Figure:
    def number(name: str) -> Number | None:
        value = getattr(row, name)
        if value is None:
            return None
        return Number(f"{pointer}/{name}", show(value, row.unit, signed=signed))

    n = None if row.n is None else Number(f"{pointer}/n", f"{row.n:,}")
    return Figure(pointer, row, number("value"), number("low"), number("high"), n, href)


def find_metric(
    report: Report | None, name: str, source: LabelSource | None = None
) -> tuple[str, MetricRow] | None:
    for place, row in enumerate(report.metrics if report else []):
        if row.id == name and source in (None, row.label_source):
            return f"/metrics/{place}", row
    return None


def metric(
    report: Report | None, name: str, href: str, source: LabelSource | None = None
) -> Figure | None:
    found = find_metric(report, name, source)
    return None if found is None else figure(*found, href)


def find_comparison(
    report: Report | None, new: str, source: LabelSource
) -> tuple[str, Comparison] | None:
    for place, row in enumerate(report.comparisons if report else []):
        if (row.new, row.old, row.label_source) == (new, "base", source):
            return f"/comparisons/{place}", row
    return None


def count(pointer: str, value: Any) -> Number:
    """A whole number of the report."""
    return Number(pointer, f"{value:,}")


def share(pointer: str, value: float) -> Number:
    return Number(pointer, show(value, "share"))
