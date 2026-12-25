"""One person's morning: what is sent, what is set aside and why, and what is known."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from morning_read import engine, reasons
from morning_read.checks import DEPENDS, FAIL, Resolve
from morning_read.prefs.state import LABELS, Fact, Question, plain_value
from morning_read.schemas import CheckName, Opening, PrefEvent, PrefName
from morning_read.web import words
from morning_read.web.demo import Week
from morning_read.web.quotes import quotes
from morning_read.web.trace import Outcome, blockers, check_codes, outcome, stage_of

LISTED: Final = 12
"""How many jobs are named for each rule. The nearest matches come first."""


@dataclass(frozen=True)
class Card:
    opening: Opening
    outcome: Outcome


@dataclass(frozen=True)
class RuledOut:
    """The jobs that one check stops. A job that breaks several counts under the first."""

    check: CheckName
    name: str
    total: int
    nearest: tuple[Card, ...]


@dataclass(frozen=True)
class Known:
    label: str
    value: str
    quotes: tuple[str, ...]


@dataclass(frozen=True)
class Ask:
    """A change that waits for a yes or a no."""

    question: Question
    aloud: bool
    """Whether to ask: two wishes contradict each other, or the answer changes today's list."""
    change: str
    yes: str
    no: str


@dataclass(frozen=True)
class MorningView:
    week: Week
    rule: str
    number: int
    ranked: bool
    """False when there is no model to choose jobs with."""
    sent: tuple[Card, ...]
    asked: Card | None
    held: tuple[Card, ...]
    """Took one of the three places and was held back. The place stays empty."""
    unsettled: tuple[Card, ...]
    not_today: tuple[Card, ...]
    ruled_out: tuple[RuledOut, ...]
    repeats: int
    closest: Card | None
    """On an empty morning, the job that came nearest."""
    known: tuple[Known, ...]
    not_known: tuple[str, ...]
    ask: Ask | None
    waiting: int
    """How many of today's jobs wait for that answer."""


def build(week: Week, rule: str, morning: int) -> MorningView:
    corpus, run = week.scene.corpus, week.ruled[rule].run

    def card(opening: int) -> Card:
        return Card(corpus.openings[opening], outcome(week, rule, opening, morning))

    live = np.flatnonzero(corpus.live[morning - 1]).tolist()
    stages = {o: stage_of(week, rule, o, morning) for o in live}

    def at(*wanted: str) -> list[int]:
        return [o for o in live if stages[o] in wanted]

    def ranked(openings: Sequence[int]) -> list[int]:
        """By risk where the ledger has it, best first, then by id."""
        events = week.events[rule]
        ids = corpus.opening_ids
        risk = {o: e.risk for o in openings if (e := events.get((morning, ids[o])))}
        return sorted(openings, key=lambda o: (risk.get(o, 2.0), o))

    sent: list[int] = []
    asked = None
    if run is not None:
        slots = np.flatnonzero(run.sent[week.row, morning - 1])
        shown = run.shown[week.row, morning - 1]
        slate = run.slates.openings[week.row, morning - 1]
        sent = [int(slate[s]) for s in sorted(slots.tolist(), key=lambda s: int(shown[s]))]
        row = int(run.ask_row[week.row, morning - 1])
        asked = None if row < 0 else int(run.slates.mornings[morning - 1].opening[row])

    held = [o for o in ranked(at("gate_hold")) if o != asked]
    unsettled = [o for o in at("unknown_hold") if o != asked]
    failed = nearest_first(week, at("check_fail"), rule, morning)
    closest = None
    if run is not None and not sent:
        waiting = [asked] if asked is not None else []
        best = [*waiting, *held, *ranked(unsettled), *failed][:1]
        closest = card(best[0]) if best else None
    return MorningView(
        week=week, rule=rule, number=morning, ranked=run is not None,
        sent=tuple(map(card, sent)), asked=None if asked is None else card(asked),
        held=tuple(map(card, held)), unsettled=tuple(map(card, unsettled[:LISTED])),
        not_today=tuple(map(card, ranked(at("below_slate", "company_limit"))[:5])),
        ruled_out=_groups(week, rule, morning, failed, card),
        repeats=len(at("repeat")), closest=closest, known=known(week),
        not_known=tuple(LABELS[n] for n in LABELS if n not in week.state.facts),
        ask=ask(week, rule, morning),
        waiting=sum(
            DEPENDS in codes.values() and FAIL not in codes.values()
            for o in at("unknown_hold", "gate_ask")
            for codes in [check_codes(week, rule, o, morning)]
        ),
    )  # fmt: skip


def ask(week: Week, rule: str, morning: int) -> Ask | None:
    question, run = week.state.question, week.ruled[rule].run
    if question is None:
        return None
    event = next(e for e in week.state.pending if e.event_id == question.event_id)
    if question.kind == "conflict":
        yes, no = f"Allow {plain_value(event.value)}", "Keep the earlier rule"
    else:
        verb = {"set": "change", "add": "add", "remove": "drop"}[event.op]
        yes, no = f"Yes, {verb} it", "No, leave it as it is"
    aloud = (
        question.kind == "conflict"
        or run is None
        or engine.answer_changes_list(run, week.person.person_id, morning)
    )
    return Ask(question, aloud, wish(event, week.scene.corpus.resolve), yes, no)


def wish(event: PrefEvent, resolve: Resolve) -> str:
    """A change as it was asked for: "City: Jaipur, India", "Kinds of employment: add contract"."""
    said = _place(event.field, plain_value(event.value), resolve)
    verb = {"set": "", "add": "add ", "remove": "drop "}[event.op]
    return f"{_capital(LABELS[event.field])}: {verb}{said if verb else _capital(said)}"


def _place(name: PrefName, text: str, resolve: Resolve) -> str:
    """Someone's city with its country, so that nobody has to guess which one was meant."""
    found = resolve(text) if name == "home_city" else None
    return f"{text}, {found.country}" if found and found.city and found.country else text


def nearest_first(week: Week, openings: Sequence[int], rule: str, morning: int) -> list[int]:
    """Fewest broken rules first, then the best match for the person's search."""
    if not openings:
        return []
    view = int(week.scene.panel.view_of[week.row, morning - 1])
    places = np.array(openings, dtype=np.int64)
    match = week.scene.bm25_percentile(morning - 1, np.full_like(places, view), places).tolist()
    broken = [len(blockers(check_codes(week, rule, o, morning))) for o in openings]
    order = sorted(zip(broken, [-m for m in match], openings, strict=True))
    return [o for _, _, o in order]


def _groups(
    week: Week, rule: str, morning: int, failed: Sequence[int], card: Callable[[int], Card]
) -> tuple[RuledOut, ...]:
    by_check: dict[CheckName, list[int]] = {}
    for o in failed:
        by_check.setdefault(blockers(check_codes(week, rule, o, morning))[0], []).append(o)
    return tuple(
        RuledOut(name, words.CHECK[name], len(found), tuple(map(card, found[:LISTED])))
        for name in reasons.ORDER
        if (found := by_check.get(name))
    )


def known(week: Week) -> tuple[Known, ...]:
    """Every fact in force, in one fixed order."""
    order = list(LABELS)
    facts = sorted(week.state.facts.items(), key=lambda item: order.index(item[0]))
    return tuple(
        Known(
            _capital(LABELS[name]), value_words(name, fact, week.scene.corpus.resolve),
            quotes(fact.sources),
        )
        for name, fact in facts
    )  # fmt: skip


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def value_words(name: PrefName, fact: Fact, resolve: Resolve) -> str:
    out = f"not {plain_value(list(fact.ruled_out))}" if fact.ruled_out else ""
    if fact.value is None:
        return _capital(out)
    if name == "years_experience" and isinstance(fact.value, int | float):
        return words.years(fact.value)
    text = _place(name, _capital(plain_value(fact.value)), resolve)
    return f"{text}; {out}" if out else text
