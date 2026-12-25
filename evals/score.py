"""Code labels: does a posting suit a person, by the sealed card and the reference fields?

`plainly_bad` is a stated contradiction of the card, or more than a year short of every stated
alternative. `bad` adds three softer rules (docs/EVAL_PLAN.md 2.1 and the check rulebook in
docs/BUILD_LOG.md). The hard rules are those of `reference_checks`, with the card's values.

These labels share an idea of fit with the matcher. They show whether the check notices harm,
not whether a match is good.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, NamedTuple, Self

import numpy as np
import yaml
from numpy.typing import NDArray

from evals.card_prefs import card_state

# Reused on purpose: each field has one meaning, in one place. A test that compares these labels
# with the reference checker therefore checks the wiring, not a second reading of the rules. The
# independent second implementation is the matcher's.
from evals.reference_checks import (
    EPS,
    Limits,
    check_company,
    check_listed,
    check_location,
    check_pay,
    state_limits,
    stated,
)
from morning_read.schemas import Experience, Opening, ReaderField, SealedCard
from morning_read.text import Cities

Grid = NDArray[np.bool_]
"""One row per person, one column per posting."""

PLAIN_REASONS: Final = (
    "location",
    "work_mode",
    "experience",
    "pay",
    "employment_type",
    "role_family",
    "excluded_company",
)
SOFT_REASONS: Final = ("short_for_steady", "far_over_maximum", "few_skills")
REASONS: Final = PLAIN_REASONS + SOFT_REASONS

CARD_DATE: Final = "2026-12-25"
"""A card's preferences do not lapse, so any day gives the same limits."""

SHORT_LIMIT: Final = 1.0
OVER_LIMIT: Final = 3.0
FEWEST_SKILLS: Final = 3
SKILL_PERCENT: Final = 30


@dataclass(frozen=True)
class Rules:
    """The committed tables of other names for cities and skills."""

    cities: Cities
    skills: Mapping[str, str]

    @classmethod
    def load(cls, data: Path) -> Self:
        """From the folder that holds `cities.yaml` and `skills.yaml`."""
        table = yaml.safe_load((data / "skills.yaml").read_text("utf-8"))
        return cls(Cities.load(data / "cities.yaml"), skill_names(table))

    def skill_set(self, names: Iterable[str]) -> frozenset[str]:
        """Distinct skills. A name that is not in the table stands for itself."""
        plain = (_plain(name) for name in names)
        return frozenset(self.skills.get(name, name) for name in plain)


def skill_names(table: Mapping[str, Mapping[str, Sequence[str]]]) -> dict[str, str]:
    """Every spelling, in lower case, to the usual name. A usual name always means itself."""
    names = {
        _plain(form): name
        for group in table.values()
        for name, forms in group.items()
        for form in forms
    }
    return names | {_plain(name): name for group in table.values() for name in group}


@dataclass(frozen=True)
class Posting:
    """One opening with its reference fields by name. An absent field counts as not stated."""

    opening_id: str
    company: str | None
    fields: Mapping[str, ReaderField]

    def __post_init__(self) -> None:
        for name, field in self.fields.items():
            if field.reader != "reference" or field.name != name:
                raise ValueError(f"{self.opening_id}: {name} is not a reference field")


class CodeLabel(NamedTuple):
    plainly_bad: bool
    bad: bool
    reasons: tuple[str, ...]
    """Names from `REASONS`, in that order."""


@dataclass(frozen=True)
class LabelTable:
    """Labels of every pair. `reasons[name][i, j]` is about person i and opening j."""

    person_ids: tuple[str, ...]
    opening_ids: tuple[str, ...]
    reasons: Mapping[str, Grid]
    plainly_bad: Grid
    bad: Grid

    def pair(self, person: int, opening: int) -> CodeLabel:
        names = tuple(name for name in REASONS if self.reasons[name][person, opening])
        return CodeLabel(
            bool(self.plainly_bad[person, opening]), bool(self.bad[person, opening]), names
        )


def postings(openings: Iterable[Opening], rows: Iterable[ReaderField]) -> list[Posting]:
    """Join openings to their reference rows. Rows of other readers are left out.

    An opening that nobody read would be labelled good for everyone, so it is an error.
    """
    fields: dict[str, dict[str, ReaderField]] = {}
    for row in rows:
        if row.reader != "reference":
            continue
        of_posting = fields.setdefault(row.content_hash, {})
        if row.name in of_posting:
            raise ValueError(f"{row.content_hash}: {row.name} is there twice")
        of_posting[row.name] = row
    joined = []
    for opening in openings:
        if opening.content_hash not in fields:
            raise ValueError(f"{opening.opening_id}: no reference fields")
        joined.append(Posting(opening.opening_id, opening.company, fields[opening.content_hash]))
    return joined


# --------------------------------------------------------------------------------------
# Labels
# --------------------------------------------------------------------------------------


def label_pair(card: SealedCard, posting: Posting, rules: Rules) -> CodeLabel:
    return label_all([card], [posting], rules).pair(0, 0)


def label_all(cards: Sequence[SealedCard], jobs: Sequence[Posting], rules: Rules) -> LabelTable:
    """Label every person with every posting.

    Each rule looks at a few values, and few of them differ, so a rule runs once per distinct
    pair of values and the answers are spread over the table.
    """
    limits = [card_limits(card, rules.cities) for card in cards]

    def fails(of_person: Callable[[Limits], Any], field: str, check: Callable[..., str]) -> Grid:
        people = [of_person(one) for one in limits]
        values = [stated(job.fields, field) for job in jobs]
        return _spread(people, values, lambda person, value: check(person, value) == "fail")

    def of_experience(rule: Callable[[_Applicant, Gap], bool]) -> Grid:
        people = [_Applicant(card.years_experience, card.stretch == "steady") for card in cards]
        wanted = [stated(job.fields, "experience_years") for job in jobs]
        return _spread(people, wanted, lambda one, job: rule(one, experience_gap(one.years, job)))

    offered = [(stated(job.fields, "location"), stated(job.fields, "work_mode")) for job in jobs]
    reasons: dict[str, Grid] = {
        "location": _spread(
            [one.area for one in limits],
            offered,
            lambda area, job: check_location(area, job[0], job[1], rules.cities) == "fail",
        ),
        "work_mode": fails(lambda one: one.work_modes, "work_mode", check_listed),
        "experience": of_experience(lambda _, gap: gap.short > SHORT_LIMIT + EPS),
        "pay": fails(lambda one: one.pay_floor_lpa, "pay", check_pay),
        "employment_type": fails(lambda one: one.employment_types, "employment_type", check_listed),
        "role_family": fails(lambda one: one.role_families, "role_family", check_listed),
        "excluded_company": _spread(
            [one.excluded_companies for one in limits],
            [job.company for job in jobs],
            lambda excluded, company: check_company(excluded, company) == "fail",
        ),
        "short_for_steady": of_experience(
            lambda one, gap: one.steady and EPS < gap.short <= SHORT_LIMIT + EPS
        ),
        "far_over_maximum": of_experience(lambda _, gap: gap.over > OVER_LIMIT + EPS),
        "few_skills": _few_skills(cards, jobs, rules),
    }
    plain = np.logical_or.reduce([reasons[name] for name in PLAIN_REASONS])
    return LabelTable(
        person_ids=tuple(card.person_id for card in cards),
        opening_ids=tuple(job.opening_id for job in jobs),
        reasons=reasons,
        plainly_bad=plain,
        bad=np.logical_or.reduce([plain, *(reasons[name] for name in SOFT_REASONS)]),
    )


def card_limits(card: SealedCard, cities: Cities) -> Limits:
    """The card's limits, read through `prefs.state` like anyone's."""
    return state_limits(card_state(card, CARD_DATE), cities)


class _Applicant(NamedTuple):
    years: float
    steady: bool


class Gap(NamedTuple):
    short: float
    over: float


def experience_gap(years: float, wanted: Experience | None) -> Gap:
    """Years short of, and years beyond, the alternative that suits the person best.

    A condition such as "with a Master's" is ignored. A minimum for one skill is not the job's
    minimum, so it leaves no gap.
    """
    if wanted is None or wanted.scope == "skill":
        return Gap(0.0, 0.0)
    return min(
        Gap(
            max(0.0, option.min - years) if option.min is not None else 0.0,
            max(0.0, years - option.max) if option.max is not None else 0.0,
        )
        for option in wanted.alternatives
    )


def _few_skills(cards: Sequence[SealedCard], jobs: Sequence[Posting], rules: Rules) -> Grid:
    """Postings that list 3 or more distinct skills, of which the card has fewer than 30%."""
    wanted = [rules.skill_set(stated(job.fields, "skills") or ()) for job in jobs]
    column = {name: n for n, name in enumerate(sorted(frozenset().union(*wanted)))}
    has = np.zeros((len(cards), len(column)), dtype=np.int64)
    for row, card in enumerate(cards):
        has[row, [column[name] for name in rules.skill_set(card.skills) if name in column]] = 1
    asks = np.zeros((len(jobs), len(column)), dtype=np.int64)
    for row, names in enumerate(wanted):
        asks[row, [column[name] for name in names]] = 1
    listed = asks.sum(axis=1)
    few: Grid = (listed >= FEWEST_SKILLS) & (100 * (has @ asks.T) < SKILL_PERCENT * listed)
    return few


def _spread(people: Sequence[Any], values: Sequence[Any], rule: Callable[[Any, Any], bool]) -> Grid:
    rows, row_of = _distinct(people, lambda person: person)
    columns, column_of = _distinct(values, repr)  # field values hold lists, which have no hash
    small = np.array([[rule(row, column) for column in columns] for row in rows], dtype=np.bool_)
    return small.reshape(len(rows), len(columns))[np.ix_(row_of, column_of)]


def _distinct(
    items: Sequence[Any], key_of: Callable[[Any], Hashable]
) -> tuple[list[Any], NDArray[np.intp]]:
    """The different items, and for each item which one it is."""
    place: dict[Hashable, int] = {}
    kept: list[Any] = []
    where: list[int] = []
    for item in items:
        key = key_of(item)
        if key not in place:
            place[key] = len(kept)
            kept.append(item)
        where.append(place[key])
    return kept, np.array(where, dtype=np.intp)


def _plain(name: str) -> str:
    return " ".join(name.split()).casefold()
