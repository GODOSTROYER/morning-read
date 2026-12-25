"""Preference events, and the one way to read what they add up to.

Events are kept in the order they were said. `current_state` folds them: a later event wins,
and an event that was undone, has lapsed or is still pending changes nothing. Whatever it
covered is then in force again, so undo and expiry need no special case.

Every function takes the event list. `Preferences` holds the lists of many people and, for a
visitor's session, the steps that undo walks back.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import Any, Final, Literal

from morning_read.schemas import LIST_PREFS, PrefEvent, PrefName, PrefValue

Events = tuple[PrefEvent, ...]
Result = Literal["pass", "fail", "unknown"]
Combined = Literal["pass", "fail", "unknown", "depends"]
Outcome = Literal["apply", "pending", "ask", "none"]

EVERY: Final[Mapping[str, tuple[str, ...]]] = {
    "work_modes_ok": ("hybrid", "onsite", "remote"),
    "employment_types_ok": ("contract", "full_time", "internship", "part_time"),
}
"""Fields with a short closed list. Ruling one value out leaves the others."""

LABELS: Final[Mapping[str, str]] = {
    "years_experience": "years of experience",
    "skills": "skills",
    "home_city": "city",
    "cities_ok": "cities you would work in",
    "relocation": "willing to move",
    "work_modes_ok": "ways of working",
    "pay_floor_lpa": "lowest pay, lakh a year",
    "employment_types_ok": "kinds of employment",
    "role_families": "kinds of role",
    "excluded_companies": "companies to leave out",
    "stretch_ok": "open to a stretch role",
}
PLAIN: Final[Mapping[str, str]] = {
    "full_time": "full-time",
    "part_time": "part-time",
    "data_ml": "data and machine learning",
    "gtm": "sales and marketing",
}


# --------------------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Fact:
    """One preference in force, with the events it came from."""

    value: PrefValue | None
    """None when the person only ruled values out."""
    ruled_out: tuple[str, ...]
    sources: Events


@dataclass(frozen=True)
class Question:
    """The one thing to ask while something is unconfirmed."""

    event_id: str
    kind: Literal["possible", "conflict"]
    field: PrefName
    text: str


@dataclass(frozen=True)
class PrefState:
    person_id: str
    at: str
    facts: Mapping[PrefName, Fact]
    pending: Events
    """Possible changes, oldest first. They are not in `facts`."""
    set_aside: Events = ()
    """Earlier possible changes that one in `pending` replaced. The person must be told."""

    def get(self, name: PrefName) -> Any:
        fact = self.facts.get(name)
        return None if fact is None else fact.value

    @property
    def question(self) -> Question | None:
        """At most one, about the oldest unconfirmed change."""
        return _question(self, self.pending[0]) if self.pending else None

    def content(self) -> dict[str, Any]:
        """What the state says, without where it came from. Hash this to notice a change."""
        return {
            "facts": {
                name: {"value": fact.value, "ruled_out": list(fact.ruled_out)}
                for name, fact in sorted(self.facts.items())
            },
            "pending": [
                {"field": e.field, "op": e.op, "value": e.value, "valid_until": e.valid_until}
                for e in self.pending
            ],
        }


@dataclass(frozen=True)
class CitiesAllowed:
    cities: tuple[str, ...]
    ruled_out: tuple[str, ...]
    any_in_country: bool
    """The person would move and named no city: any city in the country they live in."""


def cities_allowed(
    state: PrefState, resolve: Callable[[str], str] = lambda name: name
) -> CitiesAllowed | None:
    """Where the person could work on site, or None if they never said.

    A person who will not move is limited to the city they live in, whatever they said before.
    """
    home, named, moves = state.get("home_city"), state.get("cities_ok"), state.get("relocation")
    fact = state.facts.get("cities_ok")
    out = tuple(sorted({resolve(city) for city in fact.ruled_out})) if fact else ()
    home = None if home is None else resolve(home)
    named = None if named is None else [resolve(city) for city in named]
    if home is None and named is None:
        return None
    if moves is False and home is not None:
        cities = {home}
    else:
        cities = {*([home] if home else []), *(named or [])}
    elsewhere = moves is True and home is not None and not cities - {home}
    return CitiesAllowed(tuple(sorted(cities - set(out))), out, elsewhere)


def current_state(events: Sequence[PrefEvent], person_id: str, at: str) -> PrefState:
    """What is in force for one person on one day."""
    facts: dict[PrefName, Fact] = {}
    waiting = []
    for event in events:
        if event.person_id != person_id or not _in_time(event, at):
            continue
        if event.status == "pending":
            waiting.append(event)
        elif event.status != "undone":
            fact = _fold(facts.get(event.field), event)
            if fact is None:
                facts.pop(event.field, None)
            else:
                facts[event.field] = fact
    return PrefState(person_id, at, facts, tuple(waiting), _set_aside(events, waiting))


def _set_aside(events: Sequence[PrefEvent], waiting: Sequence[PrefEvent]) -> Events:
    """Possible changes that a later one, still open, took the place of without holding them."""
    by_id = {event.event_id: event for event in events}
    gone = []
    for event in waiting:
        old, held = by_id.get(event.supersedes or ""), event
        while old is not None and old.status == "undone" and old.field == event.field:
            if not _holds(held, old):
                gone.append(old)
            old = by_id.get(old.supersedes or "")
    return tuple(sorted(gone, key=lambda event: event.event_id))


def _holds(new: PrefEvent, old: PrefEvent) -> bool:
    if new.op != old.op:
        return False
    if new.field in LIST_PREFS and new.value and old.value:
        return set(_items(old.value)) <= set(_items(new.value))
    return new.value == old.value


def _in_time(event: PrefEvent, at: str) -> bool:
    """ISO dates sort as text. The last day counts."""
    return event.at <= at and (event.valid_until is None or at <= event.valid_until)


def _fold(fact: Fact | None, event: PrefEvent) -> Fact | None:
    if event.field not in LIST_PREFS:
        return None if event.op == "remove" else Fact(event.value, (), (event,))
    if event.op == "set":
        return Fact(sorted(set(_items(event.value))), (), (event,))
    if event.value is None:
        return None
    items = set(_items(event.value))
    before = fact or Fact(None, (), ())
    value = None if before.value is None else set(_items(before.value))
    out = set(before.ruled_out)
    if event.op == "add":
        if value is None and event.field in EVERY:
            # "Contract is fine too" from someone who set no limit narrows nothing.
            value = set(EVERY[event.field]) - out
        value, out = (value or set()) | items, out - items
    else:
        if value is None and event.field in EVERY:
            value = set(EVERY[event.field])
        value, out = None if value is None else value - items, out | items
    return Fact(
        None if value is None else sorted(value), tuple(sorted(out)), (*before.sources, event)
    )


def _items(value: Any) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


# --------------------------------------------------------------------------------------
# Changes. Each returns a new list and leaves the old one alone.
# --------------------------------------------------------------------------------------


def conflicts(state: PrefState, event: PrefEvent) -> bool:
    """Whether a new wish contradicts one the person stated about something else.

    Saying something new about the same thing is a change of mind and simply applies. Naming a
    city elsewhere after ruling out a move is not: only the person knows which one holds.
    """
    if event.field != "cities_ok" or event.op == "remove" or state.get("relocation") is not False:
        return False
    return bool(set(_items(event.value)) - {state.get("home_city")})


def record(
    events: Sequence[PrefEvent],
    new: Iterable[PrefEvent],
    person_id: str,
    at: str,
    *,
    whole_story: bool = False,
) -> tuple[Events, Outcome]:
    """Add what a reader found in one message. Ids are assigned here.

    An `active` event applies at once, unless it conflicts with a stated wish; then it waits as
    `pending`, like any possible change, and the older rule holds. `whole_story` is for the
    reading of a first conversation, which already says what holds in the end: its facts come in
    any order and are not weighed against each other. There, "hybrid is fine" starts the list of
    what is accepted; said later by someone who set no limit, it leaves everything allowed.
    """
    kept = list(events)
    done: list[Outcome] = []
    for found in new:
        state = current_state(kept, person_id, at)
        if whole_story and found.op == "add" and found.field in EVERY and state.get(found.field) is None:  # fmt: skip
            found = _copy(found, op="set")
        clash = not whole_story and conflicts(state, found)
        if found.status == "pending" or clash:
            done.append("ask" if clash else "pending")
            kept = _wait(kept, found, person_id, at)
        elif found.status == "active":
            done.append("apply")
            kept = _apply(kept, found, person_id, at)
    for outcome in ("ask", "pending", "apply"):
        if outcome in done:
            return tuple(kept), outcome
    return tuple(kept), "none"


def answer(
    events: Sequence[PrefEvent], event_id: str, yes: bool, person_id: str, at: str
) -> Events:
    """Settle one pending change. No leaves everything as it was."""
    asked = _pending(events, event_id)
    if not yes:
        return tuple(_marked(events, {event_id}, "undone"))
    return tuple(_accept(list(events), asked, person_id, at))


def _pending(events: Sequence[PrefEvent], event_id: str) -> PrefEvent:
    for event in events:
        if event.event_id == event_id and event.status == "pending":
            return event
    raise ValueError(f"no pending change {event_id}")


def _accept(events: list[PrefEvent], asked: PrefEvent, person_id: str, at: str) -> list[PrefEvent]:
    clash = conflicts(current_state(events, person_id, at), asked)
    # The pending event is spent. An active copy that names it in `supersedes` takes its place.
    kept = _marked(events, {asked.event_id}, "undone")
    yes = _copy(asked, status="active")
    kept = _apply(kept, yes, person_id, at, asked.event_id)
    if clash:  # the city holds, so the refusal to move does not
        moves = {"field": "relocation", "op": "set", "value": True}
        kept = _apply(kept, _copy(yes, **moves), person_id, at)
    return kept


def _apply(
    events: list[PrefEvent],
    event: PrefEvent,
    person_id: str,
    at: str,
    supersedes: str | None = None,
) -> list[PrefEvent]:
    replaced: set[str] = set()
    settled: set[str] = set()
    if event.op == "set" or event.value is None or event.field not in LIST_PREFS:
        state = current_state(events, person_id, at)
        fact = state.facts.get(event.field)
        replaced = {source.event_id for source in fact.sources} if fact else set()
        # A clear statement also settles whatever was still open about the same thing.
        settled = {e.event_id for e in state.pending if e.field == event.field}
        if supersedes is None and fact:
            supersedes = fact.sources[-1].event_id
    return [
        *_marked(_marked(events, replaced, "superseded"), settled, "undone"),
        _numbered(event, events, person_id, at, "active", supersedes),
    ]


def _wait(events: list[PrefEvent], event: PrefEvent, person_id: str, at: str) -> list[PrefEvent]:
    """At most one change waits per field. A second city joins the first; otherwise the newer
    possible change takes the older one's place."""
    older = [e for e in current_state(events, person_id, at).pending if e.field == event.field]
    supersedes = None
    for old in older:
        supersedes = old.event_id
        if event.field in LIST_PREFS and event.op == old.op != "set" and event.value and old.value:
            event = _copy(event, value=sorted({*_items(old.value), *_items(event.value)}))
    kept = _marked(events, {old.event_id for old in older}, "undone")
    return [*kept, _numbered(event, events, person_id, at, "pending", supersedes)]


def _numbered(
    event: PrefEvent,
    events: Sequence[PrefEvent],
    person_id: str,
    at: str,
    status: str,
    supersedes: str | None,
) -> PrefEvent:
    # The number never repeats, because undone events stay in the list.
    event_id = f"{person_id}-e{len(events) + 1:03d}"
    return _copy(
        event, event_id=event_id, person_id=person_id, at=at, status=status, supersedes=supersedes
    )


def _marked(events: Iterable[PrefEvent], ids: set[str], status: str) -> list[PrefEvent]:
    return [_copy(e, status=status) if e.event_id in ids else e for e in events]


def _copy(event: PrefEvent, **changes: Any) -> PrefEvent:
    return PrefEvent.model_validate({**event.model_dump(), **changes})


# --------------------------------------------------------------------------------------
# The both-ways rule
# --------------------------------------------------------------------------------------


def readings(events: Sequence[PrefEvent], person_id: str, at: str) -> tuple[PrefState, ...]:
    """Every way the preferences could turn out. The first is the state as it stands.

    With one pending change there are two readings: without it and with it. With more, each
    combination counts. At most one change waits per field, so there are never many.
    """
    now = current_state(events, person_id, at)
    states = [now]
    for size in range(1, len(now.pending) + 1):
        for chosen in combinations(now.pending, size):
            kept = list(events)
            for event in chosen:
                kept = _accept(kept, event, person_id, at)
            state = current_state(kept, person_id, at)
            states.append(replace(state, pending=(), set_aside=()))
    return (replace(now, pending=(), set_aside=()), *states[1:])


def both_ways(states: Sequence[PrefState], check: Callable[[PrefState], Result]) -> Combined:
    """One check under every reading. Only `pass` may lead to a send.

    `depends` means that the readings disagree. Such a job is held until the person answers,
    whatever a policy says about `unknown`, because one reading may rule it out.
    """
    results = {check(state) for state in states}
    return results.pop() if len(results) == 1 else "depends"


def allowed_both_ways(states: Sequence[PrefState], allows: Callable[[PrefState], bool]) -> bool:
    """Whether a job may be sent: every reading must allow it."""
    return all(allows(state) for state in states)


def answer_matters(states: Sequence[PrefState], choose: Callable[[PrefState], Any]) -> bool:
    """Whether to ask at all: only if today's list differs between the readings."""
    first = choose(states[0])
    return any(choose(state) != first for state in states[1:])


# --------------------------------------------------------------------------------------
# Questions
# --------------------------------------------------------------------------------------


def _question(state: PrefState, event: PrefEvent) -> Question:
    new = plain_value(event.value)
    if conflicts(state, event):
        text = (
            f"Earlier you ruled out moving to another city. Now you mention {new}. "
            f"Which holds? Until you answer, I keep to the earlier rule.{_told(state, event)}"
        )
        return Question(event.event_id, "conflict", event.field, text)
    ask = {"set": "should I change it to", "add": "should I add", "remove": "should I drop"}
    old = state.get(event.field)
    had = f" So far I have {plain_value(old)}." if old is not None else ""
    text = f"About your {LABELS[event.field]}: {ask[event.op]} {new}?{had}{_told(state, event)}"
    return Question(event.event_id, "possible", event.field, text)


def _told(state: PrefState, event: PrefEvent) -> str:
    ways = {"set": "changing to", "add": "adding", "remove": "dropping"}
    old = [
        f"{ways[e.op]} {plain_value(e.value)}" for e in state.set_aside if e.field == event.field
    ]
    return f" Your earlier maybe, {' and '.join(old)}, is set aside." if old else ""


def plain_value(value: PrefValue | None) -> str:
    """A value in plain words, never as stored."""
    if value is None:
        return "nothing"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:g}"
    items = [PLAIN.get(item, item) for item in _items(value)]
    if len(items) < 2:
        return "".join(items) or "nothing"
    return f"{', '.join(items[:-1])} and {items[-1]}"


# --------------------------------------------------------------------------------------
# Many people, and undo
# --------------------------------------------------------------------------------------


@dataclass
class Preferences:
    """The stored events of everyone, plus the edits made since. Nothing here is written out.

    The web app keeps one per visitor. The stored lists are shared and never change.
    """

    stored: Mapping[str, Sequence[PrefEvent]]
    _steps: dict[str, list[Events]] = field(default_factory=dict)

    def events(self, person_id: str) -> Events:
        steps = self._steps.get(person_id)
        return steps[-1] if steps else tuple(self.stored.get(person_id, ()))

    def current_state(self, person_id: str, at: str) -> PrefState:
        """The only way any page, check or panel reads preferences."""
        return current_state(self.events(person_id), person_id, at)

    def readings(self, person_id: str, at: str) -> tuple[PrefState, ...]:
        return readings(self.events(person_id), person_id, at)

    def record(
        self, person_id: str, new: Iterable[PrefEvent], at: str, *, whole_story: bool = False
    ) -> Outcome:
        """`whole_story` for someone's first description of themselves, as in `record`."""
        events, outcome = record(
            self.events(person_id), new, person_id, at, whole_story=whole_story
        )
        if outcome != "none":
            self._steps.setdefault(person_id, []).append(events)
        return outcome

    def answer(self, person_id: str, event_id: str, yes: bool, at: str) -> None:
        events = answer(self.events(person_id), event_id, yes, person_id, at)
        self._steps.setdefault(person_id, []).append(events)

    def undo(self, person_id: str) -> bool:
        """Take back the last message, edit or answer, exactly. False if there is none."""
        steps = self._steps.get(person_id)
        if not steps:
            return False
        steps.pop()
        return True
