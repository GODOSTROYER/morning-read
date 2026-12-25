"""Preference events add up to one state, whoever asks, and undo and expiry are exact."""

import json
import os
import random
from typing import Any

import pytest

from morning_read.prefs.state import (
    EVERY,
    Preferences,
    PrefState,
    Result,
    allowed_both_ways,
    answer,
    answer_matters,
    both_ways,
    cities_allowed,
    current_state,
    readings,
    record,
)
from morning_read.schemas import LIST_PREFS, PrefEvent

PERSON = "p0001"
SEQUENCES = 1000 if os.environ.get("MR_FAST") == "1" else 10_000
CITIES = ["Bengaluru", "Hyderabad", "Jaipur", "Mumbai", "Pune"]
VALUES: dict[str, list[Any]] = {
    "home_city": CITIES,
    "cities_ok": CITIES,
    "relocation": [True, False],
    "work_modes_ok": ["hybrid", "onsite", "remote"],
    "pay_floor_lpa": [12.0, 18.0, 30.0],
    "employment_types_ok": ["contract", "full_time", "internship"],
    "excluded_companies": ["Paytm", "Zeta"],
}


def event(
    field: str,
    value: Any,
    op: str = "set",
    status: str = "active",
    until: str | None = None,
    quote: str | None = "said so",
) -> PrefEvent:
    return PrefEvent.model_validate(
        {"event_id": "new", "person_id": PERSON, "field": field, "op": op, "value": value,
         "strength": "prefer", "status": status, "valid_until": until, "source_quote": quote,
         "reason_dropped": False, "turn": None, "supersedes": None, "at": "2026-12-01"}
    )  # fmt: skip


def random_event(rng: random.Random, at: str) -> PrefEvent:
    field = rng.choice(sorted(VALUES))
    if field in LIST_PREFS:
        op = rng.choice(["set", "add", "remove"])
        value: Any = sorted(rng.sample(VALUES[field], rng.randint(1, 2)))
    else:
        op, value = "set", rng.choice(VALUES[field])
    until = f"2026-12-{rng.randint(int(at[-2:]), 31):02d}" if rng.random() < 0.25 else None
    return event(field, value, op, rng.choice(["active", "active", "pending"]), until)


def values(state: PrefState) -> dict[str, Any]:
    return {name: (fact.value, fact.ruled_out) for name, fact in state.facts.items()}


# --- an independent, slower account of what the state should be ---

Said = tuple[str, str, Any, str | None]


def expected_values(log: list[Said], at: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field, op, value, until in log:
        if until is not None and until < at:
            continue
        if field not in LIST_PREFS:
            out[field] = (value, ())
            continue
        have, never = out.get(field, (None, ()))
        if op == "set":
            have, never = sorted(value), ()
        elif op == "add":
            # "Contract is fine too" from someone who set no limit leaves everything allowed.
            start = have if have is not None else set(EVERY.get(field, ())) - set(never)
            have = sorted(set(start) | set(value))
            never = tuple(sorted(set(never) - set(value)))
        else:
            start = have if have is not None else EVERY.get(field)
            have = None if start is None else sorted(set(start) - set(value))
            never = tuple(sorted(set(never) | set(value)))
        out[field] = (have, never)
    return out


def test_every_surface_agrees_after_any_sequence() -> None:
    rng = random.Random(20261225)
    for _ in range(SEQUENCES):
        prefs = Preferences({PERSON: ()})
        log: list[Said] = []
        steps: list[tuple[PrefState, list[Said]]] = []
        day = 1
        for _ in range(rng.randint(1, 7)):
            day = min(31, day + rng.randint(0, 6))
            at = f"2026-12-{day:02d}"
            state = prefs.current_state(PERSON, at)
            move = rng.random()
            if move < 0.2 and steps:
                assert prefs.undo(PERSON)
                earlier, log = steps.pop()
                assert prefs.current_state(PERSON, earlier.at) == earlier  # restored exactly
            elif move < 0.45 and state.pending:
                steps.append((state, list(log)))
                asked, yes = rng.choice(state.pending), rng.random() < 0.6
                clash = (
                    asked.field == "cities_ok"
                    and asked.op != "remove"
                    and state.get("relocation") is False
                    and set(asked.value) - {state.get("home_city")}  # type: ignore[arg-type]
                )
                prefs.answer(PERSON, asked.event_id, yes, at)
                if yes:
                    log.append((asked.field, asked.op, asked.value, asked.valid_until))
                    if clash:
                        log.append(("relocation", "set", True, asked.valid_until))
            else:
                new = random_event(rng, at)
                clash = (
                    new.field == "cities_ok"
                    and new.op != "remove"
                    and state.get("relocation") is False
                    and set(new.value) - {state.get("home_city")}  # type: ignore[arg-type]
                )
                steps.append((state, list(log)))
                outcome = prefs.record(PERSON, [new], at)
                waits = bool(clash) or new.status == "pending"
                assert outcome == ("ask" if clash else "pending" if waits else "apply")
                if not waits:
                    log.append((new.field, new.op, new.value, new.valid_until))

            state = prefs.current_state(PERSON, at)
            assert values(state) == expected_values(log, at)
            events = prefs.events(PERSON)
            stored = [PrefEvent.model_validate(json.loads(json.dumps(e.row()))) for e in events]
            assert current_state(events, PERSON, at) == state
            assert Preferences({PERSON: stored}).current_state(PERSON, at) == state
            assert prefs.readings(PERSON, at)[0].facts == state.facts
            assert len({e.event_id for e in events}) == len(events)
            assert len({e.field for e in state.pending}) == len(state.pending)
            assert (state.question is None) == (not state.pending)
            # A fact is always backed by events that are in force today.
            for fact in state.facts.values():
                assert fact.sources
                assert all(s.valid_until is None or s.valid_until >= at for s in fact.sources)
            later = prefs.current_state(PERSON, "2027-02-01")
            assert values(later) == expected_values(log, "2027-02-01")  # what lapses, lapses


# --- the both-ways rule ---

Job = dict[str, Any]


def allows(state: PrefState, job: Job) -> bool:
    """A small stand-in for the matching checks of a later milestone."""
    return result(state, job) == "pass"


def result(state: PrefState, job: Job) -> Result:
    if job["city"] is None:
        return "unknown"
    modes = state.get("work_modes_ok")
    if modes is not None and job["mode"] not in modes:
        return "fail"
    floor = state.get("pay_floor_lpa")
    if floor is not None and job["pay"] < floor:
        return "fail"
    places = cities_allowed(state)
    if job["mode"] != "remote" and places is not None:
        if job["city"] in places.ruled_out:
            return "fail"
        if job["city"] not in places.cities and not places.any_in_country:
            return "fail"
    return "pass"


def test_nothing_sent_fails_under_either_reading() -> None:
    rng = random.Random(7)
    at = "2026-12-20"
    pending_cases = sent = held = 0
    for _ in range(SEQUENCES // 4):
        events: tuple[PrefEvent, ...] = ()
        for _ in range(rng.randint(2, 6)):
            events, _ = record(events, [random_event(rng, at)], PERSON, at)
        state = current_state(events, PERSON, at)
        ways = readings(events, PERSON, at)
        assert len(ways) == 2 ** len(state.pending)
        if not state.pending:
            continue
        pending_cases += 1
        jobs = [
            {
                "city": rng.choice([*CITIES, None]),
                "mode": rng.choice(VALUES["work_modes_ok"]),
                "pay": rng.choice([10, 20, 40]),
            }
            for _ in range(5)
        ]
        # The readings by hand: answer every pending change yes, one after the other.
        accepted = events
        for waiting in state.pending:
            # Accepting a city elsewhere also settles an open question about moving.
            still_open = {e.event_id for e in current_state(accepted, PERSON, at).pending}
            if waiting.event_id in still_open:
                accepted = answer(accepted, waiting.event_id, True, PERSON, at)
        both = (state, current_state(accepted, PERSON, at))
        for job in jobs:
            verdict = both_ways(ways, lambda s, job=job: result(s, job))  # type: ignore[misc]
            sends = allowed_both_ways(ways, lambda s, job=job: allows(s, job))  # type: ignore[misc]
            assert sends == (verdict == "pass")
            if sends:
                sent += 1
                assert all(allows(s, job) for s in both)
            elif allows(state, job):
                held += 1
                assert verdict == "depends"
    assert pending_cases > SEQUENCES // 16 and sent > 100 and held > 100


def test_a_question_is_worth_asking_only_if_the_list_changes() -> None:
    at = "2026-12-20"
    events, _ = record(
        (), [event("home_city", "Bengaluru"), event("relocation", False)], PERSON, at
    )
    events, outcome = record(events, [event("home_city", "Jaipur", status="pending")], PERSON, at)
    assert outcome == "pending"
    ways = readings(events, PERSON, at)
    onsite = [{"city": "Bengaluru", "mode": "onsite", "pay": 20}]
    remote = [{"city": "Bengaluru", "mode": "remote", "pay": 20}]
    assert answer_matters(ways, lambda s: [allows(s, job) for job in onsite])
    assert not answer_matters(ways, lambda s: [allows(s, job) for job in remote])


# --- conflicts, questions and expiry ---


def start(*events: PrefEvent) -> Preferences:
    prefs = Preferences({})
    prefs.record(PERSON, events, "2026-12-01")
    return prefs


def test_a_clear_change_replaces_the_old_wish() -> None:
    prefs = start(event("pay_floor_lpa", 20.0))
    assert prefs.record(PERSON, [event("pay_floor_lpa", 25.0)], "2026-12-02") == "apply"
    old, new = prefs.events(PERSON)
    assert (old.status, new.status, new.supersedes) == ("superseded", "active", old.event_id)
    assert prefs.current_state(PERSON, "2026-12-02").get("pay_floor_lpa") == 25.0


def test_conflicting_wishes_give_one_question_and_the_older_rule_holds() -> None:
    prefs = start(event("home_city", "Bengaluru"), event("cities_ok", ["Bengaluru", "Pune"]))
    assert prefs.record(PERSON, [event("relocation", False)], "2026-12-02") == "apply"
    state = prefs.current_state(PERSON, "2026-12-02")
    assert cities_allowed(state).cities == ("Bengaluru",)  # type: ignore[union-attr]

    wish = event("cities_ok", ["Hyderabad"], "add")
    assert prefs.record(PERSON, [wish], "2026-12-03") == "ask"
    state = prefs.current_state(PERSON, "2026-12-03")
    assert cities_allowed(state).cities == ("Bengaluru",)  # type: ignore[union-attr]
    assert state.question is not None and state.question.kind == "conflict"
    assert "Hyderabad" in state.question.text and "Which holds?" in state.question.text
    assert len(state.pending) == 1

    prefs.answer(PERSON, state.question.event_id, True, "2026-12-03")
    state = prefs.current_state(PERSON, "2026-12-03")
    assert state.get("relocation") is True and "Hyderabad" in cities_allowed(state).cities  # type: ignore[union-attr]
    assert state.question is None
    assert prefs.undo(PERSON)
    assert prefs.current_state(PERSON, "2026-12-03").question is not None


def test_no_leaves_everything_as_it_was() -> None:
    prefs = start(event("home_city", "Bengaluru"))
    before = prefs.current_state(PERSON, "2026-12-02").facts
    prefs.record(PERSON, [event("home_city", "Jaipur", status="pending")], "2026-12-02")
    question = prefs.current_state(PERSON, "2026-12-02").question
    assert question is not None
    assert (
        question.text == "About your city: should I change it to Jaipur? So far I have Bengaluru."
    )
    prefs.answer(PERSON, question.event_id, False, "2026-12-02")
    state = prefs.current_state(PERSON, "2026-12-02")
    assert state.facts == before and not state.pending
    with pytest.raises(ValueError, match="no pending change"):
        prefs.answer(PERSON, question.event_id, True, "2026-12-02")


def test_a_temporary_change_lapses_after_its_last_day() -> None:
    prefs = start(event("home_city", "Bengaluru"))
    prefs.record(PERSON, [event("home_city", "Jaipur", until="2026-12-15")], "2026-12-02")
    assert prefs.current_state(PERSON, "2026-12-15").get("home_city") == "Jaipur"
    assert prefs.current_state(PERSON, "2026-12-16").get("home_city") == "Bengaluru"


def test_many_possible_changes_never_pile_up() -> None:
    """Thirty messages about cities still leave one question, and few readings."""
    prefs = start(event("home_city", "Bengaluru"), event("relocation", False))
    for number in range(30):
        prefs.record(PERSON, [event("cities_ok", [f"City {number}"], "add")], "2026-12-02")
    state = prefs.current_state(PERSON, "2026-12-02")
    assert len(state.pending) == 1 and len(state.pending[0].value) == 30  # type: ignore[arg-type]
    assert len(prefs.readings(PERSON, "2026-12-02")) == 2


def test_a_first_conversation_is_not_weighed_against_itself() -> None:
    told = [event("relocation", False), event("cities_ok", ["Pune"]), event("home_city", "Pune")]
    events, outcome = record((), told, PERSON, "2026-12-02", whole_story=True)
    assert outcome == "apply" and not current_state(events, PERSON, "2026-12-02").pending


def test_a_ruled_out_value_stays_out() -> None:
    prefs = start(event("home_city", "Pune"), event("relocation", True))
    places = cities_allowed(prefs.current_state(PERSON, "2026-12-02"))
    assert places is not None and places.any_in_country
    prefs.record(PERSON, [event("cities_ok", ["Mumbai"], "remove")], "2026-12-02")
    places = cities_allowed(prefs.current_state(PERSON, "2026-12-02"))
    assert places is not None and places.any_in_country and places.ruled_out == ("Mumbai",)
    prefs.record(PERSON, [event("work_modes_ok", ["onsite"], "remove")], "2026-12-02")
    assert prefs.current_state(PERSON, "2026-12-02").get("work_modes_ok") == ["hybrid", "remote"]


def test_other_people_are_not_touched() -> None:
    stored = {"p0002": (event("home_city", "Pune"),)}
    prefs = Preferences(stored)
    prefs.record(PERSON, [event("home_city", "Jaipur")], "2026-12-02")
    assert not prefs.undo("p0002") and prefs.events("p0002") == stored["p0002"]


# --- found by the review ---


@pytest.mark.parametrize(
    ("field", "value"), [("employment_types_ok", "contract"), ("work_modes_ok", "remote")]
)
def test_fine_too_narrows_nothing_when_nothing_was_said(field: str, value: str) -> None:
    prefs = start(event(field, [value], "add"))
    state = prefs.current_state(PERSON, "2026-12-02")
    assert state.get(field) == sorted(EVERY[field])  # type: ignore[arg-type]
    waiting = start(event(field, [value], "add", "pending"))
    asked = waiting.current_state(PERSON, "2026-12-02").pending[0]
    waiting.answer(PERSON, asked.event_id, True, "2026-12-02")
    assert waiting.current_state(PERSON, "2026-12-02").get(field) == sorted(EVERY[field])  # type: ignore[arg-type]


def test_a_first_conversation_lists_what_is_accepted() -> None:
    told = [event("work_modes_ok", ["hybrid"], "add"), event("work_modes_ok", ["remote"], "add")]
    events, _ = record((), told, PERSON, "2026-12-02", whole_story=True)
    assert current_state(events, PERSON, "2026-12-02").get("work_modes_ok") == ["hybrid", "remote"]


def test_a_replaced_question_is_told() -> None:
    prefs = start(event("employment_types_ok", ["full_time"]))
    prefs.record(
        PERSON, [event("employment_types_ok", ["contract"], "add", "pending")], "2026-12-02"
    )
    prefs.record(
        PERSON, [event("employment_types_ok", ["full_time"], "remove", "pending")], "2026-12-02"
    )
    state = prefs.current_state(PERSON, "2026-12-02")
    assert len(state.pending) == 1 and [e.value for e in state.set_aside] == [["contract"]]
    assert state.question is not None
    assert "contract" in state.question.text and "set aside" in state.question.text


def test_no_open_question_ever_disappears_untold() -> None:
    rng = random.Random(11)
    at, replaced = "2026-12-20", 0
    for _ in range(SEQUENCES // 4):
        events: tuple[PrefEvent, ...] = ()
        for _ in range(rng.randint(2, 6)):
            before = current_state(events, PERSON, at)
            new = random_event(rng, at)
            events, _ = record(events, [new], PERSON, at)
            after = current_state(events, PERSON, at)
            held = {e.event_id for e in after.pending}
            for old in [*before.pending, *before.set_aside]:
                if old.event_id in held or old.field != new.field:
                    continue
                now = [e for e in after.pending if e.field == old.field]
                if not now:  # a clear statement about the same thing settled it
                    assert after.get(old.field) is not None or after.facts.get(old.field)
                    continue
                same = now[0].op == old.op and isinstance(old.value, list)
                merged = same and set(old.value) <= set(now[0].value)  # type: ignore[arg-type]
                merged = merged or (now[0].op, now[0].value) == (old.op, old.value)
                assert merged or old.event_id in {e.event_id for e in after.set_aside}
                replaced += not merged
    assert replaced > SEQUENCES // 200


def test_a_clear_statement_settles_the_open_question() -> None:
    prefs = start(event("home_city", "Bengaluru"))
    prefs.record(PERSON, [event("home_city", "Jaipur", status="pending")], "2026-12-02")
    assert prefs.record(PERSON, [event("home_city", "Pune")], "2026-12-03") == "apply"
    state = prefs.current_state(PERSON, "2026-12-03")
    assert state.get("home_city") == "Pune" and not state.pending and state.question is None


def test_the_question_is_about_the_oldest_change() -> None:
    prefs = start(event("home_city", "Bengaluru"))
    prefs.record(PERSON, [event("home_city", "Jaipur", status="pending")], "2026-12-02")
    prefs.record(PERSON, [event("pay_floor_lpa", 30.0, status="pending")], "2026-12-03")
    question = prefs.current_state(PERSON, "2026-12-03").question
    assert question is not None and question.field == "home_city"


def test_a_ruled_out_city_is_never_allowed_whatever_its_spelling() -> None:
    told = [event("home_city", "Pune"), event("cities_ok", ["Bangalore", "Mumbai"]),
            event("cities_ok", ["Mumbai"], "remove"), event("cities_ok", ["Bengaluru"], "remove")]  # fmt: skip
    state = start(*told).current_state(PERSON, "2026-12-02")
    plain, resolved = (
        cities_allowed(state),
        cities_allowed(state, lambda n: {"Bangalore": "Bengaluru"}.get(n, n)),
    )
    assert plain is not None and "Mumbai" not in plain.cities
    assert resolved is not None and resolved.cities == ("Pune",)


def test_only_ruled_out_cities_leave_no_list_but_stay_on_record() -> None:
    state = start(event("cities_ok", ["Mumbai"], "remove")).current_state(PERSON, "2026-12-02")
    assert cities_allowed(state) is None
    assert state.facts["cities_ok"].ruled_out == ("Mumbai",)
