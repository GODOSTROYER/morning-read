"""An invented corpus and invented people, for tests and the dress rehearsal.

People are drawn from the same tables as everyone else (`evals/truth/tables.yaml`). They are
other people than the recorded ones, although a card allows only the same ids (`p0001` on).
Employers and postings are made up here. The
reference fields are the truth and quote the invented posting. The merged fields copy them, with a few values missed or misread.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from evals.make_people import draw_card, load_tables, pick, stream
from morning_read.config import Settings
from morning_read.hashing import hash_text
from morning_read.mornings import mornings
from morning_read.schemas import (
    CANARIES,
    CANARY_FIELD,
    MergedField,
    Opening,
    QuoteRef,
    ReaderField,
    SealedCard,
)
from morning_read.text import find_quote

CAPTURED: Final = "2026-12-25"
EMPLOYERS: Final = tuple(f"Invented Employer {n:02d}" for n in range(1, 25))
OLDER_DAYS: Final = ("2026-09-10", "2026-11-20", "2026-12-14")
NO_QUOTE: Final = ("skills",)
"""Fields that never carry a quote."""
MISSED, MISREAD = 0.04, 0.04
"""Shares of stated values that the merged fields leave out or get wrong."""
TITLES: Final[Mapping[str, str]] = {
    "software": "Software Engineer",
    "data_ml": "Data Scientist",
    "product": "Product Manager",
    "gtm": "Account Executive",
    "other": "Office Manager",
}
LOWEST_YEARS: Final[Mapping[str, tuple[int, ...]]] = {
    "0-2": (0, 1),
    "3-6": (2, 3, 4),
    "7-12": (5, 6, 8),
    "13+": (10, 12, 14),
}


@dataclass(frozen=True)
class Invented:
    cards: tuple[SealedCard, ...]
    openings: tuple[Opening, ...]
    merged: Mapping[str, tuple[MergedField, ...]]
    """By content hash."""
    reference: tuple[ReaderField, ...]
    texts: Mapping[str, str]
    """The invented postings by content hash. Every quote is in one of them."""


def make(settings: Settings, sizes: Mapping[str, int], openings: int, seed: int) -> Invented:
    """`sizes` gives the number of people in each split."""
    tables = load_tables(settings)
    jobs: list[Opening] = []
    texts: dict[str, str] = {}
    merged: dict[str, tuple[MergedField, ...]] = {}
    reference: list[ReaderField] = []
    for number in range(1, openings + 1):
        company, family, published = _job(stream(seed, "invented-opening", str(number)))
        truth = _values(stream(seed, "invented-job", str(number)), tables, family)
        quotes = {name: _words(name, value) for name, value in truth.items() if value is not None}
        title = TITLES[family]
        text = "\n".join([f"{title} at {company}, reference {number}.", *quotes.values()])
        content_hash = hash_text(text)
        texts[content_hash] = text
        jobs.append(_opening(number, company, title, published, content_hash))
        rng = stream(seed, "invented-reading", str(number))
        read = {name: _reading(rng, name, value) for name, value in truth.items()}
        # A value that was misread keeps the sentence it was misread from.
        found = {name: find_quote(text, quotes[name]) for name in quotes if name not in NO_QUOTE}
        reference += [_reference(content_hash, n, v, found.get(n)) for n, v in truth.items()]
        merged[content_hash] = tuple(
            _merged(content_hash, n, v, found.get(n), text) for n, v in read.items()
        )
    return Invented(_cards(tables, sizes, seed), tuple(jobs), merged, tuple(reference), texts)


def _words(name: str, value: Any) -> str:
    """The sentence of the posting that states a value."""
    if name == "experience_years":
        years = value["alternatives"][0]
        low, high = f"{years['min']:g}", years["max"]
        return (
            f"At least {low} years of experience."
            if high is None
            else (f"Between {low} and {high:g} years of experience.")
        )
    if name == "location":
        place = value[0]
        return f"Based in {place['city'] or 'any city'}, {place['country']}."
    if name == "work_mode":
        return f"This is a job with {value} work."
    if name == "employment_type":
        return f"This is a {value.replace('_', ' ')} position."
    if name == "pay":
        return f"Pay is INR {value['min']:.0f} to {value['max']:.0f} a year."
    if name == "role_family":
        return f"You join the {value.replace('_', ' ')} team."
    return f"You work with {', '.join(value)}."


def _cards(
    tables: Mapping[str, Any], sizes: Mapping[str, int], seed: int
) -> tuple[SealedCard, ...]:
    splits = [split for split, size in sizes.items() for _ in range(size)]
    stream(seed, "invented-splits").shuffle(splits)
    cards = []
    for number, split in enumerate(splits, 1):
        person_id = f"p{number:04d}"
        rng = stream(seed, "invented-person", person_id)
        family = pick(rng, tables["role_family"])
        band = pick(rng, {row["id"]: row["share"] for row in tables["experience_bands"]})
        name = f"Invented Person {number}"
        cards.append(draw_card(seed + 1, person_id, (split, family, band), name, tables, EMPLOYERS))
    return tuple(cards)


def _job(rng: random.Random) -> tuple[str, str, str]:
    """Employer, kind of role and day of publication."""
    shares = {"software": 0.4, "data_ml": 0.2, "product": 0.18, "gtm": 0.18, "other": 0.04}
    family = pick(rng, shares)
    # A few employers post much more than the others.
    company = EMPLOYERS[int(len(EMPLOYERS) * rng.random() ** 1.5)]
    return company, family, rng.choice([*OLDER_DAYS, *mornings(CAPTURED)])


def _opening(number: int, company: str, title: str, published: str, content_hash: str) -> Opening:
    return Opening.model_validate(
        {
            "opening_id": f"invented:rehearsal:{number:04d}", "ats": "invented",
            "board": "rehearsal", "company": company, "title": title,
            "location_text": "invented", "url": f"https://example.org/rehearsal/{number}",
            "published_at": published, "published_is_last": False, "captured_at": CAPTURED,
            "last_seen_live_at": CAPTURED, "content_hash": content_hash, "synthetic": True,
        }
    )  # fmt: skip


def _values(rng: random.Random, tables: Mapping[str, Any], family: str) -> dict[str, Any]:
    """What the posting truly says. None means that it does not say."""
    band = rng.choice(list(LOWEST_YEARS))
    low = rng.choice(LOWEST_YEARS[band])
    top = low + rng.choice([2, 3, 4]) if rng.random() < 0.3 else None
    years = {"min": float(low), "max": None if top is None else float(top), "condition": None}
    city = pick(rng, {c: w for c, w in tables["home_city"].items() if c != "other"})
    known = tables["skills"].get(family) or tables["skills"][rng.choice(["software", "gtm"])]
    pay = None
    if family != "other" and rng.random() < 0.3:
        lakh = float(rng.choice(tables["pay_floor_lpa"][family][band]))
        pay = {"min": lakh * 0.8e5, "max": lakh * 1.3e5, "currency": "INR", "period": "year"}
    return {
        "experience_years": {"alternatives": [years], "scope": "overall"}
        if rng.random() < 0.85
        else None,
        "location": [{"country": "India", "city": city if rng.random() < 0.9 else None}],
        "work_mode": rng.choice(["hybrid", "hybrid", "onsite", "remote", "remote", None]),
        "employment_type": rng.choice(["full_time", "full_time", "full_time", None]),
        "pay": pay,
        "role_family": family,
        "skills": sorted(rng.sample(known["core"], 4) + rng.sample(known[band], 1)),
    }


def _reading(rng: random.Random, name: str, value: Any) -> Any:
    """The value as the system reads it: usually right, sometimes missed, sometimes wrong."""
    draw = rng.random()
    if value is None or draw >= MISSED + MISREAD:
        return value
    wrong: dict[str, Any] = {
        "experience_years": {
            "alternatives": [{"min": 1.0, "max": None, "condition": None}],
            "scope": "overall",
        },
        "location": [{"country": "India", "city": "Bengaluru"}],
        "work_mode": "remote",
        "employment_type": "full_time",
    }
    return wrong.get(name) if draw < MISREAD else None


def _reference(content_hash: str, name: str, value: Any, quote: QuoteRef | None) -> ReaderField:
    return ReaderField.model_validate(
        {
            "content_hash": content_hash, "name": name, "reader": "reference", "value": value,
            "state": "not_stated" if value is None else "stated",
            "quote_ref": None if quote is None else quote.row(), "ats_field": None,
            "canary": CANARY_FIELD,
        }
    )  # fmt: skip


def _merged(
    content_hash: str, name: str, value: Any, quote: QuoteRef | None, text: str
) -> MergedField:
    if value is None:  # a value that was missed leaves no quote behind
        quote = None
    return MergedField.model_validate(
        {
            "name": name, "value": value, "state": "not_stated" if value is None else "stated",
            "span": text[quote.start : quote.end] if quote else None,
            "start": quote.start if quote else None, "end": quote.end if quote else None,
            "span_hash": quote.span_hash if quote else None, "ats_field": None,
            "reader": "merged", "content_hash": content_hash, "canary": CANARIES["field"],
        }
    )  # fmt: skip
