"""Fixed words of the pages, in one place. No numbers from results."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Final

from morning_read.schemas import CheckName

RULES: Final[Mapping[str, str]] = {
    "base": "Today's rule",
    "stretch-1y": "Looser rule",
    "stretch-1y-opt-in": "Looser rule, only for those who asked",
    "pay-unstated-holds": "Jobs that do not state pay are held",
    "panel-cap-12": "One job goes to at most 12 people",
}
RULE_MEANS: Final[Mapping[str, str]] = {
    "base": "Someone short of the stated minimum years is ruled out.",
    "stretch-1y": "Someone up to one year short of the stated minimum is no longer ruled out.",
    "stretch-1y-opt-in": "Up to one year short is no longer ruled out for someone who said they "
    "want a stretch.",
    "pay-unstated-holds": "For someone with a lowest pay, a job that does not state its pay is "
    "held back.",
    "panel-cap-12": "On one morning, the same job goes to at most 12 people.",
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
CHOICE: Final[Mapping[str, str]] = {
    "onsite": "On site",
    "hybrid": "Hybrid",
    "remote": "Remote",
    "full_time": "Full-time",
    "part_time": "Part-time",
    "internship": "Internship",
    "contract": "Contract",
    "software": "Software",
    "data_ml": "Data and machine learning",
    "product": "Product",
    "gtm": "Sales and marketing",
}
RESULT: Final[Mapping[str, str]] = {"pass": "Fits", "fail": "Rules it out", "unknown": "Not clear"}
ACTION: Final[Mapping[str, str]] = {"SEND": "Send", "ASK": "Ask first", "HOLD": "Hold back"}

NO_LABELS: Final = "0 of 240"
"""Before a report counts them, none can have been used."""
ALWAYS: Final = (
    "Synthetic people. Real public postings. Mornings rebuilt from one capture. "
    "Fit scored by code; human labels {labels} planned."
)
INVENTED_POSTINGS: Final = ALWAYS.replace("Real public", "Invented")
BY_MODEL: Final = ("Fit scored by code", "Judged by a model")
"""What the line above says once the model judge has graded the rule change."""

NOT_YOURS: Final = "Don't enter real personal details. Nothing is saved."
"""Beside every text box."""
RECORDED: Final = "Read by a model earlier (recorded)"
JUST_NOW: Final = "Read by simple rules just now"
RULES_ONLY: Final = "Read by rules only; no model was used."
CLEAN_START: Final = "This is a clean start. Your edits were not saved."
NOTHING_TO_UNDO: Final = "There is nothing to take back."
BY_FORM: Final = "chosen in the form"
BRACKETS: Final = (
    "A word in [brackets] stands for a pronoun, name or college that was taken out before reading."
)

VERDICT: Final[Mapping[str, str]] = {
    "SHIP": "Harm, if any, is within the allowed margin.",
    "BLOCK": "The harm is large enough to measure.",
    "NOT ENOUGH EVIDENCE": "These people and mornings do not settle whether the change does harm.",
    "NO CHANGE": "No job was added or dropped for anyone.",
}
SECONDARY: Final[Mapping[str, str]] = {
    "Secondary: harm found": "The harm is large enough to measure, also after allowing for three "
    "rules tested side by side.",
    "Secondary: within the margins": "Harm, if any, is within the allowed margin.",
    "Secondary: not enough evidence": "These people and mornings do not settle whether it does harm.",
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

SCOPE: Final = "Same postings and same five mornings; new postings or new days are not covered."
STATED_RISK: Final = "No more than 1 morning in 10 should contain a bad job."
STATED_LIMIT: Final = 0.10
JUDGE_NOT_SUPPORTED: Final = (
    "The model judge gives a range above the limit (stated risk not supported)."
)
NOT_SUPPORTED: Final = (
    "The range for mornings with a bad job, from the model judge corrected with grades from "
    "people, lies wholly above 1 in 10: stated risk not supported by human labels."
)
"""EVAL_PLAN section 2.4 gives the last words, after the colon, word for word."""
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
