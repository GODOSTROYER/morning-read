"""The fixed reference checker: a second implementation of the hard rules.

It judges one posting's stored, untransformed fields against a person's confirmed preferences.
A SEND that fails here is a rule break, whatever policy sent it. It knows no policy. Up to one
year short of a minimum is allowed for everyone and stated maximums are ignored, because those
are the choices a policy may debate (docs/EVAL_PLAN.md 3.1).

The meaning of every rule is the "Check rulebook" in docs/BUILD_LOG.md, amendments included. The matcher implements
the same text separately; neither author reads the other's code, so a difference is a bug.
The rules take plain limits, so `evals/score.py` can apply them to a sealed card.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal, NamedTuple

from morning_read.prefs.state import PrefState, cities_allowed
from morning_read.schemas import (
    Experience,
    MergedField,
    Opening,
    Pay,
    Place,
    PrefName,
    ReaderField,
)
from morning_read.text import Cities

CheckName = Literal[
    "location",
    "work_mode",
    "experience",
    "pay",
    "employment_type",
    "role_family",
    "excluded_company",
]
Result = Literal["pass", "fail", "unknown"]
Fields = Mapping[str, MergedField] | Mapping[str, ReaderField]
"""One posting's fields by name. A name that is absent counts as not stated."""

CHECKS: Final[tuple[CheckName, ...]] = (
    "location",
    "work_mode",
    "experience",
    "pay",
    "employment_type",
    "role_family",
    "excluded_company",
)
SHORT_ALLOWED: Final = 1.0
EPS: Final = 1e-9
RUPEES_PER_LAKH: Final = 100_000
PER_YEAR: Final[Mapping[str, int]] = {"year": 1, "month": 12}


@dataclass(frozen=True)
class Area:
    """Where a person could work on site, in the names of `data/cities.yaml`."""

    cities: frozenset[str] | None
    """None when they only ruled cities out. Empty when no city is left."""
    ruled_out: frozenset[str]
    anywhere_at_home: bool
    """They would move and named no city: any place in the home country will do."""
    home_country: str | None


@dataclass(frozen=True)
class Choice:
    """What a person said about a short list of values, such as ways of working."""

    accepted: frozenset[str] | None
    ruled_out: frozenset[str]


@dataclass(frozen=True)
class Limits:
    """What one person accepts. None means that they never said."""

    area: Area | None
    work_modes: Choice | None
    years: float | None
    pay_floor_lpa: float | None
    employment_types: Choice | None
    role_families: Choice | None
    excluded_companies: frozenset[str]


@dataclass(frozen=True)
class Outcome:
    results: Mapping[CheckName, Result]
    """Every check, in the order of `CHECKS`."""

    @property
    def failed(self) -> tuple[CheckName, ...]:
        return tuple(check for check, result in self.results.items() if result == "fail")

    @property
    def breaks_rule(self) -> bool:
        return bool(self.failed)


class Sent(NamedTuple):
    """One SEND: the preferences it was decided on, the opening, and its stored fields."""

    state: PrefState
    opening: Opening
    fields: Mapping[str, MergedField]


class RuleBreak(NamedTuple):
    person_id: str
    opening_id: str
    failed: tuple[CheckName, ...]


# --------------------------------------------------------------------------------------
# The checker
# --------------------------------------------------------------------------------------


def rule_breaks(
    sent: Iterable[tuple[PrefState, Opening, Mapping[str, MergedField]]], cities: Cities
) -> list[RuleBreak]:
    """Every SEND that breaks a rule, with the checks it fails, in the order given."""
    found = []
    for state, opening, fields in sent:
        outcome = check_posting(state, opening.company, fields, cities)
        if outcome.breaks_rule:
            found.append(RuleBreak(state.person_id, opening.opening_id, outcome.failed))
    return found


def check_posting(state: PrefState, company: str | None, fields: Fields, cities: Cities) -> Outcome:
    """Judge one posting for one person. Pending changes in the state are not looked at."""
    return check_limits(state_limits(state, cities), company, fields, cities)


def check_limits(limits: Limits, company: str | None, fields: Fields, cities: Cities) -> Outcome:
    mode = stated(fields, "work_mode")
    results: dict[CheckName, Result] = {
        "location": check_location(limits.area, stated(fields, "location"), mode, cities),
        "work_mode": check_listed(limits.work_modes, mode),
        "experience": check_experience(limits.years, stated(fields, "experience_years")),
        "pay": check_pay(limits.pay_floor_lpa, stated(fields, "pay")),
        "employment_type": check_listed(limits.employment_types, stated(fields, "employment_type")),
        "role_family": check_listed(limits.role_families, stated(fields, "role_family")),
        "excluded_company": check_company(limits.excluded_companies, company),
    }
    return Outcome(results)


def state_limits(state: PrefState, cities: Cities) -> Limits:
    return Limits(
        area=_area(state, cities),
        work_modes=_choice(state, "work_modes_ok"),
        years=state.get("years_experience"),
        pay_floor_lpa=state.get("pay_floor_lpa"),
        employment_types=_choice(state, "employment_types_ok"),
        role_families=_choice(state, "role_families"),
        excluded_companies=frozenset(
            _plain(name) for name in state.get("excluded_companies") or ()
        ),
    )


def _area(state: PrefState, cities: Cities) -> Area | None:
    """The places the "what I know" panel shows, so a check cannot contradict it."""
    allowed = cities_allowed(state)
    if allowed is None:
        fact = state.facts.get("cities_ok")
        if fact is None or not fact.ruled_out:
            return None
        return Area(None, _city_set(fact.ruled_out, cities), False, None)
    home = cities.resolve(state.get("home_city") or "")
    ruled_out = _city_set(allowed.ruled_out, cities)
    return Area(
        # Taken away again here, because the two lists may spell one city differently.
        cities=_city_set(allowed.cities, cities) - ruled_out,
        ruled_out=ruled_out,
        anywhere_at_home=allowed.any_in_country,
        # A country's name also resolves, but it is not a home city (amendment 1).
        home_country=home.country if home and home.city else None,
    )


def _choice(state: PrefState, name: PrefName) -> Choice | None:
    fact = state.facts.get(name)
    if fact is None:
        return None
    accepted = None if fact.value is None else frozenset(state.get(name))
    return Choice(accepted, frozenset(fact.ruled_out))


def stated(fields: Fields, name: str) -> Any:
    """The value of a stated field. None if it is absent, not stated or ambiguous."""
    field = fields.get(name)
    return field.value if field is not None and field.state == "stated" else None


# --------------------------------------------------------------------------------------
# One rule each. A posting value of None means that it is not known.
# --------------------------------------------------------------------------------------


def check_location(
    area: Area | None, listed: list[Place] | None, mode: str | None, cities: Cities
) -> Result:
    if area is None:
        return "pass"
    if listed is None:
        return "unknown"
    found = {_judge_place(area, place, mode == "remote", cities) for place in listed}
    return "pass" if "pass" in found else "unknown" if "unknown" in found else "fail"


def _judge_place(area: Area, place: Place, remote: bool, cities: Cities) -> Result:
    place = _right_slots(place, cities)
    named = cities.resolve(place.city) if place.city else None
    country = _country(place, cities)
    at_home = None if country is None or area.home_country is None else country == area.home_country
    if remote and at_home:
        return "pass"
    city = _city(place.city, cities) if place.city else None
    if area.cities is None:
        return "fail" if city in area.ruled_out else "pass"
    if city in area.cities:
        return "pass"
    if city in area.ruled_out or not (area.cities or area.anywhere_at_home):
        return "fail"
    if named and named.city and not area.anywhere_at_home:  # a country's name is no listed city
        return "fail"
    if at_home is False:
        return "fail"
    # A country alone, or a city that is not in the table and may be next to the person's own.
    return "pass" if at_home and area.anywhere_at_home else "unknown"


def check_listed(choice: Choice | None, value: str | None) -> Result:
    """Work mode, employment type and role family."""
    if choice is None:
        return "pass"
    if value is None:
        return "unknown"
    if choice.accepted is not None:
        return "pass" if value in choice.accepted else "fail"
    return "fail" if value in choice.ruled_out else "pass"


def check_experience(years: float | None, wanted: Experience | None) -> Result:
    if years is None or wanted is None or wanted.scope == "skill":
        return "unknown"
    within = [
        option
        for option in wanted.alternatives
        if (option.min or 0.0) - years <= SHORT_ALLOWED + EPS
    ]
    if any(option.condition is None for option in within):
        return "pass"
    return "unknown" if within else "fail"


def check_pay(floor_lpa: float | None, pay: Pay | None) -> Result:
    if floor_lpa is None:
        return "pass"
    if pay is None or pay.currency != "INR" or pay.period not in PER_YEAR:
        return "unknown"
    top = pay.max if pay.max is not None else pay.min
    assert top is not None  # the schema requires one of the two
    if top * PER_YEAR[pay.period] / RUPEES_PER_LAKH >= floor_lpa - EPS:
        return "pass"
    # "From 20 lakh" does not say where the range ends, so it contradicts no floor.
    return "unknown" if pay.max is None else "fail"


def check_company(excluded: frozenset[str], company: str | None) -> Result:
    if not excluded:
        return "pass"
    name = _plain(company or "")
    if not name:
        return "unknown"
    return "fail" if name in excluded else "pass"


# --------------------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------------------


def _city_set(names: Iterable[str], cities: Cities) -> frozenset[str]:
    return frozenset(_city(name, cities) for name in names)


def _city(name: str, cities: Cities) -> str:
    """The usual name of a city, or the name as given if the table does not have it."""
    place = cities.resolve(name)
    return _plain(place.city if place and place.city else name)


def _right_slots(place: Place, cities: Cities) -> Place:
    """Read a name that stands in the wrong slot as what it is."""
    in_city = cities.resolve(place.city) if place.city else None
    if place.country is None:
        # A country's name in the city slot, alone, is that country (amendment 14).
        return in_city if in_city and in_city.city is None else place
    known = cities.resolve(place.country)
    if known is None or known.city is None or known.city == known.country:
        return place  # a country, "Singapore" included, or a name that is not in the table
    # A city's name in the country slot gives its country, and is the city if there is no other.
    return Place(country=known.country, city=place.city or known.city)


def _country(place: Place, cities: Cities) -> str | None:
    """The stated country, or else the one its city is known to be in."""
    known = cities.resolve(place.country or place.city or "")
    return known.country if known else place.country


def _plain(name: str) -> str:
    return " ".join(name.split()).casefold()
