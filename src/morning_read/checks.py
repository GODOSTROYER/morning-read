"""Three-state checks of one policy: `pass`, `fail` or `unknown`. `unknown` is never `pass`.

The meaning of every check is the check rulebook in docs/BUILD_LOG.md under M6, with its
amendments. Each check is split in three: what it reads of the person (`_person_key`), what it
reads of the posting (`_posting_key`) and one judge that compares the two. A single check and a table over a whole
panel use the same judge; the table judges each distinct pair of keys once.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol, cast, get_args

import numpy as np
import numpy.typing as npt

from morning_read.prefs.state import PrefState, cities_allowed
from morning_read.schemas import (
    CheckName,
    CheckResult,
    Experience,
    ExperienceRule,
    FieldName,
    Pay,
    Place,
    Policy,
    PrefEvent,
    PrefName,
)

Codes = npt.NDArray[np.int8]
PASS: Final = 0
FAIL: Final = 1
UNKNOWN: Final = 2
DEPENDS: Final = 3
"""Fails under one reading of an unconfirmed change and not under another. Stored as `unknown`,
and always held."""

CHECKS: Final[tuple[CheckName, ...]] = get_args(CheckName)
FIELD_OF: Final[Mapping[CheckName, FieldName]] = {
    "experience": "experience_years",
    "pay": "pay",
    "work_mode": "work_mode",
    "employment_type": "employment_type",
    "location": "location",
    "role_family": "role_family",
}
"""The posting field behind each check. `excluded_company` reads the opening itself."""
PREFS_OF: Final[Mapping[CheckName, tuple[PrefName, ...]]] = {
    "experience": ("years_experience",),
    "pay": ("pay_floor_lpa",),
    "work_mode": ("work_modes_ok",),
    "employment_type": ("employment_types_ok",),
    "location": ("home_city", "cities_ok", "relocation"),
    "role_family": ("role_families",),
    "excluded_company": ("excluded_companies",),
}
TOLERANCE: Final = 1e-9
RUPEES_PER_LAKH: Final = 100_000.0

Resolve = Callable[[str], Place | None]
"""A place name to its usual name and country, `text.Cities.resolve`. None if not listed."""


class Field(Protocol):
    """A merged field, or what the rules reader found in a pasted text."""

    @property
    def value(self) -> Any: ...
    @property
    def state(self) -> str: ...


@dataclass(frozen=True, eq=False)
class Posting:
    content_hash: str
    company: str
    fields: Mapping[FieldName, Field] | Mapping[str, Field]

    def stated(self, name: FieldName) -> Any:
        """The value if the posting states it, else None."""
        field = self.fields.get(name)
        return field.value if field is not None and field.state == "stated" else None


# --------------------------------------------------------------------------------------
# What a check reads
# --------------------------------------------------------------------------------------


def _plain(name: str) -> str:
    return " ".join(name.split()).casefold()


def _city(name: str, resolve: Resolve) -> tuple[str, str | None]:
    """The usual name of a city and its country, or the name as given and None if not listed."""
    found = resolve(name)
    if found is None or found.city is None:
        return _plain(name), None
    return _plain(found.city), found.country


def _where(place: Place, resolve: Resolve) -> tuple[str | None, str | None, bool]:
    """(city, country, whether the city is in the table) under their usual names."""
    city, country, listed, named = None, place.country, False, place.city
    if country is not None:
        found = resolve(country)
        if found is not None and found.city is not None and not _is_country(country, found):
            # Amendment 15: a city in the country slot gives its country, and the city when the
            # posting names none.
            named = named if named is not None else found.city
        country = found.country if found is not None else country
    elif place.city is not None:
        # A country's name in the place of the city is that country and no city.
        found = resolve(place.city)
        if found is not None and found.city is None:
            return None, _plain(found.country or ""), False
    if named is not None:
        city, known = _city(named, resolve)
        listed, country = known is not None, country or known
    return city, None if country is None else _plain(country), listed


def _is_country(name: str, found: Place) -> bool:
    """Whether a name that resolves to a city is also the name of its country, as Singapore is."""
    return found.country is not None and _plain(name) == _plain(found.country)


def _posting_key(name: CheckName, posting: Posting, resolve: Resolve) -> Hashable:
    if name == "excluded_company":
        return _plain(posting.company)
    value = posting.stated(FIELD_OF[name])
    if value is None:
        return None
    if name == "location":
        remote = posting.stated("work_mode") == "remote"
        return remote, tuple(_where(place, resolve) for place in _places(value))
    if name == "experience":
        asked = Experience.model_validate(value) if isinstance(value, Mapping) else value
        alternatives = tuple((a.min, a.max, a.condition is not None) for a in asked.alternatives)
        return asked.scope, alternatives
    if name == "pay":
        return lakh_a_year(Pay.model_validate(value) if isinstance(value, Mapping) else value)
    return str(value)


def _places(value: Sequence[Any]) -> list[Place]:
    return [Place.model_validate(p) if isinstance(p, Mapping) else p for p in value]


def lakh_a_year(pay: Pay) -> tuple[float | None, bool]:
    """(the figure to compare in lakh rupees a year, whether it is the top of the range).

    The figure is None if the pay cannot be compared with a floor in rupees.
    """
    times = {"year": 1.0, "month": 12.0}.get(pay.period)
    amount = pay.max if pay.max is not None else pay.min
    if pay.currency != "INR" or times is None or amount is None:
        return None, False
    return amount * times / RUPEES_PER_LAKH, pay.max is not None


def _person_key(name: CheckName, prefs: PrefState, policy: Policy, resolve: Resolve) -> Hashable:
    """None when the person set no such limit."""
    if name == "location":
        fact = prefs.facts.get("cities_ok")
        ruled_out = frozenset(_city(c, resolve)[0] for c in (fact.ruled_out if fact else ()))
        allowed = cities_allowed(prefs)
        if allowed is None:
            return (None, ruled_out, False, None) if ruled_out else None
        _, country = _city(prefs.get("home_city") or "", resolve)
        accepted = frozenset(_city(city, resolve)[0] for city in allowed.cities) - ruled_out
        home = None if country is None else _plain(country)
        return accepted, ruled_out, allowed.any_in_country, home
    if name == "experience":
        years = prefs.get("years_experience")
        return None if years is None else (float(years), _short_tolerance(prefs, policy))
    fact = prefs.facts.get(PREFS_OF[name][0])
    if fact is None:
        return None
    if name == "pay":
        return None if fact.value is None else float(cast(float, fact.value))
    values = cast(Sequence[str], fact.value or ())
    if name == "excluded_company":
        return frozenset(map(_plain, values)) or None
    if fact.value is not None:  # an empty list accepts nothing
        return True, frozenset(values)
    return (False, frozenset(fact.ruled_out)) if fact.ruled_out else None


def _short_tolerance(prefs: PrefState, policy: Policy) -> float:
    rule = policy.checks.experience
    if rule.short_tolerance_who == "opted_in" and prefs.get("stretch_ok") is not True:
        return 0.0
    return rule.short_tolerance_years


# --------------------------------------------------------------------------------------
# The judge
# --------------------------------------------------------------------------------------


def _judge(name: CheckName, person: Any, posting: Any, rule: ExperienceRule) -> int:
    if name == "experience":
        if person is None or posting is None or posting[0] == "skill":
            return UNKNOWN
        years, tolerance = person
        return _judge_experience(years, tolerance, posting[1], rule)
    if person is None:
        return PASS
    if posting is None or posting == "":
        return UNKNOWN
    if name == "excluded_company":
        return FAIL if posting in person else PASS
    if name == "location":
        return _judge_location(*person, *posting)
    if name == "pay":
        figure, is_top = posting
        if figure is None:
            return UNKNOWN
        return PASS if figure >= person - TOLERANCE else FAIL if is_top else UNKNOWN
    accepts, values = person
    return PASS if (posting in values) == accepts else FAIL


def _judge_location(
    accepted: frozenset[str] | None,
    ruled_out: frozenset[str],
    any_at_home: bool,
    home_country: str | None,
    remote: bool,
    places: Sequence[tuple[str | None, str | None, bool]],
) -> int:
    if accepted is None:  # the person only said where not to
        return FAIL if all(city in ruled_out for city, _, _ in places) else PASS
    unresolved = False
    for city, country, listed in places:
        at_home = country is not None and country == home_country
        abroad = None not in (country, home_country) and country != home_country
        if at_home and (remote or (any_at_home and city not in ruled_out)):
            return PASS
        if city in accepted:
            return PASS
        # An unlisted place may be a suburb of the person's own city, so it settles nothing. Nor
        # does any city if the person would move within a home country that is not known.
        unplaced = any_at_home and home_country is None
        if (not listed or unplaced) and not abroad and city not in ruled_out:
            unresolved = True
    return UNKNOWN if unresolved and (accepted or any_at_home) else FAIL


def gap(years: float, low: float | None, high: float | None) -> tuple[float, float]:
    """(years short of the minimum, years over the maximum). A missing bound counts as 0."""
    short = 0.0 if low is None else max(0.0, low - years)
    over = 0.0 if high is None else max(0.0, years - high)
    return short, over


def _judge_experience(
    years: float,
    tolerance: float,
    alternatives: Sequence[tuple[float | None, float | None, bool]],
    rule: ExperienceRule,
) -> int:
    results = set()
    for low, high, conditional in alternatives:
        short, over = gap(years, low, high)
        within = short <= tolerance + TOLERANCE and (
            rule.over_rule == "ignore" or over <= rule.over_tolerance_years + TOLERANCE
        )
        results.add(FAIL if not within else UNKNOWN if conditional else PASS)
    return PASS if PASS in results else UNKNOWN if UNKNOWN in results else FAIL


# --------------------------------------------------------------------------------------
# One pair, and a whole panel
# --------------------------------------------------------------------------------------


def evaluate(
    policy: Policy, posting: Posting, prefs: PrefState, resolve: Resolve
) -> dict[CheckName, CheckResult]:
    """Every check for one person and one posting, with what it was decided on."""
    names = {PASS: "pass", FAIL: "fail", UNKNOWN: "unknown"}
    found = {}
    for name in CHECKS:
        person = _person_key(name, prefs, policy, resolve)
        code = _judge(name, person, _posting_key(name, posting, resolve), policy.checks.experience)
        found[name] = CheckResult.model_validate(
            {"result": names[code], **references(name, posting, (prefs,), policy, resolve)}
        )
    return found


def references(
    name: CheckName,
    posting: Posting,
    readings: Sequence[PrefState],
    policy: Policy,
    resolve: Resolve,
    pending: Sequence[PrefEvent] = (),
) -> dict[str, str | None]:
    """What a check was decided on.

    `field_ref` is `{content_hash}/{field}`, and for a location that only the remote rule settles
    also the way of working, after a comma. `pref_ref` lists the preference events in force, then
    any unconfirmed change on which the result depends. `readings` and `pending` come from
    `prefs.state`, the state as it stands first.
    """
    if name == "excluded_company":
        field_ref: str | None = "opening/company"
    else:
        names = [FIELD_OF[name]]
        if name == "location" and _remote_decides(posting, readings, policy, resolve):
            names.append("work_mode")
        field_ref = ",".join(f"{posting.content_hash}/{n}" for n in names if n in posting.fields)
    facts = readings[0].facts
    events = [
        source.event_id
        for p in _prefs_read(name, policy)
        if p in facts
        for source in facts[p].sources
    ]
    events += [e.event_id for e in behind(name, posting, readings, policy, resolve, pending)]
    return {"field_ref": field_ref or None, "pref_ref": ",".join(events) or None}


def behind(
    name: CheckName,
    posting: Posting,
    readings: Sequence[PrefState],
    policy: Policy,
    resolve: Resolve,
    pending: Sequence[PrefEvent],
) -> tuple[PrefEvent, ...]:
    """The unconfirmed changes, oldest first, that would alter the result of one check.

    `prefs.state.readings` gives the state as it stands, then each change taken alone, then the
    combinations.
    """
    if not pending:
        return ()
    read, rule = _posting_key(name, posting, resolve), policy.checks.experience
    codes = [_judge(name, _person_key(name, s, policy, resolve), read, rule) for s in readings]
    alone = [e for e, code in zip(pending, codes[1:], strict=False) if code != codes[0]]
    if not alone and len(set(codes)) > 1:  # only together do they alter it
        alone = [e for e in pending if e.field in _prefs_read(name, policy)]
    return tuple(alone)


def _prefs_read(name: CheckName, policy: Policy) -> tuple[PrefName, ...]:
    if name == "experience" and policy.checks.experience.short_tolerance_who == "opted_in":
        return (*PREFS_OF[name], "stretch_ok")
    return PREFS_OF[name]


def _remote_decides(
    posting: Posting, readings: Sequence[PrefState], policy: Policy, resolve: Resolve
) -> bool:
    """Whether the location would be judged otherwise if the job were not remote."""
    read = cast(tuple[bool, Any] | None, _posting_key("location", posting, resolve))
    if read is None or not read[0]:
        return False
    rule = policy.checks.experience
    people = [_person_key("location", state, policy, resolve) for state in readings]
    return any(
        _judge("location", p, read, rule) != _judge("location", p, (False, read[1]), rule)
        for p in people
    )


def tables(
    policy: Policy,
    people: Sequence[PrefState],
    postings: Sequence[Posting],
    resolve: Resolve,
    memo: MutableMapping[Hashable, Any] | None = None,
) -> dict[CheckName, Codes]:
    """`[people, postings]` codes for each check.

    `memo` keeps finished tables between policies that ask the same question.
    """
    rule = policy.checks.experience
    found: dict[CheckName, Codes] = {}
    for name in CHECKS:
        row_keys = tuple(_person_key(name, prefs, policy, resolve) for prefs in people)
        # Postings compare by identity, so changed fields never meet the keys of the old ones.
        read = ("postings", name, resolve, tuple(postings))
        column_keys = None if memo is None else memo.get(read)
        if column_keys is None:
            column_keys = tuple(_posting_key(name, posting, resolve) for posting in postings)
            if memo is not None:
                memo[read] = column_keys
        limits = (rule.over_rule, rule.over_tolerance_years) if name == "experience" else None
        key = ("check", name, limits, row_keys, column_keys)
        table = None if memo is None else memo.get(key)
        if table is None:
            rows, row_of = _distinct(row_keys)
            columns, column_of = _distinct(column_keys)
            small = np.array(
                [[_judge(name, row, column, rule) for column in columns] for row in rows],
                dtype=np.int8,
            ).reshape(len(rows), len(columns))
            table = small[row_of][:, column_of]
            if memo is not None:
                memo[key] = table
        found[name] = table
    return found


def _distinct(keys: Sequence[Hashable]) -> tuple[list[Hashable], npt.NDArray[np.int64]]:
    order: dict[Hashable, int] = {}
    where = np.array([order.setdefault(key, len(order)) for key in keys], dtype=np.int64)
    return list(order), where


def both_ways_codes(codes: Codes, ways: Sequence[int]) -> Codes:
    """Join the rows of each person's readings of an unconfirmed change.

    A check that fails under every reading fails, and one that fails under some is `DEPENDS`: the
    job may be sent only if all readings allow it. Without a fail, one `unknown` makes the check
    `unknown`, which the policy flags or holds like any other.

    `ways` says how many consecutive rows belong together.
    """
    if all(count == 1 for count in ways):
        return codes
    starts = np.cumsum([0, *ways[:-1]])
    fails = np.add.reduceat((codes == FAIL).astype(np.int64), starts, axis=0)
    every = fails == np.array(ways)[:, None]
    highest = np.maximum.reduceat(codes, starts, axis=0)  # UNKNOWN is above PASS and FAIL
    joined = np.where(every, FAIL, np.where(fails > 0, DEPENDS, highest))
    return np.asarray(joined, dtype=np.int8)
