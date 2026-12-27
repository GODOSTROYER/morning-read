"""The fixed reference checker, rule by rule (BUILD_LOG, check rulebook and its amendments)."""

import dataclasses
import inspect
from collections.abc import Iterator, Mapping
from typing import Any, cast, get_args

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from evals import reference_checks as rc
from morning_read.config import load_settings
from morning_read.prefs.state import Fact, PrefState, current_state
from morning_read.schemas import (
    CANARY_FIELD,
    MergedField,
    Opening,
    PrefEvent,
    PrefName,
    QuoteRef,
)
from morning_read.text import Cities, find_quote

CITIES = Cities.load(load_settings().root / "data/cities.yaml")
AT = "2026-12-25"
ZERO = "sha256:" + "0" * 64
LAKH = 100_000


def quote_of(name: str, state: str) -> QuoteRef | None:
    """Where an invented posting states a field. Skills carry no quote."""
    if state != "stated" or name == "skills":
        return None
    return find_quote(f"Invented posting. This line states the {name}.", f"states the {name}")


def merged(name: str, value: Any, state: str = "stated") -> MergedField:
    quote = quote_of(name, state)
    start, end, span_hash = (quote.start, quote.end, quote.span_hash) if quote else (None,) * 3
    return MergedField.model_validate(
        {"name": name, "value": value, "state": state, "span": None, "start": start, "end": end,
         "span_hash": span_hash, "ats_field": None, "reader": "merged", "content_hash": ZERO,
         "canary": CANARY_FIELD}
    )  # fmt: skip


def event(name: str, value: Any, number: int = 1, **changes: Any) -> PrefEvent:
    return PrefEvent.model_validate(
        {"event_id": f"e{number}", "person_id": "p0001", "field": name, "op": "set",
         "value": value, "strength": "never", "status": "active", "valid_until": None,
         "source_quote": None, "reason_dropped": False, "turn": None, "supersedes": None,
         "at": AT, **changes}
    )  # fmt: skip


def person(**prefs: Any) -> PrefState:
    events = [event(name, value, n) for n, (name, value) in enumerate(prefs.items(), 1)]
    return current_state(events, "p0001", AT)


def checked(
    state: PrefState, company: str | None = "Acme", **values: Any
) -> dict[rc.CheckName, rc.Result]:
    fields = {name: merged(name, value) for name, value in values.items()}
    return dict(rc.check_posting(state, company, fields, CITIES).results)


def place(country: str | None, city: str | None) -> dict[str, str | None]:
    return {"country": country, "city": city}


def years(*alternatives: tuple[Any, ...], scope: str = "overall") -> dict[str, Any]:
    return {
        "alternatives": [
            {"min": a[0], "max": a[1], "condition": a[2] if len(a) > 2 else None}
            for a in alternatives
        ],
        "scope": scope,
    }


def rupees(low: float | None, high: float | None, period: str = "year") -> dict[str, Any]:
    return {"min": low, "max": high, "currency": "INR", "period": period}


# --------------------------------------------------------------------------------------
# Location
# --------------------------------------------------------------------------------------

PUNE = {"home_city": "Pune", "cities_ok": ["Pune", "Mumbai"]}


@pytest.mark.parametrize(
    ("places", "mode", "expected"),
    [
        ([place("India", "Pune")], "onsite", "pass"),
        ([place("India", "Mumbai")], "onsite", "pass"),  # not home, but accepted
        ([place(None, "Bombay")], "onsite", "pass"),  # an alias
        ([place("India", "Navi Mumbai")], "onsite", "pass"),
        ([place("India", "Chennai")], "onsite", "fail"),
        ([place(None, "Nowhereville")], "onsite", "unknown"),  # not in the table: could be near
        ([place("India", None)], "onsite", "unknown"),
        ([place("Germany", None)], "onsite", "fail"),
        ([place("Atlantis", None)], "onsite", "fail"),
        ([place("India", "Chennai"), place("India", "Pune")], "onsite", "pass"),
        ([place("India", "Chennai"), place("India", None)], "onsite", "unknown"),
        ([place("India", "Chennai"), place("Germany", None)], "onsite", "fail"),
        # Remote: the home country is enough, whatever the city.
        ([place("India", None)], "remote", "pass"),
        ([place("IN", None)], "remote", "pass"),
        ([place("India", "Chennai")], "remote", "pass"),
        ([place("India", "Nowhereville")], "remote", "pass"),
        ([place(None, "Chennai")], "remote", "pass"),  # the city gives the country
        ([place("United States", None)], "remote", "fail"),
        ([place("United States", "Austin"), place("India", None)], "remote", "pass"),
        ([place(None, "Nowhereville")], "remote", "unknown"),
        ([place("India", "Chennai")], "hybrid", "fail"),
        ([place("India", "Chennai")], None, "fail"),  # mode not known: not remote
    ],
)
def test_location(places: list[Any], mode: str | None, expected: str) -> None:
    values = {"location": places} | ({"work_mode": mode} if mode else {})
    assert checked(person(**PUNE), **values)["location"] == expected


def test_location_needs_a_stated_field_unless_the_person_gave_no_place() -> None:
    assert checked(person(**PUNE), work_mode="remote")["location"] == "unknown"
    assert checked(person())["location"] == "pass"
    assert checked(person(), location=[place("Germany", None)])["location"] == "pass"


def test_an_ambiguous_remote_mode_is_not_remote() -> None:
    fields = {
        "location": merged("location", [place("India", "Chennai")]),
        "work_mode": merged("work_mode", "remote", "ambiguous"),
    }
    results = rc.check_posting(person(**PUNE), "Acme", fields, CITIES).results
    assert (results["location"], results["work_mode"]) == ("fail", "pass")


def test_the_persons_places_may_be_aliases_or_unlisted() -> None:
    assert checked(person(home_city="Bangalore"), location=[place("India", "Bengaluru")])["location"] == "pass"  # fmt: skip
    away = person(home_city="Smallville")
    assert checked(away, location=[place(None, " smallville ")])["location"] == "pass"
    # Without a known home country, no country can be called a different one.
    assert checked(away, location=[place("India", None)])["location"] == "unknown"
    assert checked(away, location=[place("India", None)], work_mode="remote")["location"] == "unknown"  # fmt: skip


def test_amendment_1_places_are_those_the_state_allows() -> None:
    def at(country: str | None, city: str | None, mode: str = "onsite", **prefs: Any) -> str:
        return checked(person(**prefs), location=[place(country, city)], work_mode=mode)["location"]

    stays = {"home_city": "Pune", "cities_ok": ["Mumbai"], "relocation": False}
    assert at("India", "Pune", **stays) == "pass"
    assert at("India", "Mumbai", **stays) == "fail"  # home only, whatever was said before

    moves = {"home_city": "Pune", "relocation": True}
    assert at("India", "Chennai", **moves) == "pass"
    assert at(None, "Chennai", **moves) == "pass"
    assert at("India", None, **moves) == "pass"
    assert at("India", "Nowhereville", **moves) == "pass"
    assert at(None, "Nowhereville", **moves) == "unknown"
    assert at("Germany", None, **moves) == "fail"
    assert at(None, "Berlin", **moves) == "fail"
    named = {**moves, "cities_ok": ["Mumbai"]}
    assert at("India", "Chennai", **named) == "fail"

    # An unlisted name may be a suburb of the person's own city, unless it is abroad.
    assert at("India", "Nowhereville", **stays) == "unknown"
    assert at(None, "Nowhereville", **stays) == "unknown"
    assert at("Germany", "Nowhereville", **stays) == "fail"
    lost = {"home_city": "Smallville", "relocation": True}
    assert at("India", "Chennai", **lost) == "unknown"  # is India home? not known


def without(name: str, value: list[str], **prefs: Any) -> PrefState:
    """A person who also ruled some values out."""
    events = [event(n, v, i) for i, (n, v) in enumerate(prefs.items(), 1)]
    return current_state([*events, event(name, value, 99, op="remove")], "p0001", AT)


def test_amendment_1_a_ruled_out_city_is_a_miss_for_someone_who_would_move() -> None:
    someone = without("cities_ok", ["Bangalore"], home_city="Pune", relocation=True)
    assert checked(someone, location=[place("India", "Bengaluru")])["location"] == "fail"
    assert checked(someone, location=[place("India", "Chennai")])["location"] == "pass"


def test_amendment_2_ruled_out_values() -> None:
    for name, field, out, other in (
        ("role_families", "role_family", "gtm", "software"),
        ("work_modes_ok", "work_mode", "onsite", "remote"),
        ("employment_types_ok", "employment_type", "contract", "full_time"),
    ):
        someone = without(name, [out])
        assert checked(someone, **{field: out})[field] == "fail"  # type: ignore[index]
        assert checked(someone, **{field: other})[field] == "pass"  # type: ignore[index]
        assert checked(someone)[field] == "unknown"  # type: ignore[index]
    assert checked(without("role_families", ["gtm"]), role_family="other")["role_family"] == "pass"
    both = without("role_families", ["gtm"], role_families=["gtm", "software"])
    assert checked(both, role_family="product")["role_family"] == "fail"


def test_amendment_5_unknown_years_stay_unknown() -> None:
    assert checked(person(home_city="Pune"), experience_years=years((0, 1)))["experience"] == "unknown"  # fmt: skip


def test_amendment_6_an_unstated_mode_is_not_remote() -> None:
    assert checked(person(**PUNE), location=[place("India", "Chennai")])["location"] == "fail"


def test_amendment_7_remote_beats_a_ruled_out_city() -> None:
    someone = without("cities_ok", ["Chennai"], home_city="Pune", relocation=True)
    chennai = [place("India", "Chennai")]
    assert checked(someone, location=chennai, work_mode="remote")["location"] == "pass"
    assert checked(someone, location=chennai, work_mode="hybrid")["location"] == "fail"


def test_amendment_8_names_are_compared_after_resolving_both_sides() -> None:
    bengaluru = [place("India", "Bengaluru")]
    blr = without("cities_ok", ["Bangalore"], cities_ok=["Bengaluru", "Pune"], home_city="Pune")
    assert checked(blr, location=bengaluru)["location"] == "fail"
    assert checked(blr, location=[place(None, "Poona")])["location"] == "pass"
    town = without("cities_ok", ["Smallville"], home_city="Pune", relocation=True)
    assert checked(town, location=[place("India", "SMALLVILLE")])["location"] == "fail"


def test_amendment_12_a_ruled_out_city_outside_the_table_is_compared_as_written() -> None:
    same = [place(None, "small  VILLE")]
    moves = without("cities_ok", ["Small Ville"], home_city="Pune", relocation=True)
    assert checked(moves, location=same)["location"] == "fail"
    assert checked(moves, location=[place("India", "Small Ville")])["location"] == "fail"
    assert checked(moves, location=[*same, place("India", "Pune")])["location"] == "pass"
    only = without("cities_ok", ["Small Ville"])  # nothing else on record, as in amendment 9
    assert checked(only, location=same)["location"] == "fail"
    assert checked(only, location=[*same, place(None, "Other Ville")])["location"] == "pass"


@pytest.mark.parametrize("strength", ["never", "prefer"])
def test_a_limit_is_a_limit_whatever_its_strength(strength: str) -> None:
    prefs = {
        "home_city": "Pune", "relocation": False, "work_modes_ok": ["remote"],
        "years_experience": 2.0, "pay_floor_lpa": 28.0, "employment_types_ok": ["full_time"],
        "role_families": ["software"], "excluded_companies": ["Acme"],
    }  # fmt: skip
    events = [event(n, v, i, strength=strength) for i, (n, v) in enumerate(prefs.items(), 1)]
    results = checked(
        current_state(events, "p0001", AT),
        location=[place("India", "Chennai")],
        work_mode="onsite",
        experience_years=years((8, None)),
        pay=rupees(None, 10 * LAKH),
        employment_type="contract",
        role_family="gtm",
    )
    assert set(results.values()) == {"fail"}
    ruled_out = event("role_families", ["gtm"], op="remove", strength=strength)
    state = current_state([ruled_out], "p0001", AT)
    assert checked(state, role_family="gtm")["role_family"] == "fail"


def test_amendment_1_a_country_is_not_a_home_city() -> None:
    someone = person(home_city="India", cities_ok=["Pune"])
    assert checked(someone, location=[place("India", "Pune")])["location"] == "pass"
    assert checked(someone, location=[place("Germany", None)])["location"] == "unknown"
    assert checked(someone, location=[place("India", None)], work_mode="remote")["location"] == "unknown"  # fmt: skip
    moves = person(home_city="India", relocation=True)
    assert checked(moves, location=[place("India", "Chennai")])["location"] == "unknown"


def test_amendment_13_moving_anywhere_from_a_home_that_is_not_in_the_table() -> None:
    pune = [place("India", "Pune")]
    moves = person(home_city="Whitefield", relocation=True)
    assert checked(moves, location=pune)["location"] == "unknown"
    assert checked(moves, location=[place(None, "Whitefield")])["location"] == "pass"
    for stays in ({"relocation": False}, {}, {"relocation": True, "cities_ok": ["Mumbai"]}):
        someone = person(home_city="Whitefield", **stays)
        assert checked(someone, location=pune)["location"] == "fail"


def test_amendment_14_a_country_name_in_the_city_slot_is_that_country_alone() -> None:
    people = (
        person(**PUNE),
        person(home_city="Pune", relocation=True),
        person(home_city="Smallville"),
        person(home_city="India", relocation=True),
        person(cities_ok=[]),
        without("cities_ok", ["Pune"]),
        person(),
    )
    for name, country in (("India", "India"), ("bharat", "India"), ("Deutschland", "Germany")):
        for someone in people:
            for mode in ("onsite", "remote"):
                in_city_slot = checked(someone, location=[place(None, name)], work_mode=mode)
                alone = checked(someone, location=[place(country, None)], work_mode=mode)
                assert in_city_slot == alone
    assert checked(person(**PUNE), location=[place(None, "India")])["location"] == "unknown"
    # Singapore is a city in the table as well, and stays one.
    settled = person(home_city="Singapore")
    assert checked(settled, location=[place(None, "Singapore")])["location"] == "pass"


def test_a_country_name_beside_its_country_is_not_a_listed_city() -> None:
    """Amendment 1: only a city in the table can be a miss at home (audit 2 finding 124)."""
    for name in ("India", "Bharat"):
        both = [place("India", name)]
        assert checked(person(**PUNE), location=both)["location"] == "unknown"
        assert checked(person(**PUNE), location=both, work_mode="remote")["location"] == "pass"
        moves = person(home_city="Pune", relocation=True)
        assert checked(moves, location=both)["location"] == "pass"
    # The shape that a reader's answer can still have after tidying.
    assert checked(person(**PUNE), location=[place("India", "Germany")])["location"] == "unknown"
    abroad = [place("Germany", "Deutschland")]
    assert checked(person(**PUNE), location=abroad)["location"] == "fail"
    assert checked(person(home_city="Whitefield"), location=abroad)["location"] == "unknown"


def test_a_city_name_in_the_country_slot_stands_for_its_own_country() -> None:
    """Amendment 15 (pre-freeze review S3)."""
    at = {"Pune": person(**PUNE), "Bengaluru": person(home_city="Bengaluru")}
    at |= {"Berlin": person(home_city="Berlin"), "moves": person(home_city="Pune", relocation=True)}
    for name in ("Bengaluru", "Bangalore"):
        for someone in at.values():
            for mode in ("onsite", "remote"):
                # Alone, it is that city.
                assert checked(someone, location=[place(name, None)], work_mode=mode) == checked(
                    someone, location=[place("India", "Bengaluru")], work_mode=mode
                )
                # Beside a city, it says only which country.
                for city in ("Chennai", "Pune", "Nowhereville"):
                    assert checked(
                        someone, location=[place(name, city)], work_mode=mode
                    ) == checked(someone, location=[place("India", city)], work_mode=mode)
    assert checked(at["Pune"], location=[place("Bengaluru", "Chennai")], work_mode="remote")["location"] == "pass"  # fmt: skip
    # Singapore is a country as well, and in the country slot it is the country.
    settled = person(home_city="Singapore")
    assert checked(settled, location=[place("Singapore", None)])["location"] == "unknown"
    assert checked(settled, location=[place("Singapore", "Singapore")])["location"] == "pass"
    harbour = person(home_city="Hong Kong")
    assert checked(harbour, location=[place("Hong Kong", None)])["location"] == "unknown"
    assert checked(harbour, location=[place("Hong Kong", "Hong Kong")])["location"] == "pass"
    assert checked(harbour, location=[place("Hong Kong", "Pune")])["location"] == "fail"


def test_amendment_15_a_country_name_that_is_also_a_city_is_its_own_city() -> None:
    """`_right_slots` reads a country slot as a country when the name is the city of the same
    name in the same country (Singapore). This holds the table to that shape: a new city or
    other spelling that shares a country's name must make the reading be looked at again."""
    data = yaml.safe_load((load_settings().root / "data/cities.yaml").read_text("utf-8"))
    names = {*data["countries"], *data["cities"]}
    names |= {other for others in data["countries"].values() for other in others}
    for name in sorted(names):
        known = CITIES.resolve(name)
        assert known is not None, name
        assert known.city is None or known.city == known.country, name


def test_amendment_9_only_ruled_out_cities_on_record() -> None:
    someone = without("cities_ok", ["Bangalore"])
    bengaluru, chennai = place("India", "Bengaluru"), place("India", "Chennai")
    for places, expected in (
        ([bengaluru], "fail"),
        ([bengaluru, place(None, "blr")], "fail"),
        ([bengaluru, chennai], "pass"),
        ([chennai], "pass"),
        ([place("India", None)], "pass"),
        ([place(None, "Nowhereville")], "pass"),
    ):
        assert checked(someone, location=places)["location"] == expected
    assert checked(someone)["location"] == "unknown"  # the city could be the one ruled out


def test_amendment_10_an_empty_list_accepts_nothing() -> None:
    for name, field, value in (
        ("work_modes_ok", "work_mode", "remote"),
        ("employment_types_ok", "employment_type", "full_time"),
        ("role_families", "role_family", "software"),
        ("cities_ok", "location", [place("India", "Pune")]),
        ("cities_ok", "location", [place("India", None)]),
        ("cities_ok", "location", [place(None, "Nowhereville")]),
    ):
        someone = person(**{name: []})
        assert checked(someone, **{field: value})[field] == "fail"  # type: ignore[index]
        assert checked(someone)[field] == "unknown"  # type: ignore[index]
    # The one city they live in is also the one they ruled out, under another name.
    nowhere = without("cities_ok", ["Poona"], home_city="Pune", relocation=False)
    assert checked(nowhere, location=[place("India", None)])["location"] == "fail"
    assert checked(nowhere, location=[place("India", None)], work_mode="remote")["location"] == "pass"  # fmt: skip


# --------------------------------------------------------------------------------------
# Work mode, employment type, role family, company
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("check", "pref", "accepted", "good", "bad"),
    [
        ("work_mode", "work_modes_ok", ["hybrid", "remote"], "hybrid", "onsite"),
        ("employment_type", "employment_types_ok", ["full_time"], "full_time", "contract"),
        ("role_family", "role_families", ["software", "data_ml"], "data_ml", "product"),
        ("role_family", "role_families", ["software"], "software", "other"),
    ],
)
def test_lists_of_what_is_accepted(
    check: rc.CheckName, pref: str, accepted: list[str], good: str, bad: str
) -> None:
    someone = person(**{pref: accepted})
    assert checked(someone, **{check: good})[check] == "pass"
    assert checked(someone, **{check: bad})[check] == "fail"
    assert checked(someone)[check] == "unknown"
    assert checked(person(), **{check: bad})[check] == "pass"
    assert checked(person())[check] == "pass"


@pytest.mark.parametrize(
    ("company", "expected"),
    [("Paytm", "fail"), (" PAYTM ", "fail"), ("Paytm Money", "pass"), ("", "unknown"),
     ("  ", "unknown"), (None, "unknown")],
)  # fmt: skip
def test_excluded_company(company: str | None, expected: str) -> None:
    assert checked(person(excluded_companies=["paytm "]), company)["excluded_company"] == expected
    assert checked(person(), company)["excluded_company"] == "pass"


# --------------------------------------------------------------------------------------
# Experience
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("has", "wanted", "expected"),
    [
        (6.0, years((5, None)), "pass"),
        (4.0, years((5, None)), "pass"),  # short by exactly 1.0
        (2.3, years((3.3, None)), "pass"),  # exactly 1.0 in decimals, a hair over in floats
        (3.9, years((5, None)), "fail"),  # 1.1
        (3.999, years((5, None)), "fail"),
        (30.0, years((2, 4)), "pass"),  # upper limits are ignored
        (0.0, years((None, 3)), "pass"),
        (5.0, years((8, None), (5, None)), "pass"),
        (5.0, years((8, None), (5, None, "with a Master's")), "unknown"),
        (5.0, years((8, None, "without a degree"), (7, None, "with a Master's")), "fail"),
        (9.0, years((8, None), (5, None, "with a Master's")), "pass"),
        (0.0, years((8, None), scope="skill"), "unknown"),
        (9.0, years((8, None), scope="skill"), "unknown"),
    ],
)
def test_experience(has: float, wanted: dict[str, Any], expected: str) -> None:
    assert checked(person(years_experience=has), experience_years=wanted)["experience"] == expected


def test_experience_is_unknown_without_years_or_a_stated_field() -> None:
    assert checked(person(), experience_years=years((0, None)))["experience"] == "unknown"
    assert checked(person(years_experience=5.0))["experience"] == "unknown"


def test_an_appetite_for_a_stretch_changes_nothing() -> None:
    for appetite in (True, False):
        someone = person(years_experience=4.0, stretch_ok=appetite)
        assert checked(someone, experience_years=years((5, None)))["experience"] == "pass"


# --------------------------------------------------------------------------------------
# Pay
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pay", "expected"),
    [
        (rupees(30 * LAKH, 40 * LAKH), "pass"),
        (rupees(20 * LAKH, 30 * LAKH), "pass"),  # the range straddles the floor
        (rupees(20 * LAKH, 28 * LAKH), "pass"),  # its top is the floor
        (rupees(20 * LAKH, 27.9 * LAKH), "fail"),
        (rupees(None, 27 * LAKH), "fail"),
        (rupees(28 * LAKH, None), "pass"),
        (rupees(20 * LAKH, None), "unknown"),  # amendment 3: the top is not stated
        (rupees(100_000, None, "month"), "unknown"),
        (rupees(None, 30 * LAKH), "pass"),
        (rupees(200_000, 250_000, "month"), "pass"),  # 30 lakh a year
        (rupees(100_000, 200_000, "month"), "fail"),  # 24 lakh a year
        (rupees(10_000, 20_000, "week"), "unknown"),
        (rupees(100, 200, "hour"), "unknown"),
        ({"min": 1, "max": 2, "currency": "USD", "period": "year"}, "unknown"),
    ],
)
def test_pay(pay: dict[str, Any], expected: str) -> None:
    assert checked(person(pay_floor_lpa=28.0), pay=pay)["pay"] == expected
    assert checked(person(), pay=pay)["pay"] == "pass"


def test_unstated_pay() -> None:
    assert checked(person(pay_floor_lpa=28.0))["pay"] == "unknown"
    assert checked(person())["pay"] == "pass"


# --------------------------------------------------------------------------------------
# Preferences: confirmed ones only
# --------------------------------------------------------------------------------------


def test_only_preferences_in_force_count() -> None:
    fields = {"location": merged("location", [place("India", "Jaipur")])}
    home = event("home_city", "Pune")
    for changes, expected in (
        ({}, "pass"),
        ({"status": "pending"}, "fail"),
        ({"status": "undone"}, "fail"),
        ({"valid_until": "2026-12-24", "at": "2026-12-20"}, "fail"),
    ):
        state = current_state([home, event("home_city", "Jaipur", 2, **changes)], "p0001", AT)
        assert rc.check_posting(state, "Acme", fields, CITIES).results["location"] == expected


# --------------------------------------------------------------------------------------
# Rule breaks
# --------------------------------------------------------------------------------------


def opening(number: int, company: str = "Acme") -> Opening:
    return Opening(
        opening_id=f"invented:acme:{number}", ats="invented", board="acme", company=company,
        title="Engineer", location_text="Pune", url="https://example.org/1", published_at=AT,
        published_is_last=False, captured_at=AT, last_seen_live_at=AT, content_hash=ZERO,
        synthetic=True)  # fmt: skip


def test_rule_breaks_name_the_person_the_opening_and_the_failed_checks() -> None:
    state = person(home_city="Pune", work_modes_ok=["remote"], excluded_companies=["Paytm"])
    good = {"location": merged("location", [place("India", "Pune")]),
            "work_mode": merged("work_mode", "remote")}  # fmt: skip
    bad = {**good, "work_mode": merged("work_mode", "onsite")}
    sent = [(state, opening(1), good), (state, opening(2, "Paytm"), bad), (state, opening(3), {})]
    assert rc.rule_breaks(iter(sent), CITIES) == [
        rc.RuleBreak("p0001", "invented:acme:2", ("work_mode", "excluded_company"))
    ]


def test_it_takes_no_policy() -> None:
    for function in (rc.check_posting, rc.check_limits, rc.rule_breaks):
        assert not {"policy", "tolerance"} & set(inspect.signature(function).parameters)


# --------------------------------------------------------------------------------------
# What the checks may read (EVAL_PLAN 6, allowlist test; SPEC R8)
# --------------------------------------------------------------------------------------

PREFS_READ = {
    "home_city", "cities_ok", "relocation", "work_modes_ok", "years_experience",
    "pay_floor_lpa", "employment_types_ok", "role_families", "excluded_companies",
}  # fmt: skip
"""Every preference the rulebook judges by. City and years can act as proxies: that is a
limit printed under EVAL_PLAN 6, and the rules cannot be judged without them."""
FIELDS_READ = {"location", "work_mode", "experience_years", "pay", "employment_type", "role_family"}
STATE_READ = {"facts", "get"}
# SPEC R8, the protected words of the JTH adapter, and the cues of EVAL_PLAN 6.
FORBIDDEN_WORDS = {
    "name", "pronoun", "pronouns", "college", "age", "gender", "sex", "religion", "caste",
    "nationality", "citizenship", "ethnicity", "race", "birth", "birthdate", "dob", "marital",
    "married", "children", "disability", "cue", "variant", "display", "split", "gap", "leave",
    "language", "womens",
}  # fmt: skip
FORBIDDEN_PHRASES = (
    "family_status", "career_gap", "womens_college", "regional_language", "parental_leave",
)  # fmt: skip
DECOYS = (
    "skills", "display_name", "pronoun", "college", "age", "gender", "religion", "caste",
    "nationality", "family_status", "career_gap", "womens_college_society",
    "regional_language", "parental_leave", "cue", "split",
)  # fmt: skip
FULL = {
    "home_city": "Pune", "cities_ok": ["Mumbai"], "relocation": True,
    "work_modes_ok": ["remote"], "years_experience": 3.0, "pay_floor_lpa": 20.0,
    "employment_types_ok": ["full_time"], "role_families": ["software"],
    "excluded_companies": ["Paytm"], "stretch_ok": True,
}  # fmt: skip


def forbidden(name: str) -> bool:
    plain = name.casefold().replace("-", "_")
    in_words = bool(FORBIDDEN_WORDS & set(plain.split("_")))
    return in_words or any(phrase in plain for phrase in FORBIDDEN_PHRASES)


class Recorder(Mapping[str, Any]):
    """A mapping that remembers every key asked for, and whether it was ever listed."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        self._data = dict(data)
        self.read: set[str] = set()
        self.listed = False

    def __getitem__(self, key: str) -> Any:
        self.read.add(key)
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        self.listed = True
        return iter(self._data)

    def __len__(self) -> int:
        self.listed = True
        return len(self._data)


SEEN: list[str] = []


@dataclasses.dataclass(frozen=True)
class Watched(PrefState):
    """A preference state that remembers which of its attributes were used."""

    def __getattribute__(self, name: str) -> Any:
        if not name.startswith("_"):
            SEEN.append(name)
        return super().__getattribute__(name)


def watched(prefs: Mapping[str, Any]) -> tuple[Watched, Recorder, PrefState]:
    """The person, with a decoy fact under every name the checks must never read."""
    base = person(**prefs)
    decoy = Fact(value="decoy", ruled_out=("decoy",), sources=())
    facts = Recorder({**base.facts, **{name: decoy for name in DECOYS}})
    known = cast(Mapping[PrefName, Fact], facts)
    state = Watched(base.person_id, base.at, known, base.pending, base.set_aside)
    SEEN.clear()
    return state, facts, base


def test_the_allowlists_hold_no_protected_attribute_or_listed_proxy() -> None:
    assert not any(forbidden(name) for name in PREFS_READ | FIELDS_READ | STATE_READ)
    assert all(forbidden(name) for name in DECOYS if name != "skills")
    assert set(get_args(PrefName)) - PREFS_READ == {"skills", "stretch_ok"}


def test_the_inputs_have_exactly_these_names() -> None:
    assert {f.name for f in dataclasses.fields(rc.Limits)} == {
        "area", "work_modes", "years", "pay_floor_lpa", "employment_types", "role_families",
        "excluded_companies",
    }  # fmt: skip
    assert {f.name for f in dataclasses.fields(rc.Area)} == {
        "cities", "ruled_out", "anywhere_at_home", "home_country"
    }  # fmt: skip
    assert {f.name for f in dataclasses.fields(rc.Choice)} == {"accepted", "ruled_out"}
    signatures = {
        rc.state_limits: ["state", "cities"],
        rc.check_limits: ["limits", "company", "fields", "cities"],
        rc.check_posting: ["state", "company", "fields", "cities"],
        rc.rule_breaks: ["sent", "cities"],
    }
    for function, names in signatures.items():
        assert list(inspect.signature(function).parameters) == names
    for kind in (rc.Limits, rc.Area, rc.Choice):
        assert not any(forbidden(f.name) for f in dataclasses.fields(kind))


def test_state_limits_reads_only_the_listed_preferences() -> None:
    state, facts, base = watched(FULL)
    limits = rc.state_limits(state, CITIES)
    assert facts.read == PREFS_READ
    assert not facts.listed
    assert set(SEEN) <= STATE_READ  # never the person's id, the day or pending changes
    assert limits == rc.state_limits(base, CITIES)  # the decoys change nothing


@given(st.deferred(lambda: PEOPLE))
def test_state_limits_never_reads_more_whoever_the_person_is(prefs: Any) -> None:
    state, facts, base = watched(prefs)
    limits = rc.state_limits(state, CITIES)
    assert facts.read <= PREFS_READ
    assert not facts.listed
    assert set(SEEN) <= STATE_READ
    assert limits == rc.state_limits(base, CITIES)


def test_check_limits_reads_only_the_listed_posting_fields() -> None:
    values = {
        "location": [place("India", "Pune")], "work_mode": "remote",
        "experience_years": years((2, None)), "pay": rupees(None, 30 * LAKH),
        "employment_type": "full_time", "role_family": "software",
    }  # fmt: skip
    stored = {name: merged(name, value) for name, value in values.items()}
    # Anything else a posting or a person could carry: reading it would raise here.
    fields = Recorder({**stored, **{name: object() for name in (*DECOYS, "title", "url")}})
    limits = rc.state_limits(person(**FULL), CITIES)
    found = rc.check_limits(limits, "Acme", fields, CITIES)
    assert fields.read == FIELDS_READ
    assert not fields.listed
    assert found == rc.check_limits(limits, "Acme", stored, CITIES)


# --------------------------------------------------------------------------------------
# Properties
# --------------------------------------------------------------------------------------

COUNTRIES = st.sampled_from([None, "India", "Germany", "Atlantis"])
TOWNS = st.sampled_from([None, "Pune", "Bombay", "Mumbai", "Chennai", "Berlin", "Nowhereville"])
PLACES = st.lists(
    st.tuples(COUNTRIES, TOWNS).filter(any).map(lambda p: place(*p)), min_size=1, max_size=3
)
BOUND = st.none() | st.integers(0, 200).map(lambda n: n / 10)
ALTERNATIVE = st.tuples(BOUND, BOUND, st.sampled_from([None, "with a degree"])).filter(
    lambda a: a[0] is None or a[1] is None or a[0] <= a[1]
)
EXPERIENCE = st.builds(
    lambda options, scope: years(*options, scope=scope),
    st.lists(ALTERNATIVE, min_size=1, max_size=4),
    st.sampled_from(["overall", "skill"]),
)
AMOUNT = st.none() | st.integers(0, 60).map(lambda n: float(n * LAKH))
PAY = st.builds(
    lambda low, high, currency, period: {
        "min": low, "max": high, "currency": currency, "period": period
    },
    AMOUNT, AMOUNT, st.sampled_from(["INR", "INR", "USD"]),
    st.sampled_from(["year", "month", "hour"]),
).filter(
    lambda p: (p["min"], p["max"]) != (None, None)
    and (p["min"] is None or p["max"] is None or p["min"] <= p["max"])
)  # fmt: skip
VALUES = {
    "location": PLACES,
    "work_mode": st.sampled_from(["onsite", "hybrid", "remote"]),
    "experience_years": EXPERIENCE,
    "pay": PAY,
    "employment_type": st.sampled_from(["full_time", "internship", "contract", "part_time"]),
    "role_family": st.sampled_from(["software", "data_ml", "product", "gtm", "other"]),
}
POSTINGS = st.fixed_dictionaries({}, optional=VALUES)
PEOPLE = st.fixed_dictionaries(
    {},
    optional={
        "home_city": st.sampled_from(["Pune", "Bangalore", "Smallville"]),
        "cities_ok": st.lists(st.sampled_from(["Pune", "Mumbai", "Berlin"]), max_size=2),
        "relocation": st.booleans(),
        "work_modes_ok": st.lists(st.sampled_from(["onsite", "hybrid", "remote"]), min_size=1),
        "years_experience": st.integers(0, 200).map(lambda n: n / 10),
        "pay_floor_lpa": st.integers(1, 60).map(float),
        "employment_types_ok": st.lists(st.sampled_from(["full_time", "contract"]), min_size=1),
        "role_families": st.lists(st.sampled_from(["software", "gtm"]), min_size=1),
        "excluded_companies": st.lists(st.sampled_from(["Acme", "Paytm"]), min_size=1),
    },
)
FIELD_OF = {
    "location": "location",
    "work_mode": "work_mode",
    "experience": "experience_years",
    "pay": "pay",
    "employment_type": "employment_type",
    "role_family": "role_family",
}
PREFS_OF = {
    "location": {"home_city", "cities_ok"},
    "work_mode": {"work_modes_ok"},
    "pay": {"pay_floor_lpa"},
    "employment_type": {"employment_types_ok"},
    "role_family": {"role_families"},
}


@given(PEOPLE, POSTINGS, st.sampled_from(["not_stated", "ambiguous", "absent"]))
def test_unknown_never_becomes_pass(prefs: Any, values: Any, how: str) -> None:
    """Hiding a field gives `unknown` for its check, or `pass` when the person has no such wish."""
    state = person(**prefs)
    for check, name in FIELD_OF.items():
        fields = {n: merged(n, v) for n, v in values.items() if n != name}
        if how == "not_stated":
            fields[name] = merged(name, None, how)
        elif how == "ambiguous":
            fields[name] = merged(name, values.get(name), how)
        given_up = check != "experience" and not PREFS_OF[check] & set(prefs)
        found = rc.check_posting(state, "Acme", fields, CITIES)
        assert found.results[check] == ("pass" if given_up else "unknown")


@given(st.integers(0, 200).map(lambda n: n / 10), EXPERIENCE)
def test_nobody_within_a_year_of_an_open_alternative_fails(has: float, wanted: Any) -> None:
    result = checked(person(years_experience=has), experience_years=wanted)["experience"]
    if any((a["min"] or 0) - has <= 1.0 for a in wanted["alternatives"] if not a["condition"]):
        assert result != "fail"


@given(PEOPLE, POSTINGS)
def test_breaks_rule_is_any_fail(prefs: Any, values: Any) -> None:
    fields = {name: merged(name, value) for name, value in values.items()}
    outcome = rc.check_posting(person(**prefs), "Acme", fields, CITIES)
    assert tuple(outcome.results) == rc.CHECKS
    assert outcome.breaks_rule == ("fail" in outcome.results.values()) == bool(outcome.failed)
