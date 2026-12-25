"""Fixed words of the pages, in one place. No numbers from results."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Final

from morning_read.schemas import CheckName

RULES: Final[Mapping[str, str]] = {"base": "Today's rule", "stretch-1y": "Looser rule"}
RULE_MEANS: Final[Mapping[str, str]] = {
    "base": "Someone short of the stated minimum years is ruled out.",
    "stretch-1y": "Someone up to one year short of the stated minimum is no longer ruled out.",
}
CHECK: Final[Mapping[CheckName, str]] = {
    "experience": "Years of experience",
    "location": "City",
    "work_mode": "Way of working",
    "role_family": "Kind of role",
    "pay": "Pay",
    "employment_type": "Kind of employment",
    "excluded_company": "Companies to leave out",
}
RESULT: Final[Mapping[str, str]] = {"pass": "Fits", "fail": "Rules it out", "unknown": "Not clear"}
ACTION: Final[Mapping[str, str]] = {"SEND": "Send", "ASK": "Ask first", "HOLD": "Hold back"}

NO_LABELS: Final = "0 of 240"
"""Before a report counts them, none can have been used."""
ALWAYS: Final = (
    "Synthetic people. Real public postings. Mornings rebuilt from one capture. "
    "Fit scored by code; human labels {labels} planned."
)
INVENTED_POSTINGS: Final = (
    "Synthetic people. Invented postings. Mornings rebuilt from one capture. "
    "Fit scored by code; human labels {labels} planned."
)

VERDICT: Final[Mapping[str, str]] = {
    "SHIP": "Harm, if any, is within the allowed margin.",
    "BLOCK": "The harm is large enough to measure.",
    "NOT ENOUGH EVIDENCE": "These people and mornings do not settle whether the change does harm.",
    "NO CHANGE": "No job was added or dropped for anyone.",
}
FIRED: Final[Mapping[str, str]] = {
    "B1": "A job was sent that breaks a rule the person set.",
    "B2": "More bad jobs were sent, beyond what chance explains.",
    "B3": "Good jobs were lost, beyond what chance explains.",
    "B4": "More people had three empty mornings in a row, beyond what chance explains.",
}
MARGIN_BAD: Final = 0.25
MARGIN_GOOD: Final = -0.50
"""The allowed margins of `evals/verdict_rule.yaml`, which this package may not read."""

STATED_RISK: Final = "No more than 1 morning in 10 should contain a bad job."
PROMISE: Final = (
    "On average over repeated draws of the 80 calibration people and over new people drawn from "
    "the same generator, on these same postings and these same five mornings, for this label "
    "source, not counting closed jobs."
)
"""Word for word from SPEC section 5."""
ONE_DRAW: Final = (
    "The published limit comes from one draw of the 80 calibration people. In simulation, some "
    "drawn limits have a true rate above 10%."
)


SIGHTED: Final[Mapping[str, str]] = {
    "live": "It was still open at the last check.",
    "gone": "It had closed at the last check.",
    "changed": "Its text had changed at the last check.",
}
NOT_CHECKED: Final = "It may have closed since."
HOW_CHOSEN: Final = (
    "By a fixed rule, not by hand. The posting states a minimum number of years and no maximum, "
    "and the two rules read it differently for one of the people tested. A job that only the "
    "looser rule sends comes first, then the one seen open most recently. Jobs that the last "
    "check found closed or changed are passed over. The choice is made again whenever the demo "
    "is started with make demo."
)


def day(date: str) -> str:
    """ "Friday 25 December"."""
    value = dt.date.fromisoformat(date)
    return f"{value:%A} {value.day} {value:%B}"


def full_day(date: str) -> str:
    value = dt.date.fromisoformat(date)
    return f"{value.day} {value:%B} {value.year}"


def years(value: float) -> str:
    return f"{value:g} year{'' if value == 1 else 's'}"
