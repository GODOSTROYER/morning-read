"""Show how repeat and closed openings change the value of adding employers."""

from collections.abc import Mapping
from dataclasses import replace

from morning_read.discovery.supply import Morning, Opening, replay_supply
from morning_read.web.labs import Field, Output

TITLE = "Do new employers fill empty mornings?"
INTRO = (
    "Add Birch and Larch to a search that starts with Cedar. "
    "Only the first choice counts, and each job gets one chance when first seen."
)
FIELDS = (
    Field(
        "wednesday",
        "What does Birch list on Wednesday?",
        "repeat",
        (("repeat", "Tuesday's job again"), ("new", "A different job")),
    ),
    Field(
        "friday",
        "Birch outranks Cedar on Friday. Is the job open?",
        "closed",
        (("closed", "Already closed"), ("open", "Still open")),
    ),
)
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri")


def _choice(job: Opening | None) -> str:
    if job is None:
        return "Empty"
    status = "" if job.active else " (closed)"
    return f"{job.employer} {job.key}{status}"


def _change(row: Morning, repeat: Opening | None) -> str:
    if row.lost:
        return "Lost"
    if row.displaced:
        return "Replaced"
    if repeat is not None and repeat.first_seen == row.day and row.expanded is None:
        return f"{_choice(repeat)} repeated"
    if row.rescued and row.expanded is not None and row.expanded.posted < row.day:
        return f"Filled, posted {_DAYS[row.expanded.posted - 1]}"
    return "Filled" if row.rescued else "Same"


def run(values: Mapping[str, str]) -> Output:
    people = ("search",)
    eligible = frozenset(people)
    tuesday = Opening("1", "Birch", 2, 2, 1, eligible, True)
    repeat = replace(tuesday, first_seen=3) if values["wednesday"] == "repeat" else None
    jobs = (
        Opening("1", "Cedar", 1, 1, 1, eligible, True),
        tuesday,
        repeat or Opening("2", "Birch", 3, 3, 1, eligible, True),
        Opening("1", "Larch", 4, 1, 1, eligible, True),
        Opening("2", "Cedar", 5, 5, 1, eligible, True),
        Opening("3", "Birch", 5, 5, 2, eligible, values["friday"] == "open"),
    )
    report = replay_supply(people, ("Cedar",), ("Birch", "Larch"), jobs)
    before = sum(row.original is not None and row.original.active for row in report.rows)
    friday = (
        "On Friday, Birch's closed job takes the only slot, hiding Cedar's open job."
        if report.rows[-1].lost
        else "On Friday, Birch replaces Cedar and both jobs are open."
    )
    return Output(
        f"Mornings with an open first choice rise from {before} "
        f"to {before + report.net} of {len(report.rows)}",
        f"{report.rescued} gained, {report.lost} lost. "
        f"Without {report.top_employer}, the net change is {report.net_without_employer:+d}. "
        f"{friday}",
        ("Day", "Cedar only", "All three", "Change"),
        tuple(
            (_DAYS[row.day - 1], _choice(row.original), _choice(row.expanded), _change(row, repeat))
            for row in report.rows
        ),
        "This checks availability for one search. It cannot tell whether anyone wants the jobs.",
    )
