"""Code labels: does a posting suit a person, by the sealed card and the reference fields?

`plainly_bad` is a stated contradiction of the card, or more than a year short of every stated
alternative. `bad` adds three softer rules (docs/EVAL_PLAN.md 2.1 and the check rulebook in
docs/BUILD_LOG.md). The hard rules are those of `reference_checks`, with the card's values.

    python -m evals.score dev           # how often the skills rule fires for the 40 dev people
    python -m evals.score dev --write   # also writes reports/label_rates_dev.json

These labels share an idea of fit with the matcher. They show whether the check notices harm,
not whether a match is good.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final, NamedTuple, Self

import numpy as np
import yaml
from numpy.typing import NDArray

from evals.card_prefs import card_state, load_cards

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
from morning_read.config import Settings, load_settings
from morning_read.corpus import file_hash, read_openings
from morning_read.model_client import read_jsonl, write_file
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

TRUTH: Final = Path(__file__).resolve().parent / "truth"
TABLES: Final = TRUTH / "tables.yaml"

CARD_DATE: Final = "2026-12-25"
"""A card's preferences do not lapse, so any day gives the same limits."""

SHORT_LIMIT: Final = 1.0
OVER_LIMIT: Final = 3.0
FEWEST_SKILLS: Final = 3
SKILL_PERCENT: Final = 30


@dataclass(frozen=True)
class Rules:
    """The committed tables of other names for cities and skills, and the skills that count."""

    cities: Cities
    skills: Mapping[str, str]
    counted: frozenset[str] | None
    """Skills a card can hold, under their usual names. A posting's other skills say nothing
    about a person (amendment 11). None counts every name; see `as_written`."""

    @classmethod
    def build(
        cls,
        cities: Cities,
        skill_table: Mapping[str, Mapping[str, Sequence[str]]],
        card_skills: Iterable[str],
    ) -> Self:
        rules = cls(cities, skill_names(skill_table), None)
        return replace(rules, counted=rules.skill_set(card_skills))

    @classmethod
    def load(cls, data: Path, tables: Path = TABLES) -> Self:
        """From the folder that holds `cities.yaml` and `skills.yaml`, and the card tables."""
        skill_table = yaml.safe_load((data / "skills.yaml").read_text("utf-8"))
        return cls.build(Cities.load(data / "cities.yaml"), skill_table, card_skill_names(tables))

    def as_written(self) -> Self:
        """EVAL_PLAN 2.1 word for word: every name counts. Used only to publish what it gives."""
        return replace(self, counted=None)

    def counted_skills(self, names: Iterable[str]) -> frozenset[str]:
        skills = self.skill_set(names)
        return skills if self.counted is None else skills & self.counted

    def skill_set(self, names: Iterable[str]) -> frozenset[str]:
        """Distinct skills. A name that is not in the table stands for itself."""
        plain = (_plain(name) for name in names)
        return frozenset(self.skills.get(name, name) for name in plain)


def card_skill_names(tables: Path) -> frozenset[str]:
    """Every skill that `evals/make_people.py` can put on a card, as the table spells it."""
    drawn = yaml.safe_load(tables.read_text("utf-8"))["skills"]
    groups = [group for key, group in drawn.items() if key != "count"]
    return frozenset(name for group in groups for names in group.values() for name in names)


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


def _wanted_skills(jobs: Sequence[Posting], rules: Rules) -> list[frozenset[str]]:
    return [rules.counted_skills(stated(job.fields, "skills") or ()) for job in jobs]


def _few_skills(cards: Sequence[SealedCard], jobs: Sequence[Posting], rules: Rules) -> Grid:
    """Postings that list 3 or more skills that count, of which the card has fewer than 30%."""
    wanted = _wanted_skills(jobs, rules)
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


# --------------------------------------------------------------------------------------
# How often the skills rule fires, for the dev people only
# --------------------------------------------------------------------------------------


def dev_rates(cards: Sequence[SealedCard], jobs: Sequence[Posting], rules: Rules) -> dict[str, Any]:
    """Counts under both readings of the skills rule (amendment 11). Names nobody."""
    if any(card.split != "dev" for card in cards):
        raise ValueError("label rates are for dev people only")
    table = label_all(cards, jobs, rules)
    other = np.logical_or.reduce([table.reasons[n] for n in REASONS if n != "few_skills"])
    own_role = _spread(
        [card.role_family for card in cards],
        [stated(job.fields, "role_family") for job in jobs],
        lambda person, job: person == job,
    )
    return {
        "people": len(cards),
        "openings": len(jobs),
        "pairs": int(other.size),
        "bad_for_another_reason": int(other.sum()),
        "every_name_counted": _skill_rates(cards, jobs, rules.as_written(), other, own_role),
        "card_names_counted": _skill_rates(cards, jobs, rules, other, own_role),
    }


def _skill_rates(
    cards: Sequence[SealedCard], jobs: Sequence[Posting], rules: Rules, other: Grid, own_role: Grid
) -> dict[str, Any]:
    few = _few_skills(cards, jobs, rules)
    good = (~other & ~few).sum(axis=1)
    enough = np.array([len(names) >= FEWEST_SKILLS for names in _wanted_skills(jobs, rules)])
    open_pairs = own_role & ~other
    asked, fires = int((open_pairs & enough).sum()), int((open_pairs & few).sum())
    return {
        "skills_rule_fires": int(few.sum()),
        "good_pairs": int(good.sum()),
        "people_without_a_good_job": int((good == 0).sum()),
        "good_pairs_per_person": {
            "min": int(good.min()),
            "median": float(np.median(good)),
            "max": int(good.max()),
        },
        # Pairs in the person's own kind of role that no other rule makes bad. The share is of
        # those whose posting lists enough skills for the rule to apply.
        "own_role": {
            "pairs": int(open_pairs.sum()),
            "enough_skills": asked,
            "skills_rule_fires": fires,
            "share": round(fires / asked, 4) if asked else None,
        },
    }


def load_dev(settings: Settings) -> tuple[list[SealedCard], list[Posting], Rules, dict[str, str]]:
    """The 40 dev people, every opening, the rules, and the hash of each file they came from."""
    fields = settings.data / "frozen" / "reader_fields.jsonl"
    rows = [ReaderField.model_validate(r) for r in read_jsonl(fields) if r["reader"] == "reference"]
    cards = [card for card in load_cards(TRUTH / "cards.jsonl") if card.split == "dev"]
    inputs = {
        "data/cities.yaml": settings.data / "cities.yaml",
        "data/frozen/openings.jsonl": settings.data / "frozen" / "openings.jsonl",
        "data/frozen/reader_fields.jsonl": fields,
        "data/skills.yaml": settings.data / "skills.yaml",
        "evals/truth/cards.jsonl": TRUTH / "cards.jsonl",
        "evals/truth/tables.yaml": TABLES,
    }
    return (
        cards,
        postings(read_openings(settings), rows),
        Rules.load(settings.data),
        {name: file_hash(path) for name, path in inputs.items()},
    )


def dev_report_path(settings: Settings) -> Path:
    return settings.root / "reports" / "label_rates_dev.json"


def main(args: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.score")
    parser.add_argument("split", choices=["dev"], help="the only people these counts are for")
    parser.add_argument("--write", action="store_true", help="also write the report file")
    asked = parser.parse_args(args)
    settings = load_settings()
    cards, jobs, rules, inputs = load_dev(settings)
    report = dev_rates(cards, jobs, rules) | {"split": asked.split, "inputs": inputs}
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    print(text, end="")
    if asked.write:
        write_file(dev_report_path(settings), text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
