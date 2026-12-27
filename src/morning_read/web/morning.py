"""One person's morning: what is sent, what is set aside and why, and what is known."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from morning_read import engine, reasons
from morning_read.checks import DEPENDS, FAIL, Resolve
from morning_read.prefs.state import LABELS, Fact, Question, plain_value
from morning_read.schemas import CheckName, DecisionEvent, Opening, PrefEvent, PrefName
from morning_read.web import words
from morning_read.web.demo import Week
from morning_read.web.quotes import quotes
from morning_read.web.trace import Outcome, blockers, check_codes, outcome, stage_of

LISTED: Final = 12
"""How many jobs are named for each rule. The nearest matches come first."""
OTHER_FIRST: Final = "Held back: one thing is missing, but I have another question for you first."
CHANGE_FIRST: Final = "Held back: it depends on a change you have not confirmed."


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
    key: tuple[str, ...]
    """What makes two questions the same one: what would change, and to what."""
    asked_on: int | None
    """The morning on which it was asked, if that is another one. It is not asked twice in a week.
    In a visitor's session it can be a later morning, which the visitor looked at first."""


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


def build(
    week: Week, rule: str, morning: int, before: Mapping[tuple[str, ...], int] | None = None
) -> MorningView:
    corpus, run = week.scene.corpus, week.ruled[rule].run

    def card(opening: int) -> Card:
        found = outcome(week, rule, opening, morning)
        if opening == behind:
            row = week.events[rule][morning, corpus.opening_ids[opening]]
            text = OTHER_FIRST if not _about_a_change(row) else CHANGE_FIRST
            found = replace(found, action="HOLD", reason=text, check_this=None, question=None)
        return Card(corpus.openings[opening], found)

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
    behind: int | None = None
    """A job whose question waits, because there is one about a change."""
    if run is not None:
        slots = np.flatnonzero(run.sent[week.row, morning - 1])
        shown = run.shown[week.row, morning - 1]
        slate = run.slates.openings[week.row, morning - 1]
        sent = [int(slate[s]) for s in sorted(slots.tolist(), key=lambda s: int(shown[s]))]
        row = int(run.ask_row[week.row, morning - 1])
        asked = None if row < 0 else int(run.slates.mornings[morning - 1].opening[row])

    about = ask(week, rule, morning, before)
    if asked is not None and _waits_its_turn(week, rule, morning, corpus.opening_ids[asked], about):
        behind, asked = asked, None

    held = [o for o in ranked(at("gate_hold")) if o != asked]
    unsettled = [o for o in at("unknown_hold", "gate_ask") if o != asked]
    unsettled.sort(key=lambda o: o != behind)
    failed = nearest_first(week, at("check_fail"), rule, morning)
    closest = None
    if run is not None and not sent:
        waiting = [o for o in (asked, behind) if o is not None]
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
        ask=about,
        waiting=sum(
            DEPENDS in codes.values() and FAIL not in codes.values()
            for o in at("unknown_hold", "gate_ask")
            for codes in [check_codes(week, rule, o, morning)]
        ),
    )  # fmt: skip


def _about_a_change(row: DecisionEvent) -> bool:
    return row.reason_code.startswith("ask_change")


def _waits_its_turn(
    week: Week, rule: str, morning: int, opening_id: str, about: Ask | None
) -> bool:
    """There is one question a morning, and one about a change comes before one about a job. A job
    that waits for a change has no question of its own."""
    row = week.events[rule][morning, opening_id]
    return bool(about and about.aloud) or _about_a_change(row)


def ask(
    week: Week, rule: str, morning: int, before: Mapping[tuple[str, ...], int] | None = None
) -> Ask | None:
    """The change that waits for an answer, and whether this morning asks about it.

    The engine says which morning asks about which change, and asks about none twice in a week.
    `before` is what a visitor was already asked, by change. A visitor who writes a maybe while
    looking at a later morning than the engine's is asked there, if the answer matters there.
    """
    state, run, person_id = week.state, week.ruled[rule].run, week.person.person_id
    if state.question is None:
        return None
    due = {
        on: change
        for on in range(1, morning + 1)
        if run is not None and (change := run.change_question(person_id, on)) is not None
    }
    conflict = state.question.kind == "conflict"
    event = state.pending[0] if conflict else due.get(morning, state.pending[0])
    key = engine.change_key(person_id, event)
    if before is not None:
        first = before.get(key)
        new = first in (None, morning)
        wanted = new and (morning in due or _matters_now(week, rule, morning))
    else:
        first = next((on for on, e in due.items() if engine.change_key(person_id, e) == key), None)
        first = 1 if conflict or run is None else first
        wanted = morning in due
    asked_on = None if first == morning else first
    question = replace(state, pending=(event,)).question
    assert question is not None
    if question.kind == "conflict":
        yes, no = f"Allow {plain_value(event.value)}", "Keep the earlier rule"
    else:
        verb = {"set": "change", "add": "add", "remove": "drop"}[event.op]
        yes, no = f"Yes, {verb} it", "No, leave it as it is"
    return Ask(
        question, asked_on is None and (conflict or run is None or wanted),
        wish(event, week.scene.corpus.resolve), yes, no, key, asked_on,
    )  # fmt: skip


def _matters_now(week: Week, rule: str, morning: int) -> bool:
    """The answer changes this morning's list, and no job has the morning's one question."""
    run = week.ruled[rule].run
    if run is None:
        return False
    row = int(run.ask_row[week.row, morning - 1])
    if row >= 0:
        opening = int(run.slates.mornings[morning - 1].opening[row])
        event = week.events[rule][morning, week.scene.corpus.opening_ids[opening]]
        if not _about_a_change(event):
            return False
    return engine.answer_changes_list(run, week.person.person_id, morning)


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
