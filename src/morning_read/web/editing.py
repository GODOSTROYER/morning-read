"""Changing what is known about a person, for one visitor, in words or in a form.

The change goes through the same `prefs.state` functions as any other. What is said back names
what changed, what waits for an answer, what was not understood and which jobs left today's list.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final, get_args

import numpy as np

from morning_read import db
from morning_read.prefs import state
from morning_read.prefs.rules import NOT_ALL_READ, parse_message
from morning_read.prefs.state import EVERY, Events, PrefState
from morning_read.schemas import PersonFamily, PrefEvent, PrefName
from morning_read.web import morning, words
from morning_read.web.demo import OLD, Demo, Week
from morning_read.web.morning import Card
from morning_read.web.trace import outcome
from morning_read.web.visitors import Body, Session, first

MAX_YEARS: Final = 60.0
MAX_PAY: Final = 10_000.0
MAX_NAMES: Final = 20
MAX_NAME: Final = 80
CHOICES: Final[dict[PrefName, tuple[str, ...]]] = {
    "work_modes_ok": EVERY["work_modes_ok"],
    "employment_types_ok": EVERY["employment_types_ok"],
    "role_families": get_args(PersonFamily),
}
YES_NO: Final[tuple[PrefName, ...]] = ("relocation", "stretch_ok")


@dataclass(frozen=True)
class Reply:
    """What is said back about one step. Shown once."""

    read_by: str | None = None
    note: str | None = None
    changed: tuple[str, ...] = ()
    waiting: tuple[str, ...] = ()
    already: tuple[str, ...] = ()
    not_understood: tuple[str, ...] = ()
    cut: bool = False
    """The message was longer than what is read."""
    reason_dropped: bool = False
    problems: tuple[str, ...] = ()
    gone: tuple[Card, ...] = ()
    new: tuple[Card, ...] = ()

    @property
    def nothing(self) -> bool:
        return not (self.changed or self.waiting or self.already or self.note or self.problems)


# --------------------------------------------------------------------------------------
# One step
# --------------------------------------------------------------------------------------


def record(
    events: Sequence[PrefEvent], new: Iterable[PrefEvent], person_id: str, at: str
) -> tuple[Events, tuple[PrefEvent, ...]]:
    """The events with the new ones added, and those left out because they say nothing new."""
    kept, idle = tuple(events), []
    for event in new:
        after, _ = state.record(kept, [event], person_id, at)
        if _says(after, person_id, at) == _says(kept, person_id, at):
            idle.append(event)
        else:
            kept = after
    return kept, tuple(idle)


def _says(events: Events, person_id: str, at: str) -> Any:
    """What the answers add up to, with a possible change taken as made: one that changes nothing
    is nothing to ask about."""
    ways = [way.content()["facts"] for way in state.readings(events, person_id, at)]
    return [way for n, way in enumerate(ways) if way not in ways[:n]]


def apply(
    demo: Demo,
    session: Session,
    new: Sequence[PrefEvent],
    rule: str,
    number: int,
    **said: Any,
) -> Reply:
    """Add what was read, and tell what it did to the morning that is open."""
    person_id, at = session.person_id, demo.capture_date
    before, seen = session.prefs.events(person_id), current(demo, session)
    after, idle = record(before, new, person_id, at)
    resolve = demo.corpus.resolve
    already = tuple(morning.wish(event, resolve) for event in idle)
    if after == before:
        return Reply(already=already, **said)
    session.prefs.record(person_id, [e for e in new if e not in idle], at)
    session.steps += 1
    return _told(demo, session, seen, rule, number, already=already, **said)


def settle(
    demo: Demo, session: Session, event_id: str, yes: bool, rule: str, number: int
) -> Reply | None:
    """Yes or no to a change that waits. None if it no longer does."""
    seen = current(demo, session)
    if event_id not in {event.event_id for event in seen.state.pending}:
        return None
    session.prefs.answer(session.person_id, event_id, yes, demo.capture_date)
    session.steps += 1
    note = None if yes else "Left as it was."
    return _told(demo, session, seen, rule, number, note=note)


def undo(demo: Demo, session: Session, rule: str, number: int) -> Reply:
    seen = current(demo, session)
    if not session.prefs.undo(session.person_id):
        return Reply(note=words.NOTHING_TO_UNDO)
    session.steps -= 1
    return _told(demo, session, seen, rule, number, note="Taken back.")


def _told(demo: Demo, session: Session, seen: Week, rule: str, number: int, **said: Any) -> Reply:
    session.week = None
    now = current(demo, session)
    gone, new = moved(seen, now, rule, number)
    resolve = demo.corpus.resolve
    waited = {event.event_id for event in seen.state.pending}
    return Reply(
        changed=_changes(seen.state, now.state, resolve),
        waiting=tuple(
            morning.wish(e, resolve) for e in now.state.pending if e.event_id not in waited
        ),
        gone=gone, new=new, **said,
    )  # fmt: skip


def current(demo: Demo, session: Session) -> Week:
    if session.week is None:
        events = session.prefs.events(session.person_id)
        session.week = demo.week_from(session.person_id, events)
    found: Week = session.week
    return found


def _changes(before: PrefState, after: PrefState, resolve: Callable[[str], Any]) -> tuple[str, ...]:
    lines = []
    for name, label in state.LABELS.items():
        old, new = before.facts.get(name), after.facts.get(name)  # type: ignore[call-overload]
        if (old and (old.value, old.ruled_out)) == (new and (new.value, new.ruled_out)):
            continue
        said = "no limit any more" if new is None else morning.value_words(name, new, resolve)  # type: ignore[arg-type]
        lines.append(f"{label[:1].upper()}{label[1:]}: {said}")
    return tuple(lines)


def moved(
    before: Week, after: Week, rule: str, number: int
) -> tuple[tuple[Card, ...], tuple[Card, ...]]:
    """The jobs that left today's list and those that joined it, each with the reason it has now."""
    old, new = _sent(before, rule, number), _sent(after, rule, number)

    def cards(openings: Iterable[int]) -> tuple[Card, ...]:
        found = after.scene.corpus.openings
        return tuple(Card(found[o], outcome(after, rule, o, number)) for o in openings)

    return cards(o for o in old if o not in new), cards(o for o in new if o not in old)


def _sent(week: Week, rule: str, number: int) -> list[int]:
    run = week.ruled[rule].run
    if run is None:
        return []
    slate = run.slates.openings[week.row, number - 1]
    return [int(o) for o in slate[np.flatnonzero(run.sent[week.row, number - 1])]]


# --------------------------------------------------------------------------------------
# Words
# --------------------------------------------------------------------------------------


def offered(demo: Demo, session: Session | None) -> tuple[tuple[str, str], ...]:
    """The recorded examples not sent yet, by id and text."""
    used = session.recorded if session else ()
    examples = sorted(demo.messages.values(), key=lambda answer: answer.message_id)
    return tuple((a.message_id, a.text) for a in examples if a.message_id not in used)


def read_message(
    demo: Demo, session: Session, body: Body, rule: str = OLD, number: int = 1
) -> Reply:
    """A recorded example, by its id or by the same words typed, or anything else by the rules."""
    text, chosen = first(body, "message").strip(), first(body, "example")
    if chosen:
        answer = next((a for a in demo.messages.values() if a.message_id == chosen), None)
        if answer is None:
            return Reply(note="That example is not in this copy.")
    elif not text:
        return Reply(note="Type a message first.")
    else:
        answer = demo.messages.get(db.message_key(text))
    if answer is not None:
        session.recorded.add(answer.message_id)
        # The recorded reading holds what it quoted. It does not say that it passed over a reason,
        # so the rules look for one.
        private = parse_message(
            answer.text, session.person_id, demo.capture_date, demo.reader.cities
        ).reason_dropped
        return apply(
            demo, session, answer.events, rule, number, read_by=words.RECORDED,
            not_understood=answer.not_understood,
            reason_dropped=answer.reason_dropped or private,
        )  # fmt: skip
    found = parse_message(text, session.person_id, demo.capture_date, demo.reader.cities)
    return apply(
        demo, session, found.events, rule, number, read_by=words.JUST_NOW,
        not_understood=tuple(p for p in found.not_understood if p != NOT_ALL_READ),
        cut=NOT_ALL_READ in found.not_understood, reason_dropped=found.reason_dropped,
    )  # fmt: skip


# --------------------------------------------------------------------------------------
# The form
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Answers:
    """What the form shows: the answers as they stand."""

    text: dict[str, str]
    ticked: dict[str, tuple[str, ...]]


def answers(now: PrefState) -> Answers:
    def listed(name: PrefName) -> str:
        return ", ".join(now.get(name) or ())

    def number(name: PrefName) -> str:
        value = now.get(name)
        return "" if value is None else f"{value:g}"

    said = {True: "yes", False: "no", None: ""}
    return Answers(
        {
            "home_city": now.get("home_city") or "", "cities_ok": listed("cities_ok"),
            "pay_floor_lpa": number("pay_floor_lpa"),
            "years_experience": number("years_experience"),
            "excluded_companies": listed("excluded_companies"),
            **{name: said[now.get(name)] for name in YES_NO},
        },
        {name: tuple(now.get(name) or ()) for name in CHOICES},
    )  # fmt: skip


def read_form(demo: Demo, session: Session, body: Body, rule: str = OLD, number: int = 1) -> Reply:
    """Only the answers that differ from those in force become events."""
    shown, events, problems = answers(current(demo, session).state), [], []
    for name in ("relocation", "home_city", "cities_ok", "excluded_companies", "stretch_ok",
                 "years_experience", "pay_floor_lpa"):  # fmt: skip
        typed = first(body, name).strip()
        if name not in body or typed == shown.text[name]:
            continue
        value, problem = _value(demo, name, typed)
        if problem:
            problems.append(problem)
        else:
            events.append(_event(demo, session, name, value))
    for name, choices in CHOICES.items():
        if name not in body and name not in body.get("boxes", ()):
            continue
        ticked = body.get(name, ())
        if not set(ticked) <= set(choices):
            problems.append(f"Choose from the list for {state.LABELS[name]}.")
        elif set(ticked) != set(shown.ticked[name]):
            events.append(_event(demo, session, name, sorted(set(ticked)) or None))
    note = None if events or problems else "Nothing in the form was changed."
    return apply(demo, session, events, rule, number, problems=tuple(problems), note=note)


def _event(demo: Demo, session: Session, name: Any, value: Any) -> PrefEvent:
    return PrefEvent.model_validate(
        {
            "event_id": "new-1", "person_id": session.person_id, "field": name,
            "op": "remove" if value is None else "set", "value": value, "strength": "prefer",
            "status": "active", "valid_until": None, "source_quote": words.BY_FORM,
            "reason_dropped": False, "turn": None, "supersedes": None, "at": demo.capture_date,
        }
    )  # fmt: skip


def _value(demo: Demo, name: str, typed: str) -> tuple[Any, str | None]:
    """A value to store, None for "no limit", or what is wrong with it."""
    if not typed:
        return None, None
    if name in YES_NO:
        known = {"yes": True, "no": False}
        return known.get(typed), None if typed in known else "Choose yes or no."
    if name in ("years_experience", "pay_floor_lpa"):
        top = MAX_YEARS if name == "years_experience" else MAX_PAY
        try:
            number = float(typed)
        except ValueError:
            number = math.nan
        if not 0 <= number <= top:
            return None, f"Give {state.LABELS[name]} as a number from 0 to {top:,.0f}."
        return round(number, 2), None
    items = [" ".join(item.split()) for item in typed.split(",") if item.strip()]
    if name == "excluded_companies":
        if len(items) > MAX_NAMES or any(len(item) > MAX_NAME for item in items):
            return None, "Name at most 20 companies, with commas between them."
        return items or None, None
    places = [demo.corpus.resolve(item) for item in ([typed] if name == "home_city" else items)]
    if not places or any(place is None or place.city is None for place in places):
        return None, (
            f"I do not know every place given for {state.LABELS[name]}. Use the name of a large "
            "city, with commas between several."
        )
    cities = [place.city for place in places if place is not None]
    return cities[0] if name == "home_city" else sorted({c for c in cities if c}), None
