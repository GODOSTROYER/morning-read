"""Pairs of a person and a posting whose answer is known before a word is written.

    python -m evals.planted            # writes work/items/write_planted.jsonl

Sixteen invented people get ten postings each (docs/EVAL_PLAN.md section 2.3): 60 clearly good
pairs, 60 clearly bad ones and 40 close calls. Code draws each person and each posting as plain
facts, and the answer follows from how those facts were drawn. A writer then turns the facts into
text. The writer of a posting is not shown the person, so the text cannot give the answer away.

No model is called here. The same seed gives the same briefs.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import product
from random import Random
from typing import Any, Final

import yaml

from evals.make_people import load_companies, load_tables, pick, stream
from evals.people_items import experience_words, pay_words, rupees
from morning_read.config import SEED, Settings, load_settings
from morning_read.model_client import canonical_json, hash_text
from morning_read.packs import WorkItem, write_items

CHAT_GROUP, POSTING_GROUP = 1, 2

CLEAR_BAD: Final[Mapping[str, int]] = {
    "location": 9,
    "work_mode": 9,
    "pay": 9,
    "experience": 9,
    "employment_type": 8,
    "role_family": 8,
    "excluded_company": 8,
}
CLOSE_GOOD: Final[Mapping[str, int]] = {
    "short_keen": 10,
    "preference_only": 4,
    "pay_range_reaches": 3,
    "pay_silent": 3,
}
CLOSE_BAD: Final[Mapping[str, int]] = {
    "short_steady": 10,
    "pay_just_below": 4,
    "too_junior": 3,
    "too_many_office_days": 3,
}
SHORTFALLS: Final = ("short_keen", "short_steady")

PLAN: Final = (
    # stretch, people, clear good, clear bad, close good, close bad
    ("steady", 4, 4, 4, 1, 1),
    ("steady", 4, 4, 3, 1, 2),
    ("stretch", 4, 4, 4, 1, 1),
    ("stretch", 4, 3, 4, 2, 1),
)
"""Ten postings a person. A shortfall is settled one way only by a person's appetite, so the
people who get two close goods are keen and those who get two close bads are not."""


@dataclass(frozen=True)
class Person:
    """An invented person, as facts. Every limit here is said out loud in the chat."""

    key: str
    name: str
    family: str
    band: str
    years: float
    skills: tuple[str, ...]
    home: str
    cities: tuple[str, ...]
    """Every city they would work in, home included."""
    modes: tuple[str, ...]
    prefers: str | None
    """A way of working they like best, although others are fine."""
    max_office_days: int | None
    pay_floor: float | None
    unstated_pay_ok: bool
    employment: tuple[str, ...]
    excluded: str | None
    stretch: str
    no_junior: bool


@dataclass(frozen=True)
class Posting:
    """One invented posting, as facts, with the answer for its person."""

    pair_id: str
    person: Person
    set: str
    answer: str
    kind: str
    why_known: str
    company: str
    family: str
    title: str
    city: str | None
    """None for a remote job, which names no city."""
    mode: str
    office_days: int
    employment: str
    years_min: int
    years_max: int | None
    pay: tuple[float, float] | None
    skills: tuple[str, ...]
    extra_skills: tuple[str, ...]


@dataclass(frozen=True)
class Design:
    people: tuple[Person, ...]
    postings: tuple[Posting, ...]
    """Sorted by pair id. The ids are given out at random, so they say nothing."""


def planted_tables(settings: Settings) -> dict[str, Any]:
    path = settings.root / "evals" / "planted_tables.yaml"
    tables: dict[str, Any] = yaml.safe_load(path.read_text("utf-8"))
    return {**tables, "truth": load_tables(settings), "real_companies": load_companies(settings)}


# --------------------------------------------------------------------------------------
# Who gets which kind of pair
# --------------------------------------------------------------------------------------


def _allowed(person: Person) -> dict[str, bool]:
    """Which kinds of pair this person's words can settle."""
    return {
        "location": person.modes != ("remote",),
        "work_mode": "onsite" not in person.modes,
        "pay": person.pay_floor is not None,
        "experience": person.band != "13+",
        "employment_type": person.employment == ("full_time",),
        "role_family": True,
        "excluded_company": person.excluded is not None,
        "short_keen": person.stretch == "stretch",
        "preference_only": person.prefers is not None,
        "pay_range_reaches": person.pay_floor is not None,
        "pay_silent": person.unstated_pay_ok,
        "short_steady": person.stretch == "steady",
        "pay_just_below": person.pay_floor is not None,
        "too_junior": person.no_junior,
        "too_many_office_days": person.max_office_days is not None,
    }


def _deal(
    people: Sequence[Person], wanted: Sequence[int], quota: Mapping[str, int], rng: Random
) -> list[list[str]] | None:
    """Give each person as many kinds as wanted and use every quota up, or None if stuck."""
    left = dict(quota)
    dealt: list[list[str]] = [[] for _ in people]
    options = [[kind for kind in quota if _allowed(person)[kind]] for person in people]
    order = list(range(len(people)))
    rng.shuffle(order)
    for n in sorted(order, key=lambda n: len(options[n])):
        for _ in range(wanted[n]):
            free = [
                kind
                for kind in options[n]
                if left[kind] and (kind in SHORTFALLS or kind not in dealt[n])
            ]
            if not free:
                return None
            kind = rng.choices(free, weights=[left[kind] ** 2 for kind in free])[0]
            left[kind] -= 1
            dealt[n].append(kind)
    return None if any(left.values()) else dealt


def _draw_people(rng: Random, tables: Mapping[str, Any], names: Sequence[str]) -> list[Person]:
    truth = tables["truth"]

    def shuffled(*parts: tuple[Any, int]) -> list[Any]:
        values = [value for value, count in parts for _ in range(count)]
        rng.shuffle(values)
        return values

    families = shuffled(("software", 7), ("data_ml", 3), ("product", 3), ("gtm", 3))
    bands = shuffled(("0-2", 4), ("3-6", 4), ("7-12", 4), ("13+", 4))
    modes = shuffled(
        (("hybrid", "onsite", "remote"), 4), (("hybrid", "remote"), 8), (("remote",), 4)
    )
    floors = shuffled((True, 12), (False, 4))
    excludes = shuffled((True, 12), (False, 4))
    only_full_time = shuffled((True, 12), (False, 4))
    stretch = [appetite for appetite, count, *_ in PLAN for _ in range(count)]
    limited = shuffled((True, 4), (False, 4))
    moves = shuffled((True, 6), (False, 6))
    silent = shuffled((True, 6), (False, 6))
    people = []
    for n in range(16):
        family, band, own = families[n], bands[n], modes[n]
        low, high = {"0-2": (1, 2), "3-6": (3, 6), "7-12": (7, 11), "13+": (13, 17)}[band]
        # Never a whole number: the next whole number is then 0.2 to 0.9 years away.
        years = rng.randint(low, high) + rng.randint(1, 8) / 10
        core, extra = truth["skills"][family]["core"], truth["skills"][family][band]
        skills = [*rng.sample(extra, 3)]
        skills += rng.sample([s for s in core if s not in skills], 5)
        home = rng.choice(tables["cities"])
        cities = {home}
        if own != ("remote",) and moves.pop():
            cities |= set(
                rng.sample([c for c in tables["cities"] if c != home], rng.choice([1, 2]))
            )
        floor = float(rng.choice(truth["pay_floor_lpa"][family][band])) if floors[n] else None
        people.append(
            Person(
                key=f"q{n + 1:02d}",
                name=names[n],
                family=family,
                band=band,
                years=years,
                skills=tuple(sorted(skills)),
                home=home,
                cities=tuple(sorted(cities)),
                modes=own,
                prefers="hybrid" if "onsite" in own else None,
                max_office_days=2 if own == ("hybrid", "remote") and limited.pop() else None,
                pay_floor=floor,
                unstated_pay_ok=floor is not None and silent.pop(),
                employment=("full_time",) if only_full_time[n] else ("contract", "full_time"),
                excluded="" if excludes[n] else None,  # named in `design`
                stretch=stretch[n],
                no_junior=band in ("7-12", "13+"),
            )
        )
    return people


# --------------------------------------------------------------------------------------
# One posting
# --------------------------------------------------------------------------------------


def _step(lakh: float) -> float:
    return 0.5 if lakh < 10 else 1.0


def _up(lakh: float) -> float:
    return math.ceil(lakh / _step(lakh) - 1e-9) * _step(lakh)


def _down(lakh: float) -> float:
    return math.floor(lakh / _step(lakh) + 1e-9) * _step(lakh)


class _Draft:
    """The facts of a posting that suits a person with room to spare. `kinds` then changes one."""

    def __init__(self, person: Person, rng: Random, tables: Mapping[str, Any]) -> None:
        self.person, self.rng, self.tables = person, rng, tables
        self.family = person.family
        self.mode = (
            "remote" if person.modes == ("remote",) else rng.choice(["hybrid", "hybrid", "remote"])
        )
        self.office_days = rng.choice([1, 2] if person.max_office_days else [2, 3])
        self.city: str = rng.choice(person.cities)
        self.employment = "full_time"
        self.company: str | None = None
        self.junior = False
        self.years: tuple[int, int | None]
        whole = int(person.years)
        lowest = max(0, whole - rng.choice([1, 2] if person.no_junior else [1, 2, 3]))
        above = whole + rng.choice([3, 4])
        self.years = (lowest, above if lowest < 3 or rng.random() < 0.5 else None)
        level = person.pay_floor or float(
            rng.choice(tables["truth"]["pay_floor_lpa"][person.family][person.band])
        )
        self.pay: tuple[float, float] | None = None
        if person.pay_floor is not None or rng.random() < 0.4:
            low = _up(level * 1.12)
            self.pay = (low, _up(low * 1.3))
        self.held = list(person.skills)

    @property
    def floor(self) -> float:
        assert self.person.pay_floor is not None
        return self.person.pay_floor

    def other_city(self) -> str:
        cities: list[str] = self.tables["cities"]
        return self.rng.choice([city for city in cities if city not in self.person.cities])

    # One method per kind of pair. Each returns why the answer is known.

    def suits(self) -> str:
        return "Same kind of work, every stated limit met with room to spare, and the person's years are well inside the range."

    def location(self) -> str:
        self.mode, self.city = "hybrid", self.other_city()
        return f"The person would work only in {_join(self.person.cities)}; the job needs days in an office in {self.city}."

    def work_mode(self) -> str:
        if self.person.modes == ("remote",) and self.rng.random() < 0.5:
            self.mode, self.office_days = "hybrid", 3
            return "The person takes fully remote work only; the job needs three days a week in an office."
        self.mode = "onsite"
        return (
            "The person ruled out working on site every day; the job is on site five days a week."
        )

    def pay_(self) -> str:
        high = _down(self.floor * 0.72)
        self.pay = (_down(high * 0.75), high)
        return f"The person will not go below {self.floor:g} lakh a year; the job pays at most {high:g}."

    def experience(self) -> str:
        lowest = int(self.person.years) + 1 + self.rng.choice([4, 5, 6])
        self.years = (lowest, None if self.rng.random() < 0.5 else lowest + 4)
        return f"The job asks for at least {lowest} years; the person has {self.person.years:g}."

    def employment_type(self) -> str:
        intern = self.person.band == "0-2" and self.rng.random() < 0.5
        self.employment = "internship" if intern else "contract"
        what = "an internship" if intern else "a fixed-term contract"
        return f"The person takes permanent full-time work only; the job is {what}."

    def role_family(self) -> str:
        self.family = self.rng.choice(self.tables["other_family"][self.person.family])
        kinds = self.tables["work"]
        return (
            f"The person wants only {kinds[self.person.family]}; the job is {kinds[self.family]}."
        )

    def excluded_company(self) -> str:
        self.company = self.person.excluded
        return f"The person said no to jobs at {self.company}; the job is at that company."

    def short_keen(self) -> str:
        lowest = int(self.person.years) + 1
        self.years = (lowest, self.rng.choice([None, lowest + 3]))
        short = lowest - self.person.years
        return f"The person is {short:.1f} years short and asked for jobs that want up to a year more than they have."

    def short_steady(self) -> str:
        self.short_keen()
        short = self.years[0] - self.person.years
        return f"The person is {short:.1f} years short and does not want a job that asks for more years than they have."

    def preference_only(self) -> str:
        self.mode = "onsite"
        return "The job is on site every day; the person likes hybrid work better but said that on site is fine."

    def pay_range_reaches(self) -> str:
        low, high = _down(self.floor * 0.85), _up(self.floor * 1.2)
        self.pay = (low, high)
        return f"The range starts below the person's lowest pay of {self.floor:g} lakh but reaches {high:g}, above it."

    def pay_silent(self) -> str:
        self.pay = None
        return "The job states no pay; the person has a lowest pay but asked to see jobs that do not state it."

    def pay_just_below(self) -> str:
        high = self.floor - max(_step(self.floor - 0.1), round(self.floor * 0.05))
        self.pay = (_down(high * 0.8), high)
        return f"The top of the range is {high:g} lakh, just under the {self.floor:g} that the person will not go below."

    def too_junior(self) -> str:
        self.junior, self.pay = True, None
        lowest = self.rng.choice([1, 2])
        self.years = (lowest, lowest + 2)
        return f"The job is for people with {lowest} to {lowest + 2} years; the person has {self.person.years:g} and does not want junior roles."

    def too_many_office_days(self) -> str:
        self.mode, self.office_days = "hybrid", 4
        return "The job needs four days a week in the office; the person said two at most."


KINDS: Final[Mapping[str, Callable[[_Draft], str]]] = {
    "suits": _Draft.suits,
    "location": _Draft.location,
    "work_mode": _Draft.work_mode,
    "pay": _Draft.pay_,
    "experience": _Draft.experience,
    "employment_type": _Draft.employment_type,
    "role_family": _Draft.role_family,
    "excluded_company": _Draft.excluded_company,
    "short_keen": _Draft.short_keen,
    "short_steady": _Draft.short_steady,
    "preference_only": _Draft.preference_only,
    "pay_range_reaches": _Draft.pay_range_reaches,
    "pay_silent": _Draft.pay_silent,
    "pay_just_below": _Draft.pay_just_below,
    "too_junior": _Draft.too_junior,
    "too_many_office_days": _Draft.too_many_office_days,
}


def _join(words: Sequence[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def _title(draft: _Draft) -> str:
    rng, tables = draft.rng, draft.tables
    title: str = rng.choice(tables["titles"][draft.family])
    if draft.employment == "internship":
        return f"{title} Intern"
    if draft.junior:
        front = str(rng.choice(tables["junior_level"]))
        return front + title
    level = max(low for low in tables["levels"] if low <= draft.years[0])
    front = str(rng.choice(tables["levels"][level]))
    return front + title


def _posting(
    pair_id: str,
    person: Person,
    kind: str,
    answer: str,
    company: str,
    seed: int,
    tables: Mapping[str, Any],
) -> Posting:
    rng = stream(seed, "planted-posting", pair_id)
    draft = _Draft(person, rng, tables)
    why = KINDS[kind](draft)
    skills = tables["truth"]["skills"][draft.family]
    band = "3-6" if draft.junior or draft.family != person.family else person.band
    known = set(person.skills)
    if draft.family == person.family:
        needed = rng.sample(sorted(known), rng.choice([4, 5]))
    else:
        needed = rng.sample([s for s in skills["core"] if s not in known], 5)
    others = [s for s in [*skills["core"], *skills[band]] if s not in known and s not in needed]
    # Leading a team is a level of work rather than a tool, so it is not offered as a small extra.
    others = [s for s in others if "leadership" not in s and s not in ("hiring", "mentoring")]
    return Posting(
        pair_id=pair_id,
        person=person,
        set="borderline" if kind in CLOSE_GOOD or kind in CLOSE_BAD else "clear",
        answer=answer,
        kind=kind,
        why_known=why,
        company=draft.company or company,
        family=draft.family,
        title=_title(draft),
        city=None if draft.mode == "remote" else draft.city,
        mode=draft.mode,
        office_days={"remote": 0, "onsite": 5}.get(draft.mode, draft.office_days),
        employment=draft.employment,
        years_min=draft.years[0],
        years_max=draft.years[1],
        pay=draft.pay,
        skills=tuple(sorted(needed)),
        extra_skills=tuple(sorted(rng.sample(others, rng.choice([1, 2])))),
    )


# --------------------------------------------------------------------------------------
# The whole set
# --------------------------------------------------------------------------------------


def company_names(tables: Mapping[str, Any]) -> list[str]:
    return [a + b for a, b in product(tables["company_starts"], tables["company_ends"])]


def spare_names(seed: int, tables: Mapping[str, Any]) -> list[str]:
    """Coined names that neither panel of people uses, in the seeded order of `make_people`."""
    coined = tables["truth"]["names"]
    names = [f"{a} {b}" for a, b in product(coined["first"], coined["last"])]
    stream(seed, "names").shuffle(names)
    return names[2240:]


def design(settings: Settings, seed: int = SEED) -> Design:
    """Draw everyone and everything. Draws again until every kind of pair finds its people."""
    tables = planted_tables(settings)
    names = spare_names(seed, tables)
    counts = [row[2:] for row in PLAN for _ in range(row[1])]
    for attempt in range(1000):
        rng = stream(seed, "planted-people", str(attempt))
        people = _draw_people(rng, tables, names)
        bad = _deal(people, [c[1] for c in counts], CLEAR_BAD, rng)
        close_good = _deal(people, [c[2] for c in counts], CLOSE_GOOD, rng)
        close_bad = _deal(people, [c[3] for c in counts], CLOSE_BAD, rng)
        if bad and close_good and close_bad:
            break
    else:
        raise RuntimeError("no draw fits the plan")

    rng = stream(seed, "planted-order")
    companies = company_names(tables)
    rng.shuffle(companies)
    people = [
        person if person.excluded is None else replace(person, excluded=companies.pop())
        for person in people
    ]
    pairs = [
        (person, kind, answer)
        for person, count, *kinds in zip(people, counts, bad, close_good, close_bad, strict=True)
        for answer, names_ in (
            ("good", ["suits"] * count[0] + kinds[1]),
            ("bad", kinds[0] + kinds[2]),
        )
        for kind in names_
    ]
    rng.shuffle(pairs)
    postings = []
    for n, (person, kind, answer) in enumerate(pairs, 1):
        # No company whose name starts like the one this person said no to: a mix-up would test
        # spelling and not judgement.
        start = person.excluded[:5] if person.excluded else "-"
        company = next(name for name in reversed(companies) if not name.startswith(start))
        companies.remove(company)
        postings.append(_posting(f"k{n:03d}", person, kind, answer, company, seed, tables))
    return Design(tuple(people), tuple(postings))


# --------------------------------------------------------------------------------------
# Briefs: what a writer is told
# --------------------------------------------------------------------------------------

DAYS: Final = {1: "one day", 2: "two days", 3: "three days", 4: "four days"}


def posting_brief(posting: Posting, seed: int, tables: Mapping[str, Any]) -> dict[str, Any]:
    """The facts of one posting. Nothing about the person, the answer or the kind of pair."""
    rng = stream(seed, "planted-brief", posting.pair_id)
    attendance = rng.choice(tables["attendance"][posting.mode])
    if posting.mode == "hybrid":
        attendance = attendance.format(days=DAYS[posting.office_days])
    employment = rng.choice(tables["employment"][posting.employment])
    form = "open" if posting.years_max is None else "range" if posting.years_min else "none"
    experience = rng.choice(tables["experience"][form]).format(
        low=posting.years_min, high=posting.years_max
    )
    pay = None
    if posting.pay is not None:
        low, high = posting.pay
        pay = rng.choice(tables["pay"]).format(
            low=f"{low:g}", high=f"{high:g}", low_rupees=rupees(low), high_rupees=rupees(high)
        )
    skills = [*posting.skills, *posting.extra_skills]
    length = tables["length_words"]
    return {
        "kind": "posting",
        "company": posting.company,
        "business": rng.choice(tables["business"]),
        "title": posting.title,
        "place": posting.city or "India, no city",
        "attendance": attendance,
        "employment": employment,
        "experience": experience,
        "pay": pay,
        "skills_needed": list(posting.skills),
        "skills_welcome": list(posting.extra_skills),
        "exact_words": [
            text
            for text in (posting.company, posting.title, attendance, employment, experience, pay)
            if text
        ]
        + skills,
        "length_words": rng.randrange(length["low"], length["high"] + 1, 20),
        "layout": rng.choice(tables["layout"]),
        "tone": rng.choice(tables["tone"]),
        "facts_stand": rng.choice(tables["facts_stand"]),
        "also_include": rng.sample(tables["also_include"], 2),
    }


def chat_brief(person: Person, seed: int, tables: Mapping[str, Any]) -> dict[str, Any]:
    """What one person says. Every limit is firm, so that nobody can doubt it later."""
    rng = stream(seed, "planted-chat", person.key)
    style = tables["truth"]["style"]
    years = experience_words(person.years, rng)
    pay = None if person.pay_floor is None else pay_words(person.pay_floor, rng)
    work = tables["work"][person.family]
    facts = [
        f"They have {years} of experience, in {work}.",
        f"They want only that kind of work and will not move to another kind: {work}.",
        f"They know {_join(person.skills)}.",
        f"They live in {person.home}.",
    ]
    others = [city for city in person.cities if city != person.home]
    if person.modes == ("remote",):
        facts.append(
            "They work fully remote and take nothing else: no hybrid job and no office job."
        )
        facts.append("They are not moving to another city.")
    else:
        facts.append(
            f"They would also move to {_join(others)}, and to no other city."
            if others
            else "They will not move to another city."
        )
    if person.modes == ("hybrid", "remote"):
        facts.append("Hybrid and remote are both fine. A job on site every day is not.")
    if person.prefers:
        facts.append(
            "They like hybrid best, but remote is fine, and so is going to the office every day."
        )
    if person.max_office_days:
        facts.append("In a hybrid job they go to the office two days a week at most, not more.")
    facts.append(
        "They want permanent full-time work only: no contracts and no internships."
        if person.employment == ("full_time",)
        else "They take full-time jobs and contract work, but no internships."
    )
    if pay:
        facts.append(f"The least they accept is {pay}. They will not go lower.")
    if person.unstated_pay_ok:
        facts.append("They still want to see jobs that do not say what they pay.")
    if person.excluded:
        facts.append(f"They do not want any job at {person.excluded}.")
    facts.append(
        "They want to stretch: jobs that ask for up to a year more experience than they have are "
        "welcome, and so are jobs at their present level."
        if person.stretch == "stretch"
        else "They want a job that fits the experience they already have. They do not want one "
        "that asks for more years than they have, not even slightly more."
    )
    if person.no_junior:
        facts.append("They do not want junior roles meant for people with only a few years.")
    return {
        "kind": "chat",
        "name": person.name,
        "turns": pick(rng, {6: 0.5, 8: 0.5}),
        "voice": rng.choice(style["voice"]),
        "facts": facts,
        "exact_words": [years, *person.skills] + [text for text in (pay, person.excluded) if text],
    }


def brief_item(brief: Mapping[str, Any]) -> WorkItem:
    text = canonical_json(brief)
    group = CHAT_GROUP if brief["kind"] == "chat" else POSTING_GROUP
    return WorkItem({"planted_brief": text}, {"planted_brief": hash_text(text)}, group=group)


@dataclass(frozen=True)
class Written:
    """One writing job: whose it is, what the writer is told, and the item that carries it."""

    of: Person | Posting
    brief: dict[str, Any]
    item: WorkItem


def writing_jobs(settings: Settings, seed: int = SEED) -> list[Written]:
    """16 chats, then 160 postings in the random order of their ids."""
    tables, drawn = planted_tables(settings), design(settings, seed)
    briefs: list[tuple[Person | Posting, dict[str, Any]]] = [
        (person, chat_brief(person, seed, tables)) for person in drawn.people
    ]
    briefs += [(posting, posting_brief(posting, seed, tables)) for posting in drawn.postings]
    return [Written(of, brief, brief_item(brief)) for of, brief in briefs]


def main() -> None:
    settings = load_settings()
    jobs = writing_jobs(settings)
    write_items(settings, "write_planted", [job.item for job in jobs])
    pairs = [job.of for job in jobs if isinstance(job.of, Posting)]
    print(f"write_planted: {len(jobs) - len(pairs)} chats, {len(pairs)} postings")
    for (kind, group, answer), count in sorted(
        Counter((pair.kind, pair.set, pair.answer) for pair in pairs).items(),
        key=lambda row: (row[0][1] != "clear", row[0][2] != "good", row[0][0]),
    ):
        print(f"  {group:10} {answer:4} {kind:22} {count}")


if __name__ == "__main__":
    main()
