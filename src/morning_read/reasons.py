"""The text a person reads for each decision, filled from decision rows and stored spans.

No model writes any of it. Every quote is a stored span of the posting or of the person's own
words. Where a span was dropped, the text says so.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from morning_read.hashing import hash_text
from morning_read.schemas import (
    CheckName,
    CheckResult,
    DecisionEvent,
    Experience,
    MergedField,
    Opening,
    Pay,
    Place,
    PrefEvent,
)

NO_QUOTE: Final = "Quote not stored; see the posting."
NOT_KEPT: Final = "reason not kept"

FIELD_OF: Final[Mapping[CheckName, str]] = {
    "experience": "experience_years",
    "pay": "pay",
    "work_mode": "work_mode",
    "employment_type": "employment_type",
    "location": "location",
    "role_family": "role_family",
}
ORDER: Final[tuple[CheckName, ...]] = (
    "experience", "location", "work_mode", "role_family", "pay", "employment_type",
    "excluded_company",
)  # fmt: skip
"""What to name first. The first one with a source gives the quote."""
ABOUT: Final[Mapping[CheckName, str]] = {
    "experience": "experience",
    "pay": "pay",
    "work_mode": "way of working",
    "employment_type": "kind of employment",
    "location": "city",
    "role_family": "kind of role",
    "excluded_company": "companies to leave out",
}
THE: Final[Mapping[CheckName, str]] = {
    "experience": "the years of experience asked for",
    "pay": "the pay",
    "work_mode": "the way of working",
    "employment_type": "the kind of employment",
    "location": "where the job is",
    "role_family": "the kind of role",
    "excluded_company": "the company",
}
PLAIN: Final[Mapping[str, str]] = {
    "onsite": "on site",
    "hybrid": "hybrid",
    "remote": "remote",
    "full_time": "full-time",
    "part_time": "part-time",
    "internship": "an internship",
    "contract": "contract work",
    "software": "software",
    "data_ml": "data and machine learning",
    "product": "product",
    "gtm": "sales and marketing",
    "other": "another field",
}
SET_ASIDE: Final[Mapping[str, str]] = {
    "risk_above_limit": "Held back: too likely to be a bad pick for the risk you were promised.",
    "withheld_at_random": "Held back at random, to learn what is missed.",
    "below_slate": "Not today: closer matches took today's places.",
    "company_limit": "Not today: a closer match at the same company came first.",
    "panel_cap": "Not today: this job already went to as many people as allowed.",
    "repeat": "Already considered for you in the last days.",
    "not_live": "Not open that morning.",
    "check_fail": "Set aside: it goes against something you told me.",
}

Fields = Mapping[str, MergedField]
Prefs = Mapping[str, PrefEvent]
"""Preference events by id."""


@dataclass(frozen=True)
class Told:
    """What is said about one decision. `check_this` is the one line on what is not known."""

    title: str
    reason: str
    check_this: str | None
    question: str | None

    @property
    def text(self) -> str:
        parts = [f"{self.title}.", self.reason, self.check_this, self.question]
        return " ".join(part for part in parts if part)


@dataclass(frozen=True)
class Step:
    """One check, with what the posting says and what the person said."""

    check: CheckName
    result: str
    posting: str
    posting_quote: str | None
    ats_field: str | None
    person_quotes: tuple[str, ...]


def tell(row: DecisionEvent, opening: Opening, fields: Fields, prefs: Prefs) -> Told:
    """The words for one row of the ledger."""
    title = f"{opening.title} at {opening.company}"
    kind, _, check = row.reason_code.partition(":")
    unknown = [name for name in ORDER if row.checks[name].result == "unknown"]
    if row.action == "SEND":
        return Told(
            title, _fits(row.checks, opening, fields, prefs), _check_this(unknown, fields), None
        )
    if row.action == "ASK":
        name = next(name for name in ORDER if name == check)
        if kind == "ask_change":
            return Told(title, "Waiting for your answer.", None, _change_question(name))
        return Told(
            title, "One thing is missing before I can suggest it.", None, _question(name, fields)
        )
    if row.stage == "unknown_hold":
        return Told(title, f"Set aside: it is not clear {_names(unknown, _WHETHER)}.", None, None)
    return Told(title, SET_ASIDE[row.reason_code], None, None)


def shown_hash(row: DecisionEvent, text: str) -> str | None:
    """The hash of the exact text, or None for a job that is not shown to the person."""
    return None if row.action == "HOLD" else hash_text(text)


def shown_hasher(
    openings: Mapping[str, Opening], fields: Mapping[str, Fields], prefs: Prefs
) -> Callable[[DecisionEvent], str | None]:
    """The function that `engine.ledger` asks for. `openings` and `fields` are by opening id."""

    def hasher(row: DecisionEvent) -> str | None:
        told = tell(row, openings[row.opening_id], fields[row.opening_id], prefs)
        return shown_hash(row, told.text)

    return hasher


def trace(
    checks: Mapping[CheckName, CheckResult], opening: Opening, fields: Fields, prefs: Prefs
) -> tuple[Step, ...]:
    """Every check of one person and opening, for the page that shows where a decision came from."""
    steps = []
    for name, found in checks.items():
        field = fields.get(FIELD_OF.get(name, ""))
        steps.append(
            Step(
                name, found.result, posting_words(name, fields, opening),
                field.span if field else None, field.ats_field if field else None,
                _person_quotes(found, prefs),
            )
        )  # fmt: skip
    return tuple(steps)


def _person_quotes(found: CheckResult, prefs: Prefs) -> tuple[str, ...]:
    quotes = []
    for event_id in (found.pref_ref or "").split(","):
        event = prefs.get(event_id)
        if event is not None:
            quotes.append(event.source_quote or (NOT_KEPT if event.reason_dropped else "no quote"))
    return tuple(quotes)


# --------------------------------------------------------------------------------------
# Sentences
# --------------------------------------------------------------------------------------


def _fits(
    checks: Mapping[CheckName, CheckResult], opening: Opening, fields: Fields, prefs: Prefs
) -> str:
    known = [
        name
        for name in ORDER
        if checks[name].result == "pass" and checks[name].pref_ref and name in FIELD_OF
    ]
    if not known:
        return "Nothing you told me rules it out."
    return f"Fits what you told me about {_listed([ABOUT[n] for n in known])}. {_source(known, fields, opening)}"


def _source(names: Sequence[CheckName], fields: Fields, opening: Opening) -> str:
    stated = [
        n for n in names if (f := fields.get(FIELD_OF[n])) is not None and f.state == "stated"
    ]
    for name in stated:
        span = fields[FIELD_OF[name]].span
        if span:
            return f"The posting says: “{span}”."
    for name in stated:
        if fields[FIELD_OF[name]].ats_field:
            words = _value_words(name, fields[FIELD_OF[name]].value)
            return f"The employer's own listing gives this: {words}."
    return NO_QUOTE


def _check_this(unknown: Sequence[CheckName], fields: Fields) -> str | None:
    if not unknown:
        return None
    silent = [name for name in unknown if not _is_stated(name, fields)]
    parts = []
    if silent:
        verb = "make clear" if any(_is_ambiguous(name, fields) for name in silent) else "state"
        parts.append(f"the posting does not {verb} {_listed([THE[n] for n in silent], 'or')}")
    for name in unknown:
        if name not in silent:
            parts.append(_stated_but_unsettled(name, fields))
    return f"Check this: {'; '.join(parts)}."


def _is_stated(name: CheckName, fields: Fields) -> bool:
    field = fields.get(FIELD_OF.get(name, ""))
    return field is not None and field.state == "stated"


def _is_ambiguous(name: CheckName, fields: Fields) -> bool:
    field = fields.get(FIELD_OF.get(name, ""))
    return field is not None and field.state == "ambiguous"


def _stated_but_unsettled(name: CheckName, fields: Fields) -> str:
    """A stated value that still does not settle the check."""
    if name == "experience":
        asked = Experience.model_validate(fields["experience_years"].value)
        conditions = [a.condition for a in asked.alternatives if a.condition]
        if asked.scope == "skill":
            return "the posting asks for years with one skill, not in total"
        if conditions:
            return f"the years of experience asked for come with a condition: {_listed(conditions, 'or')}"
        return "I do not know your years of experience"
    if name == "pay":
        value = Pay.model_validate(fields["pay"].value)
        if value.currency != "INR" or value.period not in ("year", "month"):
            return "the pay is given in a way that cannot be compared with your lowest pay"
        return "the pay starts below your lowest pay and no upper end is given"
    if name == "location":
        return "it is not clear which city the job is in"
    return f"it is not clear whether {THE[name]} suits you"


_WHETHER: Final[Mapping[CheckName, str]] = {
    "experience": "how many years it asks for",
    "pay": "what it pays",
    "work_mode": "whether it is remote, hybrid or on site",
    "employment_type": "what kind of employment it is",
    "location": "where the job is",
    "role_family": "what kind of role it is",
    "excluded_company": "which company it is",
}
_ASKS: Final[Mapping[CheckName, str]] = {
    "experience": "The posting does not settle how many years it asks for.",
    "pay": "The posting does not settle what it pays.",
    "work_mode": "The posting does not say whether it is remote, hybrid or on site.",
    "employment_type": "The posting does not say what kind of employment it is.",
    "location": "The posting does not say where the job is.",
    "role_family": "The posting does not say what kind of role it is.",
    "excluded_company": "The posting does not say which company it is.",
}


def _question(name: CheckName, fields: Fields) -> str:
    lead = _ASKS[name]
    if _is_stated(name, fields):
        reason = _stated_but_unsettled(name, fields)
        lead = f"{reason[0].upper()}{reason[1:]}."
    return f"{lead} Would you still like to see it?"


def _change_question(name: CheckName) -> str:
    return (
        f"This job depends on a change you have not confirmed, about your {ABOUT[name]}. "
        "Does the change hold?"
    )


def posting_words(name: CheckName, fields: Fields, opening: Opening) -> str:
    """What the posting says for one check, as a sentence."""
    if name == "excluded_company":
        return f"The company is {opening.company}."
    field = fields.get(FIELD_OF[name])
    if field is None or field.state == "not_stated":
        return f"The posting does not state {THE[name]}."
    if field.state == "ambiguous":
        return f"The posting does not make clear {THE[name]}."
    words = _value_words(name, field.value)
    lead = {
        "experience": "It asks for", "location": "It is in", "pay": "It pays",
        "role_family": "It is a role in",
    }.get(name, "It is")  # fmt: skip
    return f"{lead} {words}."


def _value_words(name: CheckName, value: Any) -> str:
    if name == "experience":
        asked = Experience.model_validate(value)
        found = [_years(a.min, a.max, a.condition) for a in asked.alternatives]
        return _listed(found, "or") + (" with one skill" if asked.scope == "skill" else "")
    if name == "location":
        places = [Place.model_validate(p) for p in value]
        return _listed([p.city or p.country or "" for p in places], "or")
    if name == "pay":
        return _pay(Pay.model_validate(value))
    return PLAIN[str(value)]


def _years(low: float | None, high: float | None, condition: str | None) -> str:
    if low is None and high is None:
        words = "no set number of years"
    elif low is not None and high is not None and low != high:
        words = f"{low:g} to {high:g} years"
    else:
        value = low if low is not None else high
        prefix = "at least " if high is None else "at most " if low is None else ""
        words = f"{prefix}{value:g} year{'' if value == 1 else 's'}"
    return f"{words} ({condition})" if condition else words


def _pay(pay: Pay) -> str:
    unit, scale = (" lakh", 1e5) if pay.currency == "INR" and pay.period == "year" else ("", 1.0)
    low, high = (None if x is None else f"{x / scale:,.10g}" for x in (pay.min, pay.max))
    money = "" if pay.currency == "INR" and unit else f"{pay.currency} "
    if low is None or high is None or low == high:
        lead = "up to " if low is None else "from " if high is None else ""
        amount = f"{lead}{money}{high if low is None else low}"
    else:
        amount = f"{money}{low} to {high}"
    return f"{amount}{unit} a{'n' if pay.period == 'hour' else ''} {pay.period}"


def _names(names: Sequence[CheckName], words: Mapping[CheckName, str]) -> str:
    return _listed([words[name] for name in names]) if names else "whether it suits you"


def _listed(items: Sequence[str], word: str = "and") -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} {word} {items[-1]}"
