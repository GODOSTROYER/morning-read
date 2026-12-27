"""One job for one person: the employer's words, the field, the checks, the reason."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from morning_read import reasons
from morning_read.checks import DEPENDS, FAIL, PASS, references
from morning_read.exposure import STAGES
from morning_read.schemas import CheckName, CheckResult, MergedField, Opening
from morning_read.web import words
from morning_read.web.demo import NEW, OLD, Week
from morning_read.web.quotes import quotes

UNRANKED: Final = "unranked"
"""Passed the checks, in a copy that has no model to rank it."""


@dataclass(frozen=True)
class Outcome:
    """What one rule does with the job on one morning."""

    rule: str
    stage: str
    action: str | None
    reason: str
    check_this: str | None
    question: str | None
    blocked_by: tuple[CheckName, ...]

    @property
    def verb(self) -> str:
        if self.stage == "check_fail":
            return "stops it"
        if self.stage == "sent":
            return "sends it"
        if self.action == "ASK":
            return "asks first"
        if self.stage == "repeat":
            return "does not repeat it"
        if self.stage == UNRANKED:
            return "lets it through to the ranking"
        return "holds it back"


@dataclass(frozen=True)
class CheckRow:
    check: CheckName
    name: str
    posting: str
    person_quotes: tuple[str, ...]
    results: tuple[str, ...]
    """`pass`, `fail` or `unknown`, one for each rule."""


@dataclass(frozen=True)
class Trace:
    week: Week
    opening: Opening
    morning: int
    headline: str
    focus: CheckName
    quote: tuple[str, str, str] | None
    """Before, the phrase itself, and after."""
    field: MergedField | None
    field_words: str
    source: str
    rows: tuple[CheckRow, ...]
    outcomes: tuple[Outcome, ...]


def check_codes(week: Week, rule: str, opening: int, morning: int) -> dict[CheckName, int]:
    ruled = week.ruled[rule]
    view = int(week.scene.panel.view_of[week.row, morning - 1])
    return {name: int(ruled.codes[name][view, opening]) for name in reasons.ORDER}


def blockers(codes: Mapping[CheckName, int]) -> tuple[CheckName, ...]:
    return tuple(name for name in reasons.ORDER if codes[name] == FAIL)


def stage_of(week: Week, rule: str, opening: int, morning: int) -> str:
    run = week.ruled[rule].run
    if run is not None:
        return STAGES[int(run.stage[week.row, morning - 1, opening])]
    if not week.scene.corpus.live[morning - 1, opening]:
        return "not_live"
    codes = check_codes(week, rule, opening, morning)
    return "check_fail" if blockers(codes) else UNRANKED


def outcome(week: Week, rule: str, opening: int, morning: int) -> Outcome:
    """The words come from `reasons`. A job stopped by a check names the check."""
    corpus = week.scene.corpus
    job, fields = corpus.openings[opening], corpus.fields[opening]
    stage = stage_of(week, rule, opening, morning)
    codes = check_codes(week, rule, opening, morning)
    row = week.events[rule].get((morning, job.opening_id))
    waits = [name for name in reasons.ORDER if codes[name] == DEPENDS]
    if stage == "unknown_hold" and waits and not (row and row.action == "ASK"):
        about = listed([reasons.ABOUT[name] for name in waits])
        text = f"Held back: it depends on a change you have not confirmed, about your {about}."
        return Outcome(rule, stage, "HOLD", text, None, None, blockers(codes))
    if row is not None:
        told = reasons.tell(row, job, fields, week.prefs)
        return Outcome(
            rule, stage, row.action, told.reason, told.check_this, told.question, blockers(codes)
        )
    action: str | None = "HOLD"
    if stage == "check_fail":
        failed = blockers(codes)
        text = " ".join(
            [
                f"Set aside: it goes against what you told me about "
                f"{listed([reasons.ABOUT[name] for name in failed])}.",
                *(reasons.posting_words(name, fields, job) for name in failed),
            ]
        )
    elif stage == "unknown_hold":
        open_checks = [n for n in reasons.ORDER if codes[n] not in (PASS, FAIL)]
        facts = " ".join(reasons.posting_words(name, fields, job) for name in open_checks)
        text = f"Set aside: something is not settled. {facts}"
    elif stage == UNRANKED:
        action, text = None, "No check rules it out. Whether it is sent depends on the ranking."
    else:
        text = reasons.SET_ASIDE[stage]
    return Outcome(rule, stage, action, text, None, None, blockers(codes))


def listed(items: Sequence[str]) -> str:
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


def usual_morning(week: Week, opening: int) -> int:
    """The morning to show when none is asked for: the first on which either rule sent the job,
    else the first on which it took a place, else the first on which it was open."""
    runs = [r.run for r in week.ruled.values() if r.run is not None]
    sent = [int(run.first_sent[week.row, opening]) for run in runs]
    if any(m >= 0 for m in sent):
        return min(m for m in sent if m >= 0) + 1
    placed = [
        m for run in runs for m in np.flatnonzero((run.slates.openings[week.row] == opening).any(axis=1)).tolist()
    ]  # fmt: skip
    live = np.flatnonzero(week.scene.corpus.live[:, opening]).tolist()
    return int(min(placed, default=live[0] if live else 0)) + 1


_YEARS: Final = re.compile(
    r"(?:(?:at least|minimum(?: of)?|over|more than)\s+)?"
    r"\d+(?:\.\d+)?\s*\+?(?:\s*(?:-|\u2013|to)\s*\d+(?:\.\d+)?\s*\+?)?\s*(?:years?|yrs?)",
    re.I,
)


def highlighted(span: str, name: CheckName) -> tuple[str, str, str]:
    """The span cut around the words that carry the value. The whole span if none stand out."""
    found = _YEARS.search(span) if name == "experience" else None
    if found is None:
        return "", span, ""
    return span[: found.start()], found[0], span[found.end() :]


def build(week: Week, opening: int, morning: int, new: str = NEW) -> Trace:
    """`new` is the rule to set beside today's."""
    corpus = week.scene.corpus
    job, fields = corpus.openings[opening], corpus.fields[opening]
    codes = {rule: check_codes(week, rule, opening, morning) for rule in (OLD, new)}
    outcomes = tuple(outcome(week, rule, opening, morning) for rule in (OLD, new))
    focus = _focus(codes[OLD], codes[new])
    field = fields.get(reasons.FIELD_OF.get(focus, ""))
    checked = _results(week, codes, opening, morning)
    steps = {
        rule: {s.check: s for s in reasons.trace(found, job, fields, week.prefs)}
        for rule, found in checked.items()
    }
    rows = tuple(
        CheckRow(
            name, words.CHECK[name], steps[OLD][name].posting,
            _said(week, checked[OLD][name].pref_ref),
            (steps[OLD][name].result, steps[new][name].result),
        )
        for name in reasons.ORDER
    )  # fmt: skip
    return Trace(
        week, job, morning, _headline(week, focus, fields, job, outcomes), focus,
        highlighted(field.span, focus) if field and field.span else None,
        field, reasons.posting_words(focus, fields, job), _source(field), rows, outcomes,
    )  # fmt: skip


def _said(week: Week, pref_ref: str | None) -> tuple[str, ...]:
    """The person's words behind a check, as the panel of what is known has them."""
    ids = (pref_ref or "").split(",")
    return quotes([week.prefs[event_id] for event_id in ids if event_id in week.prefs])


def _focus(old: Mapping[CheckName, int], new: Mapping[CheckName, int]) -> CheckName:
    """The check worth looking at: where the rules differ, else what stops it, else what is
    open, else the years asked for."""
    differ = [name for name in reasons.ORDER if old[name] != new[name]]
    stopped = [name for name in reasons.ORDER if old[name] == FAIL]
    unsettled = [name for name in reasons.ORDER if old[name] != PASS]
    return next(iter([*differ, *stopped, *unsettled, "experience"]))


def _results(
    week: Week, codes: Mapping[str, Mapping[CheckName, int]], opening: int, morning: int
) -> dict[str, dict[CheckName, CheckResult]]:
    view = week.scene.panel.views[int(week.scene.panel.view_of[week.row, morning - 1])]
    posting = week.scene.corpus.postings[opening]
    names = {PASS: "pass", FAIL: "fail"}
    return {
        rule: {
            name: CheckResult.model_validate(
                {
                    "result": names.get(code, "unknown"),
                    **references(
                        name,
                        posting,
                        view.readings,
                        week.ruled[rule].policy,
                        week.scene.corpus.resolve,
                        view.pending,
                    ),
                }
            )
            for name, code in found.items()
        }
        for rule, found in codes.items()
    }


def _headline(
    week: Week,
    focus: CheckName,
    fields: Mapping[str, MergedField],
    job: Opening,
    outcomes: Sequence[Outcome],
) -> str:
    parts = [reasons.posting_words(focus, fields, job).replace("It ", "This job ", 1)]
    have = week.state.get("years_experience")
    if focus == "experience" and have is not None:
        parts.append(f"{week.person.name} has {words.years(have)}.")
    old, new = outcomes
    if old.verb == new.verb:
        parts.append(f"Either rule {old.verb}.")
    else:
        other = "A looser rule" if new.rule == NEW else "The other rule"
        parts.append(f"Today's rule {old.verb}. {other} {new.verb}. Which rule is right?")
    return " ".join(parts)


def _source(field: MergedField | None) -> str:
    if field is None or field.state == "not_stated":
        return "Nothing in the posting states this."
    if field.span:
        return "Read from the text of the posting."
    if field.ats_field:
        return f"Taken from the employer's own listing, in its “{field.ats_field}” field."
    return "Read from the text of the posting."
