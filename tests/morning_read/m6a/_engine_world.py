"""An invented mini-corpus, a dozen invented people and generators, shared by the engine tests."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from morning_read import risk
from morning_read.hashing import hash_text
from morning_read.mornings import mornings, pools
from morning_read.policies import load_policies
from morning_read.schemas import CANARIES, MergedField, Opening, Policy, PrefEvent
from morning_read.text import Cities
from morning_read.world import Corpus, Panel, Scene, make_corpus, panel_from_events

ROOT = Path(__file__).resolve().parents[3]
CAPTURE = "2026-12-25"
DAYS = mornings(CAPTURE)
CITIES = Cities.load(ROOT / "data" / "cities.yaml")
POLICIES = load_policies(ROOT / "policies")
BASE, STRETCH = POLICIES["base"], POLICIES["stretch-1y"]

SKILLS = ["python", "go", "sql", "react", "kafka", "excel", "crm", "aws", "docker", "spark"]
FAMILIES = ["software", "data_ml", "product", "gtm"]
TOWNS = ["Bengaluru", "Mumbai", "Pune", "Hyderabad", "Delhi NCR"]
MODES = ["onsite", "hybrid", "remote"]
TITLES = {
    "software": "Backend Engineer",
    "data_ml": "Data Scientist",
    "product": "Product Manager",
    "gtm": "Account Executive",
    "other": "Office Manager",
}
SPANS = {
    "experience_years": "Years asked for, as invented here",
    "location": "Based in the named city",
    "work_mode": "This is how we work",
    "pay": "Pay as stated here",
    "employment_type": "This kind of job",
    "role_family": "This kind of work",
}


def field(content_hash: str, name: str, value: Any, state: str = "stated") -> MergedField:
    span = SPANS.get(name) if state == "stated" else None
    return MergedField.model_validate(
        {
            "name": name, "value": value, "state": state, "span": span,
            "start": 0 if span else None, "end": len(span) if span else None,
            "span_hash": hash_text(span) if span else None, "ats_field": None,
            "reader": "merged", "content_hash": content_hash, "canary": CANARIES["field"],
        }
    )  # fmt: skip


def years(low: float | None, high: float | None = None, condition: str | None = None) -> Any:
    return {"alternatives": [{"min": low, "max": high, "condition": condition}], "scope": "overall"}


def place(city: str | None = "Bengaluru", country: str | None = "India") -> Any:
    return [{"city": city, "country": country}]


def opening(number: int, company: str, title: str, published: str = "2026-12-01") -> Opening:
    return Opening.model_validate(
        {
            "opening_id": f"invented:board:{number:04d}", "ats": "invented", "board": "board",
            "company": company, "title": title, "location_text": "invented",
            "url": f"https://example.org/{number}", "published_at": published,
            "published_is_last": False, "captured_at": CAPTURE, "last_seen_live_at": CAPTURE,
            "content_hash": hash_text(f"posting {number}"), "synthetic": True,
        }
    )  # fmt: skip


def event(person_id: str, number: int, name: str, value: Any, **changes: Any) -> PrefEvent:
    return PrefEvent.model_validate(
        {
            "event_id": f"{person_id}-e{number:03d}", "person_id": person_id, "field": name,
            "op": "set", "value": value, "strength": "prefer", "status": "active",
            "valid_until": None, "source_quote": f"what was said about {name}",
            "reason_dropped": False, "turn": number, "supersedes": None, "at": DAYS[0],
        }
        | changes
    )  # fmt: skip


def person_events(person_id: str, prefs: Mapping[str, Any]) -> tuple[PrefEvent, ...]:
    return tuple(
        event(person_id, number, name, value)
        for number, (name, value) in enumerate(prefs.items(), 1)
    )


def build_corpus(
    rows: Sequence[tuple[Opening, Mapping[str, Any]]], days: Sequence[str] = DAYS
) -> Corpus:
    """`rows` give each opening with its stated values. None means "not stated"."""
    fields = {
        o.content_hash: [
            field(o.content_hash, name, value, "not_stated" if value is None else "stated")
            for name, value in values.items()
        ]
        for o, values in rows
    }
    openings = [o for o, _ in rows]
    return make_corpus(openings, fields, days, pools(openings, CAPTURE), CITIES.resolve)


def random_rows(seed: int, count: int, companies: int = 12) -> list[Any]:
    draw = random.Random(seed)
    rows = []
    for number in range(count):
        family = draw.choice([*FAMILIES, *FAMILIES, "other"])
        low = draw.choice([None, 0, 1, 2, 3, 4, 5, 6, 8, 10])
        top = None if low is None or draw.random() < 0.6 else low + draw.choice([1, 2, 3])
        condition = "with a degree" if draw.random() < 0.1 else None
        day = draw.choice(["2026-09-10", "2026-11-20", "2026-12-14", *DAYS])
        values = {
            "location": place(draw.choice(TOWNS[:3])) if draw.random() < 0.9 else place(None),
            "work_mode": draw.choice([*MODES, None]),
            "experience_years": None if low is None else years(low, top, condition),
            "pay": None if draw.random() < 0.8 else
            {"min": draw.choice([10.0e5, 30.0e5]), "max": None, "currency": "INR", "period": "year"},
            "employment_type": draw.choice(["full_time", "full_time", None]),
            "role_family": family,
            "skills": draw.sample(SKILLS, draw.randint(1, 6)),
        }  # fmt: skip
        rows.append((opening(number, f"Company {number % companies}", TITLES[family], day), values))
    return rows


def random_people(seed: int, count: int, prefix: str = "p", **fixed: Any) -> dict[str, Any]:
    draw = random.Random(seed + 1)
    people = {}
    for number in range(1, count + 1):
        person_id = f"{prefix}{number:04d}"
        home = draw.choice(TOWNS[:3])
        prefs: dict[str, Any] = {
            "years_experience": round(draw.uniform(0, 12), 1),
            "skills": draw.sample(SKILLS, 5),
            "home_city": home,
            "cities_ok": sorted({home, draw.choice(TOWNS)}),
            "work_modes_ok": draw.choice([MODES, ["hybrid", "remote"], ["remote"]]),
            "employment_types_ok": ["full_time"],
            "role_families": draw.choice([[f] for f in FAMILIES] + [["software", "data_ml"]]),
            "stretch_ok": draw.random() < 0.5,
        }
        if draw.random() < 0.6:
            prefs["pay_floor_lpa"] = draw.choice([8.0, 20.0, 40.0])
        if draw.random() < 0.4:
            prefs["excluded_companies"] = [f"Company {draw.randrange(12)}"]
        events = person_events(person_id, prefs | fixed)
        if draw.random() < 0.15:  # a possible move, not confirmed
            events = (*events, event(person_id, 90, "home_city", "Pune", status="pending"))
        people[person_id] = events
    return people


@cache
def small_corpus(seed: int = 1, count: int = 60) -> Corpus:
    return build_corpus(random_rows(seed, count))


@cache
def small_scene(seed: int = 1, count: int = 60, people: int = 12) -> Scene:
    return Scene(small_corpus(seed, count), panel_from_events(random_people(seed, people), DAYS))


def panel(events: Mapping[str, Sequence[PrefEvent]]) -> Panel:
    return panel_from_events(events, DAYS)


def model(**weights: float) -> risk.RiskModel:
    """A hand-made model with plain weights, no fitting."""
    given = {
        "exp_shortfall_years": 1.5, "exp_over_years": 0.4, "n_unknown": 0.3,
        "skill_overlap": -2.5, "bm25_percentile": -1.0, "posting_age_days": 0.01,
    } | weights  # fmt: skip
    size = len(risk.FEATURES)
    return risk.RiskModel(
        "risk@1", 0.2, tuple(given.get(name, 0.0) for name in risk.FEATURES),
        (0.0,) * size, (1.0,) * size,
    )  # fmt: skip


def made_up_labels(scene: Scene, seed: int = 5) -> np.ndarray:
    """1 bad, 0 good, drawn without looking at risk."""
    shape = (len(scene.panel.person_ids), len(scene.corpus.opening_ids))
    return (np.random.default_rng(seed).random(shape) < 0.3).astype(np.int8)


def changed(policy: Policy, **settings: Any) -> Policy:
    """A test policy: dotted settings with `__` for the dots."""
    row = policy.row()
    for key, value in settings.items():
        *path, last = key.split("__")
        part = row
        for name in path:
            part = part[name]
        assert last in part
        part[last] = value
    return Policy.model_validate(row)
