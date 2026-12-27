"""Three-state checks, clause by clause of the check rulebook in docs/BUILD_LOG.md."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from itertools import product
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from morning_read import checks
from morning_read.checks import FAIL, PASS, UNKNOWN
from morning_read.prefs.state import current_state, readings
from morning_read.schemas import Policy

from ._engine_world import (
    BASE,
    CITIES,
    DAYS,
    FAMILIES,
    MODES,
    STRETCH,
    changed,
    event,
    field,
    person_events,
    place,
    random_people,
    small_corpus,
    years,
)
from .test_risk_model import PROTECTED

HASH = "sha256:" + "ab" * 32
NAMES = {PASS: "pass", FAIL: "fail", UNKNOWN: "unknown"}


def result(
    check: str,
    prefs: Mapping[str, Any],
    values: Mapping[str, Any],
    policy: Policy = BASE,
    company: str = "Acme",
    states: Mapping[str, str] | None = None,
) -> str:
    fields = {
        name: field(HASH, name, value, (states or {}).get(name, "stated"))
        for name, value in values.items()
    }
    state = current_state(person_events("p0001", prefs), "p0001", DAYS[-1])
    found = checks.evaluate(policy, checks.Posting(HASH, company, fields), state, CITIES.resolve)
    assert set(found) == set(checks.CHECKS)
    return found[check].result  # type: ignore[index]


PUNE = {"home_city": "Pune", "cities_ok": ["Mumbai"]}


@pytest.mark.parametrize(
    ("prefs", "location", "mode", "expected"),
    [
        ({}, place("Pune"), None, "pass"),
        (PUNE, place("Pune"), None, "pass"),
        (PUNE, place("Poona"), None, "pass"),  # another name of the same city
        (PUNE, place("Mumbai", None), None, "pass"),
        (PUNE, place("Kochi"), None, "fail"),
        (PUNE, place("Nowhereville", None), None, "unknown"),  # may be a suburb of Pune
        (PUNE, place(None, "United States"), None, "fail"),
        (PUNE, place(None, "India"), None, "unknown"),
        (PUNE, place("Nowhereville"), None, "unknown"),
        (PUNE, place("Nowhereville", "United States"), None, "fail"),
        ({"cities_ok": ["Pune"]}, place(None, "India"), None, "unknown"),  # no home, no country
        (PUNE, place("Kochi") + place("Pune"), None, "pass"),
        (PUNE, place("Kochi") + place(None, "India"), None, "unknown"),
        (PUNE, place(None, "India"), "remote", "pass"),
        (PUNE, place("Kochi"), "remote", "pass"),
        (PUNE, place("Kochi", None), "remote", "pass"),  # the city gives the country
        (PUNE, place(None, "United States"), "remote", "fail"),
        (PUNE, place("Kochi"), "hybrid", "fail"),
        (PUNE, None, "remote", "unknown"),
    ],
)
def test_location(prefs: Any, location: Any, mode: str | None, expected: str) -> None:
    values: dict[str, Any] = {} if location is None else {"location": location}
    if mode:
        values["work_mode"] = mode
    assert result("location", prefs, values) == expected


def after(prefs: Mapping[str, Any], *changes: Any) -> Any:
    """The state after some `remove` events."""
    events = person_events("p0001", prefs)
    for number, (name, value) in enumerate(changes, 50):
        events = (*events, event("p0001", number, name, value, op="remove"))
    return current_state(events, "p0001", DAYS[-1])


def judged(check: str, state: Any, values: Mapping[str, Any]) -> str:
    posting = checks.Posting(HASH, "Acme", {n: field(HASH, n, v) for n, v in values.items()})
    return checks.evaluate(BASE, posting, state, CITIES.resolve)[check].result  # type: ignore[index]


def test_amendment_1_places_come_from_the_preference_state() -> None:
    stays = PUNE | {"relocation": False}
    assert result("location", stays, {"location": place("Mumbai")}) == "fail"
    moves = {"home_city": "Pune", "relocation": True}  # and no city named: any in the country
    for where, expected in [
        (place("Kochi"), "pass"), (place(None), "pass"), (place("Nowhereville"), "pass"),
        (place(None, "United States"), "fail"), (place("Nowhereville", None), "unknown"),
    ]:  # fmt: skip
        assert result("location", moves, {"location": where}) == expected
    not_kochi = after(moves, ("cities_ok", ["Kochi"]))
    assert judged("location", not_kochi, {"location": place("Kochi")}) == "fail"
    assert judged("location", not_kochi, {"location": place("Chennai")}) == "pass"


def test_amendment_2_only_ruled_out_values() -> None:
    no_gtm = after({}, ("role_families", ["gtm"]))
    assert judged("role_family", no_gtm, {"role_family": "gtm"}) == "fail"
    assert judged("role_family", no_gtm, {"role_family": "other"}) == "pass"
    assert judged("role_family", no_gtm, {}) == "unknown"
    no_office = after({}, ("work_modes_ok", ["onsite"]))
    assert judged("work_mode", no_office, {"work_mode": "onsite"}) == "fail"
    assert judged("work_mode", no_office, {"work_mode": "remote"}) == "pass"


def test_amendment_3_an_open_top_never_contradicts_the_floor() -> None:
    pay = {"min": 10e5, "max": None, "currency": "INR", "period": "year"}
    assert result("pay", {"pay_floor_lpa": 20.0}, {"pay": pay}) == "unknown"
    assert result("pay", {"pay_floor_lpa": 10.0}, {"pay": pay}) == "pass"


def test_amendment_5_unknown_years_stay_unknown() -> None:
    assert result("experience", {}, {"experience_years": years(None)}) == "unknown"


def test_amendment_6_a_city_elsewhere_with_no_work_mode_is_a_miss() -> None:
    assert result("location", PUNE, {"location": place("Kochi")}) == "fail"


def test_amendment_7_a_remote_job_at_home_matches_even_in_a_ruled_out_city() -> None:
    state = after(PUNE, ("cities_ok", ["Kochi"]))
    values = {"location": place("Kochi"), "work_mode": "remote"}
    assert judged("location", state, values) == "pass"
    assert judged("location", state, {"location": place("Kochi")}) == "fail"


def test_amendment_8_names_are_compared_after_resolving_both_sides() -> None:
    old_names = {"home_city": "Poona", "cities_ok": ["Bombay"]}
    assert result("location", old_names, {"location": place("Mumbai")}) == "pass"
    unlisted = {"home_city": "Nowhereville"}
    assert result("location", unlisted, {"location": place(" nowhereville ", None)}) == "pass"
    assert result("location", unlisted, {"location": place("Elsewhere", None)}) == "unknown"
    spelled = after({"home_city": "Pune", "cities_ok": ["Bombay"]}, ("cities_ok", ["Mumbai"]))
    assert judged("location", spelled, {"location": place("Mumbai")}) == "fail"


def test_amendment_9_only_ruled_out_cities_on_record() -> None:
    state = after({}, ("cities_ok", ["Kochi", "Mumbai"]))
    for where, expected in [
        (place("Cochin"), "fail"), (place("Kochi") + place("Mumbai"), "fail"),
        (place("Kochi") + place("Pune"), "pass"), (place(None), "pass"),
    ]:  # fmt: skip
        assert judged("location", state, {"location": where}) == expected
    assert judged("location", state, {}) == "unknown"


def test_amendment_10_an_empty_accepted_list_accepts_nothing() -> None:
    pairs = [("work_mode", "work_modes_ok", "remote"), ("role_family", "role_families", "gtm"),
             ("employment_type", "employment_types_ok", "full_time")]  # fmt: skip
    for check, pref, value in pairs:
        assert result(check, {pref: []}, {check: value}) == "fail"
        assert result(check, {pref: []}, {}) == "unknown"
    nowhere = after({"home_city": "Pune"}, ("cities_ok", ["Pune"]))
    for where in (place("Pune"), place("Kochi"), place(None)):
        assert judged("location", nowhere, {"location": where}) == "fail"


def test_an_ambiguous_remote_does_not_count_as_remote() -> None:
    values = {"location": place("Kochi"), "work_mode": "remote"}
    assert result("location", PUNE, values, states={"work_mode": "ambiguous"}) == "fail"


@pytest.mark.parametrize(
    ("low", "high", "condition", "have", "policy", "expected"),
    [
        (3, None, None, 3.0, BASE, "pass"),
        (3, None, None, 2.9, BASE, "fail"),
        (3, None, None, 2.0, STRETCH, "pass"),
        (3, None, None, 1.9, STRETCH, "fail"),
        (3.3, None, None, 2.3, STRETCH, "pass"),  # exactly one year, in floats
        (3, 5, None, 7.0, BASE, "pass"),
        (3, 5, None, 7.1, BASE, "fail"),
        (3, 5, None, 30.0, changed(BASE, checks__experience__over_rule="ignore"), "pass"),
        (3, None, "with a degree", 4.0, BASE, "unknown"),
        (5, None, "with a degree", 4.0, BASE, "fail"),
        (None, None, None, 0.0, BASE, "pass"),
    ],
)
def test_experience(low: Any, high: Any, condition: Any, have: float, policy: Any, expected: str) -> None:  # fmt: skip
    values = {"experience_years": years(low, high, condition)}
    assert result("experience", {"years_experience": have}, values, policy) == expected


def test_experience_alternatives_scope_and_silence() -> None:
    either = {
        "alternatives": years(8)["alternatives"] + years(5, None, "with a Master's")["alternatives"]
    }
    values = {"experience_years": either | {"scope": "overall"}}
    assert [result("experience", {"years_experience": y}, values) for y in (8.0, 6.0, 4.0)] == [
        "pass", "unknown", "fail"]  # fmt: skip
    skill = {"experience_years": years(3) | {"scope": "skill"}}
    assert result("experience", {"years_experience": 1.0}, skill) == "unknown"
    assert result("experience", {}, {"experience_years": years(3)}) == "unknown"


def test_the_stretch_can_be_limited_to_those_who_want_it() -> None:
    policy = changed(STRETCH, checks__experience__short_tolerance_who="opted_in")
    values = {"experience_years": years(3)}
    found = [
        result("experience", {"years_experience": 2.5} | wish, values, policy)
        for wish in ({"stretch_ok": True}, {"stretch_ok": False}, {})
    ]
    assert found == ["pass", "fail", "fail"]


@pytest.mark.parametrize(
    ("floor", "low", "high", "currency", "period", "expected"),
    [
        (None, 1e5, None, "INR", "year", "pass"),
        (20.0, 10e5, 20e5, "INR", "year", "pass"),
        (20.0, 10e5, 19e5, "INR", "year", "fail"),
        (20.0, 25e5, None, "INR", "year", "pass"),
        (12.0, None, 1e5, "INR", "month", "pass"),
        (12.1, None, 1e5, "INR", "month", "fail"),
        (20.0, 10e5, None, "INR", "year", "unknown"),  # "from 10 lakh": no top is stated
        (12.0, 90e3, 120e3, "USD", "year", "unknown"),
        (12.0, 500.0, None, "INR", "hour", "unknown"),
    ],
)
def test_pay(floor: Any, low: Any, high: Any, currency: str, period: str, expected: str) -> None:
    values = {"pay": {"min": low, "max": high, "currency": currency, "period": period}}
    prefs = {} if floor is None else {"pay_floor_lpa": floor}
    assert result("pay", prefs, values) == expected


def test_closed_lists_and_companies() -> None:
    assert result("work_mode", {"work_modes_ok": ["remote"]}, {"work_mode": "hybrid"}) == "fail"
    assert result("work_mode", {"work_modes_ok": ["hybrid"]}, {"work_mode": "hybrid"}) == "pass"
    assert result("work_mode", {}, {}) == "pass"
    kinds = {"employment_types_ok": ["full_time"]}
    assert result("employment_type", kinds, {"employment_type": "contract"}) == "fail"
    assert result("role_family", {"role_families": ["gtm"]}, {"role_family": "other"}) == "fail"
    out = {"excluded_companies": [" ACME "]}
    assert result("excluded_company", out, {}) == "fail"
    assert result("excluded_company", out, {}, company="Acme Labs") == "pass"
    assert result("excluded_company", out, {}, company="  ") == "unknown"
    assert result("excluded_company", {}, {}, company="  ") == "pass"


def test_each_result_names_its_sources() -> None:
    state = current_state(person_events("p0001", PUNE), "p0001", DAYS[-1])
    posting = checks.Posting(HASH, "Acme", {"location": field(HASH, "location", place("Pune"))})
    found = checks.evaluate(BASE, posting, state, CITIES.resolve)
    assert found["location"].field_ref == f"{HASH}/location"
    assert found["location"].pref_ref == "p0001-e001,p0001-e002"
    assert found["pay"].pref_ref is None and found["pay"].field_ref is None
    assert found["excluded_company"].field_ref == "opening/company"


PREFS: dict[str, Any] = {
    "years_experience": 5.0, "home_city": "Pune", "work_modes_ok": MODES, "pay_floor_lpa": 1.0,
    "employment_types_ok": ["full_time"], "role_families": FAMILIES,
}  # fmt: skip
VALUES: dict[str, Any] = {
    "location": place("Pune"), "work_mode": "remote", "experience_years": years(2),
    "pay": {"min": 9e6, "max": None, "currency": "INR", "period": "year"},
    "employment_type": "full_time", "role_family": "software",
}  # fmt: skip
FIELD_OF = {"experience": "experience_years"}


@given(
    wanted=st.sets(st.sampled_from(sorted(PREFS))),
    known=st.sets(st.sampled_from(sorted(VALUES))),
    ambiguous=st.sets(st.sampled_from(sorted(VALUES))),
    policy=st.sampled_from([BASE, STRETCH]),
)
def test_unknown_never_becomes_pass(
    wanted: set[str], known: set[str], ambiguous: set[str], policy: Policy
) -> None:
    """Every value here would pass, so a wrong `pass` could only come from a missing one."""
    prefs = {name: PREFS[name] for name in wanted}
    values = {name: VALUES[name] for name in known}
    states = dict.fromkeys(ambiguous, "ambiguous")
    needs = {
        "location": "home_city", "work_mode": "work_modes_ok", "pay": "pay_floor_lpa",
        "employment_type": "employment_types_ok", "role_family": "role_families",
    }  # fmt: skip
    for check, pref in needs.items():
        stated = check in known - ambiguous
        expected = "pass" if pref not in wanted or stated else "unknown"
        assert result(check, prefs, values, policy, states=states) == expected
    stated = "experience_years" in known - ambiguous and "years_experience" in wanted
    found = result("experience", prefs, values, policy, states=states)
    assert found == ("pass" if stated else "unknown")


def test_the_table_agrees_with_single_checks() -> None:
    """The engine uses tables, the trace uses single checks. They share one judge."""
    prefs = [{}, PREFS, PUNE | {"years_experience": 1.0}, {"excluded_companies": ["acme"]}]
    states = [current_state(person_events("p0001", p), "p0001", DAYS[-1]) for p in prefs]
    rows = [VALUES, {}, {"location": place(None)}, VALUES | {"experience_years": years(9)}]
    postings = [
        checks.Posting(HASH, "Acme", {n: field(HASH, n, v) for n, v in row.items()}) for row in rows
    ]
    for policy in (BASE, STRETCH):
        table = checks.tables(policy, states, postings, CITIES.resolve)
        for r, state in enumerate(states):
            for o, posting in enumerate(postings):
                single = checks.evaluate(policy, posting, state, CITIES.resolve)
                for name, codes in table.items():
                    assert NAMES[int(codes[r, o])] == single[name].result
    assert table["pay"].dtype == np.int8


def test_only_confirmed_preferences_are_read() -> None:
    events = (event("p0001", 1, "home_city", "Pune", status="pending"),)
    state = current_state(events, "p0001", DAYS[-1])
    posting = checks.Posting(HASH, "Acme", {"location": field(HASH, "location", place("Kochi"))})
    assert checks.evaluate(BASE, posting, state, CITIES.resolve)["location"].result == "pass"


def test_amendment_12_a_ruled_out_city_outside_the_table_is_compared_as_written() -> None:
    state = after({"home_city": "Pune"}, ("cities_ok", ["Nowhere Ville"]))
    assert judged("location", state, {"location": place(" nowhere  VILLE ", None)}) == "fail"
    assert judged("location", state, {"location": place("Elsewhere", None)}) == "unknown"
    only_out = after({}, ("cities_ok", ["Nowhere Ville"]))
    assert judged("location", only_out, {"location": place("nowhere ville")}) == "fail"
    assert judged("location", only_out, {"location": place("Elsewhere")}) == "pass"


@pytest.mark.parametrize("op", ["set", "remove"])
@pytest.mark.parametrize(
    ("check", "pref", "limit", "values"),
    [
        ("location", "cities_ok", ["Kochi"], {"location": place("Kochi")}),
        ("work_mode", "work_modes_ok", ["remote"], {"work_mode": "remote"}),
        ("employment_type", "employment_types_ok", ["contract"], {"employment_type": "contract"}),
        ("role_family", "role_families", ["gtm"], {"role_family": "gtm"}),
    ],
)
def test_a_listed_limit_holds_whatever_its_strength(
    check: str, pref: str, limit: list[str], values: dict[str, Any], op: str
) -> None:
    """`set` accepts only the value, `remove` rules it out. "prefer" weakens neither."""
    other = {"location": place("Chennai"), "work_mode": "onsite",
             "employment_type": "full_time", "role_family": "product"}  # fmt: skip
    for strength in ("never", "prefer"):
        said = event("p0001", 1, pref, limit, op=op, strength=strength)
        state = current_state((said,), "p0001", DAYS[-1])
        named, others = ("pass", "fail") if op == "set" else ("fail", "pass")
        assert judged(check, state, values) == named
        assert judged(check, state, {check: other[check]}) == others


@pytest.mark.parametrize("strength", ["never", "prefer"])
def test_single_limits_hold_whatever_their_strength(strength: str) -> None:
    def state(**prefs: Any) -> Any:
        said = [
            event("p0001", n, name, value, strength=strength)
            for n, (name, value) in enumerate(prefs.items(), 1)
        ]
        return current_state(said, "p0001", DAYS[-1])

    pay = {"min": 10e5, "max": 12e5, "currency": "INR", "period": "year"}
    assert judged("pay", state(pay_floor_lpa=20.0), {"pay": pay}) == "fail"
    stays = state(home_city="Pune", cities_ok=["Kochi"], relocation=False)
    assert judged("location", stays, {"location": place("Kochi")}) == "fail"
    posting = checks.Posting(HASH, "Acme", {})
    found = checks.evaluate(BASE, posting, state(excluded_companies=["Acme"]), CITIES.resolve)
    assert found["excluded_company"].result == "fail"


def test_amendment_13_willing_to_move_within_a_country_that_is_not_known() -> None:
    moves = {"home_city": "Whitefield", "relocation": True}
    for where in (place("Pune"), place("New York", "United States"), place("Pune", None)):
        assert result("location", moves, {"location": where}) == "unknown"
    assert result("location", moves, {"location": place("Whitefield", None)}) == "pass"
    out = after(moves, ("cities_ok", ["Kochi"]))
    assert judged("location", out, {"location": place("Kochi")}) == "fail"
    assert judged("location", out, {"location": place("Pune")}) == "unknown"
    # Not willing to go anywhere: a city that is not accepted stays a miss.
    for limits in ({"relocation": False}, {}, {"relocation": True, "cities_ok": ["Mumbai"]}):
        prefs = {"home_city": "Whitefield"} | limits
        assert result("location", prefs, {"location": place("Pune")}) == "fail"
    country = {"home_city": "India", "relocation": True}  # a country is not a home city
    assert result("location", country, {"location": place("Pune")}) == "unknown"


@pytest.mark.parametrize("country", ["India", "United States", "USA", " united  states "])
def test_amendment_14_a_city_that_is_a_country_name_is_that_country(country: str) -> None:
    people = [
        PUNE, PUNE | {"relocation": False}, {"home_city": "Pune", "relocation": True}, {},
        {"home_city": "Whitefield", "relocation": True}, {"cities_ok": ["Pune"]},
    ]  # fmt: skip
    for prefs in people:
        for mode in ({}, {"work_mode": "remote"}, {"work_mode": "onsite"}):
            as_city = mode | {"location": place(country, None)}
            as_country = mode | {"location": place(None, country)}
            assert result("location", prefs, as_city) == result("location", prefs, as_country)
    expected = "unknown" if country == "India" else "fail"
    assert result("location", PUNE, {"location": place(country, None)}) == expected


@pytest.mark.parametrize(
    ("prefs", "location", "mode", "expected"),
    [
        (PUNE, place(None, "Mumbai"), None, "pass"),  # the city in the country slot is the city
        (PUNE, place(None, " bombay "), None, "pass"),  # under any of its names
        (PUNE, place(None, "Kochi"), None, "fail"),
        (PUNE, place(None, "Kochi"), "remote", "pass"),  # Kochi gives India, the home country
        (PUNE, place("Nowhereville", "Pune"), None, "unknown"),  # India, and maybe a suburb
        (PUNE, place("Nowhereville", "Pune"), "remote", "pass"),
        (PUNE, place("Kochi", "Mumbai"), None, "fail"),  # the stated city is kept
        (PUNE, place("Mumbai", "Kochi"), None, "pass"),
        (PUNE, place("Nowhereville", "New York"), None, "fail"),  # abroad
        (PUNE, place(None, "New York"), "remote", "fail"),
        ({"home_city": "Pune", "relocation": True}, place(None, "Kochi"), None, "pass"),
        (PUNE, place(None, "Singapore"), None, "fail"),  # a country's name is the country
        (PUNE, place(None, "Singapore"), "remote", "fail"),
        ({"home_city": "Singapore"}, place(None, "Singapore"), None, "unknown"),  # no city named
        ({"home_city": "Singapore"}, place(None, " singapore "), "remote", "pass"),
    ],
)
def test_amendment_15_a_city_in_the_country_slot(
    prefs: Any, location: Any, mode: str | None, expected: str
) -> None:
    values: dict[str, Any] = {"location": location} | ({"work_mode": mode} if mode else {})
    assert result("location", prefs, values) == expected


def test_amendment_15_holds_in_tables_and_citations() -> None:
    people = [PUNE, {"home_city": "Pune", "relocation": True}, {"home_city": "Singapore"}, {}]
    states = [current_state(person_events("p0001", p), "p0001", DAYS[-1]) for p in people]
    rows = [
        {"location": place(None, "Mumbai")}, {"location": place(None, "Kochi")},
        {"location": place(None, "Kochi"), "work_mode": "remote"},
        {"location": place("Nowhereville", "Pune")}, {"location": place(None, "Singapore")},
        {"location": place(None, "Singapore"), "work_mode": "remote"},
    ]  # fmt: skip
    postings = [
        checks.Posting(HASH, "Acme", {n: field(HASH, n, v) for n, v in row.items()}) for row in rows
    ]
    table = checks.tables(BASE, states, postings, CITIES.resolve)["location"]
    for r, state in enumerate(states):
        for o, posting in enumerate(postings):
            single = checks.evaluate(BASE, posting, state, CITIES.resolve)["location"].result
            assert NAMES[int(table[r, o])] == single
    assert [NAMES[int(c)] for c in table[0]] == [
        "pass", "fail", "pass", "unknown", "fail", "fail"]  # fmt: skip
    far = {"location": place(None, "Kochi"), "work_mode": "remote"}
    both = f"{HASH}/location,{HASH}/work_mode"
    assert cited(person_events("p0001", PUNE), far)["location"]["field_ref"] == both


def cited(prefs: Any, values: Mapping[str, Any]) -> dict[Any, Any]:
    posting = checks.Posting(HASH, "Acme", {n: field(HASH, n, v) for n, v in values.items()})
    ways = readings(prefs, "p0001", DAYS[-1])
    waiting = current_state(prefs, "p0001", DAYS[-1]).pending
    return {
        n: checks.references(n, posting, ways, BASE, CITIES.resolve, waiting) for n in checks.CHECKS
    }


def test_a_remote_job_cites_the_way_of_working_where_that_decides() -> None:
    both = f"{HASH}/location,{HASH}/work_mode"
    me = person_events("p0001", PUNE)
    far = {"location": place("Kochi"), "work_mode": "remote"}
    assert cited(me, far)["location"]["field_ref"] == both
    assert (
        cited(me, {"location": place(None), "work_mode": "remote"})["location"]["field_ref"] == both
    )
    alone = f"{HASH}/location"
    for values in (
        {"location": place("Pune"), "work_mode": "remote"},  # a match without it
        {"location": place("Kochi"), "work_mode": "onsite"},
        {"location": place(None, "United States"), "work_mode": "remote"},  # a miss either way
    ):
        assert cited(me, values)["location"]["field_ref"] == alone
    assert checks.evaluate(
        BASE, checks.Posting(HASH, "Acme", {n: field(HASH, n, v) for n, v in far.items()}),
        current_state(me, "p0001", DAYS[-1]), CITIES.resolve,
    )["location"].field_ref == both  # fmt: skip


def test_an_unconfirmed_change_is_cited_where_it_makes_a_difference() -> None:
    me = person_events("p0001", PUNE | {"work_modes_ok": ["hybrid"]})
    move = event("p0001", 50, "home_city", "Kochi", status="pending")
    said = (*me, move)
    held = cited(said, {"location": place("Kochi"), "work_mode": "hybrid"})
    assert held["location"]["pref_ref"] == "p0001-e001,p0001-e002,p0001-e050"
    assert held["work_mode"]["pref_ref"] == "p0001-e003"
    either_way = cited(said, {"location": place("Mumbai"), "work_mode": "hybrid"})
    assert either_way["location"]["pref_ref"] == "p0001-e001,p0001-e002"
    floor = event("p0001", 51, "pay_floor_lpa", 20.0, status="pending")
    assert cited((*said, floor), {})["pay"]["pref_ref"] == "p0001-e051"


# --- What a check may read (docs/EVAL_PLAN.md section 6, SPEC R8) --------------------------------

PREFS_ALLOWED = {
    "experience": {"years_experience"}, "pay": {"pay_floor_lpa"}, "work_mode": {"work_modes_ok"},
    "employment_type": {"employment_types_ok"}, "location": {"home_city", "cities_ok", "relocation"},
    "role_family": {"role_families"}, "excluded_company": {"excluded_companies"},
}  # fmt: skip
FIELDS_ALLOWED = {
    "experience": {"experience_years"}, "pay": {"pay"}, "work_mode": {"work_mode"},
    "employment_type": {"employment_type"}, "location": {"location", "work_mode"},
    "role_family": {"role_family"}, "excluded_company": set(),
}  # fmt: skip
ABOUT_THE_JOB = {"role_family": {"family"}, "role_families": {"families"}}
"""The kind of role, not relatives."""


class Watched(dict[Any, Any]):
    """A mapping that notes every name asked for."""

    def __init__(self, given: Mapping[Any, Any]) -> None:
        super().__init__(given)
        self.asked: set[str] = set()

    def __getitem__(self, name: Any) -> Any:
        self.asked.add(name)
        return super().__getitem__(name)

    def get(self, name: Any, default: Any = None) -> Any:
        self.asked.add(name)
        return super().get(name, default)

    def __contains__(self, name: Any) -> bool:
        self.asked.add(name)
        return super().__contains__(name)

    def _all(self) -> Any:
        raise AssertionError("a check may not read every value at once")

    __iter__ = keys = values = items = _all


def names_read() -> tuple[dict[Any, set[str]], dict[Any, set[str]]]:
    """What each check asks for, watched while it judges invented people and postings."""
    told, stated = ({n: set() for n in checks.CHECKS} for _ in range(2))
    corpus = small_corpus()
    policies = [
        BASE,
        changed(
            BASE,
            checks__experience__short_tolerance_years=1.0,
            checks__experience__short_tolerance_who="opted_in",
        ),
    ]
    for person_id, events in random_people(3, 12).items():
        state = current_state(events, person_id, DAYS[-1])
        for policy, name in product(policies, checks.CHECKS):
            facts = Watched(state.facts)
            me = dataclasses.replace(state, facts=facts)
            person = checks._person_key(name, me, policy, CITIES.resolve)
            told[name] |= facts.asked
            for posting in corpus.postings:
                fields = Watched(posting.fields)
                watched = dataclasses.replace(posting, fields=fields)
                read = checks._posting_key(name, watched, CITIES.resolve)
                checks._judge(name, person, read, policy.checks.experience)
                stated[name] |= fields.asked
    return told, stated


def test_the_checks_read_only_the_recorded_inputs() -> None:
    told, stated = names_read()
    opted_in = {"experience": {"years_experience", "stretch_ok"}}
    assert told == PREFS_ALLOWED | opted_in
    assert stated == FIELDS_ALLOWED
    assert {n: set(names) for n, names in checks.PREFS_OF.items()} == PREFS_ALLOWED
    assert dict(checks.FIELD_OF) == {n: min(f) for n, f in FIELDS_ALLOWED.items() if f}


def test_no_check_reads_a_protected_attribute_or_listed_proxy() -> None:
    told, stated = names_read()
    names = set().union(
        checks.CHECKS, checks.FIELD_OF.values(), *checks.PREFS_OF.values(), *told.values(),
        *stated.values(), {f.name for f in dataclasses.fields(checks.Posting)},
    )  # fmt: skip
    for name in names:
        words = set(name.split("_")) - ABOUT_THE_JOB.get(name, set())
        assert not words & (PROTECTED | {"age", "family", "families"}), name
