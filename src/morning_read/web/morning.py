"""One person's morning: what is sent, what is set aside and why, and what is known."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from morning_read import reasons
from morning_read.prefs.state import LABELS, Fact, plain_value
from morning_read.schemas import CheckName, Opening, PrefEvent, PrefName
from morning_read.web import words
from morning_read.web.demo import Week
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
    question: str | None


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
        question=week.state.question.text if week.state.question else None,
    )  # fmt: skip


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
        Known(_capital(LABELS[name]), _value(name, fact), quotes(fact.sources))
        for name, fact in facts
    )


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _value(name: PrefName, fact: Fact) -> str:
    out = f"not {plain_value(list(fact.ruled_out))}" if fact.ruled_out else ""
    if fact.value is None:
        return _capital(out)
    if name == "years_experience" and isinstance(fact.value, float):
        return words.years(fact.value)
    text = _capital(plain_value(fact.value))
    return f"{text}; {out}" if out else text


def quotes(sources: Sequence[PrefEvent]) -> tuple[str, ...]:
    """The person's words behind a fact. Where a private reason was dropped, that is said."""
    found = []
    for event in sources:
        if event.source_quote:
            found.append(f"“{event.source_quote}”")
        if event.reason_dropped:
            found.append(reasons.NOT_KEPT)
        elif not event.source_quote:
            found.append("no quote kept")
    return tuple(dict.fromkeys(found))
