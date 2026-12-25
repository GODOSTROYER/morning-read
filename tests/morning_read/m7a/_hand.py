"""A world small enough to work every number of the report out on paper.

EVERYTHING HERE IS SYNTHETIC: the people, the postings, the judge's answers and the grades.

Five people are reported on, `P0` to `P4`, and 39 set the threshold. What is on each slate, its
risk and its search similarity are written down below instead of being computed, so a test can say
what the report must hold. Everything after the slates is the real code.

`BASE` and `NEW` are the two slates. A job is sent when its risk is at most the threshold, which
is 0.3 at the stated risk of 10%.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from functools import cache
from typing import Any, Final, NamedTuple

import numpy as np

from evals import invented, metrics, pipeline
from evals.judge_labels import Judge
from evals.pipeline import World
from evals.scored import NEW as NEW_POLICY
from evals.scored import OLD, Draws
from evals.secondary import SECONDARY
from morning_read import engine, replay
from morning_read.config import SEED
from morning_read.labels.packet import Sample
from morning_read.policies import policy_hash
from morning_read.schemas import HumanGrade
from morning_read.text import Cities
from morning_read.world import Scene
from tests.morning_read.m6a import _engine_world as small
from tests.morning_read.m7a._rehearsal import SETTINGS, grade, planted

DRAWS = Draws(fixed=200, recalibrated=30)
CALIBRATION: Final = 39
PLACES: Final = 5 * 5 * 3
MORNINGS: Final = 5 * 5


class Place(NamedTuple):
    """A job on a slate. The places of a morning fill in the order of the list."""

    who: int
    day: int
    """1 to 5."""
    job: str
    risk: float
    similar: float = 0.1


BASE: Final = (
    Place(0, 1, "a", 0.15, 0.9), Place(0, 1, "b", 0.15, 0.6), Place(0, 2, "c", 0.25, 0.8),
    Place(1, 1, "f", 0.25, 0.6), Place(1, 3, "o", 0.25, 0.9), Place(1, 4, "y", 0.35),
    Place(1, 5, "x", 0.35),
    Place(2, 1, "q", 0.15, 0.8), Place(2, 3, "u", 0.70, 0.95), Place(2, 5, "h", 0.25, 0.5),
    Place(3, 1, "t", 0.55, 0.3), Place(3, 5, "w", 0.35, 0.2),
    Place(4, 1, "l", 0.15, 0.9), Place(4, 2, "m", 0.25, 0.4), Place(4, 2, "n", 0.25, 0.9),
    Place(4, 3, "r", 0.35, 0.2), Place(4, 4, "s", 0.45, 0.9), Place(4, 4, "v", 0.35),
)  # fmt: skip
ADDED: Final = (
    Place(0, 3, "d", 0.25), Place(0, 4, "e", 0.25), Place(1, 2, "g", 0.25),
    Place(3, 3, "i", 0.25), Place(3, 4, "j", 0.25), Place(3, 5, "k", 0.25),
)  # fmt: skip
REMOVED: Final = ("c", "f", "h")
NEW: Final = (*(place for place in BASE if place.job not in REMOVED), *ADDED)

OWNER: Final = {place.job: place.who for place in (*BASE, *ADDED)}
"""Each job is on the slates of one person only."""
GOOD: Final = ("a", "c", "g", "h", "i", "j", "m", "o", "q", "s", "v")
"""Good by code. Every other pair of a person and a job is bad."""
PLAIN: Final = ("b", "e", "u")
"""Plainly bad by code, so the judge is not asked."""
JUDGED: Final[Mapping[str, int | None]] = {"o": 1, "l": 2, "n": None, "k": None}
"""Where the judge differs from code: "o" is bad, "l" is good, and it cannot tell "n" and "k"."""
NO_ANSWER: Final = ("t", "v")

TOGETHER: Final = ("deij", "fh", "k", "c", "g", "svw", "xy", "abloqrmntu")
"""Jobs of one employer. "deij" and "k" are in the first half, "fh", "c" and "g" in the second."""
SECOND_HALF: Final = ("fh", "c", "g", "svw")
CARDS: Final = (  # appetite, kind of role, years
    ("stated_stretch", "software", 1.0), ("stated_steady", "data_ml", 3.0),
    ("stated_steady", "product", 8.0), ("not_stated", "gtm", 14.0), ("not_stated", "gtm", 7.0),
)  # fmt: skip
EXCLUDED: Final = "Excluded Employer"
"""Nobody reported on wants this employer, so sending its jobs breaks a rule."""
FORBIDDEN: Final = ("z1", "z2", "z3")
SPARE: Final = ("p1", "p2", "p3", "p4")
"""Good for whoever has them on a slate, and on no slate unless a test puts them there."""


def _calibration() -> list[Place]:
    """Bad jobs only, one a morning at most, all of one employer in the first half.

    Mornings with a bad job, by risk:   0.1025  0.2025  0.3025  0.4025  0.5025  0.6025
      all five mornings, added up            4      14      24      34      54      94
      mornings 1 to 3 alone                  1       4       7      11      21      41
    A stated risk of A allows 5 * (40 A - 1) mornings: 5, 15, 25, 35 and 55 for 5, 10, 15, 20 and
    30%. The thresholds are 0.2, 0.3, 0.4, 0.5 and 0.6. On three mornings, 10% allows 9: 0.4.
    """
    early, late, found = 0, 0, []
    for level, (first, rest) in enumerate(((1, 3), (3, 7), (3, 7), (4, 6), (10, 10), (20, 20)), 1):
        risk, similar = level / 10 + 0.0025, 1 - level / 10
        for _ in range(first):
            found.append(Place(early % CALIBRATION, early // CALIBRATION + 1, "cal", risk, similar))
            early += 1
        for _ in range(rest):
            found.append(Place(late % CALIBRATION, late // CALIBRATION + 4, "cal", risk, similar))
            late += 1
    return [*found, Place(0, 3, "unasked", 0.95)]


@dataclass(frozen=True, eq=False)
class HandSlates(engine.Slates):
    similar: Any = None

    def feature(self, name: str) -> Any:
        assert name == "bm25_percentile"
        return self.similar


@cache
def _scene() -> tuple[Scene, dict[str, int]]:
    """The scene, and the position of each job in it by name."""
    names = [f"Employer {n:02d}" for n in range(12)]
    companies = sorted([*names, EXCLUDED])
    half = metrics.company_halves(companies, SEED)
    first = [c for c, yes in zip(companies, half, strict=True) if yes and c != EXCLUDED]
    second = [c for c, yes in zip(companies, half, strict=True) if not yes and c != EXCLUDED]
    employer = {job: EXCLUDED for job in FORBIDDEN}
    for jobs in TOGETHER:
        company = (second if jobs in SECOND_HALF else first).pop()
        employer |= dict.fromkeys(jobs, company)
    employer |= dict.fromkeys(("cal", "unasked", *SPARE), first.pop())
    # Employers with nothing to do with the test keep the two halves as they were drawn.
    employer |= {f"other-{company}": company for company in (*first, *second)}
    jobs_, rows = list(employer), []
    for number, job in enumerate(jobs_):
        rows.append((small.opening(number, employer[job], "Engineer"), {"location": small.place()}))
    ids = [f"p{n:04d}" for n in range(1, 6 + CALIBRATION)]
    prefs = {"home_city": "Bengaluru", "cities_ok": ["Bengaluru"], "excluded_companies": [EXCLUDED]}
    scene = Scene(
        small.build_corpus(rows), small.panel({i: small.person_events(i, prefs) for i in ids})
    )
    assert scene.corpus.companies == tuple(companies)
    return scene, {job: n for n, job in enumerate(jobs_)}


def at(job: str) -> int:
    return _scene()[1][job]


def person(n: int) -> str:
    return _scene()[0].panel.person_ids[n]


def pair(job: str) -> tuple[str, str]:
    """The person that a job is for, and its id."""
    return person(OWNER[job]), _scene()[0].corpus.opening_ids[at(job)]


def hand_slates(
    w: World, policy: str, places: Sequence[Place], stage: Callable[[Any], None] | None = None
) -> HandSlates:
    real = engine.run_slates(w.scene, w.policies[policy], w.model)
    openings = np.full(real.openings.shape, -1, dtype=np.int64)
    risks, similar = np.full(openings.shape, np.nan), np.full(openings.shape, np.nan)
    rows = [*places, *(place._replace(who=place.who + 5) for place in _calibration())]
    for who, day, job, risk, near in rows:
        slot = int((openings[who, day - 1] >= 0).sum())
        openings[who, day - 1, slot] = at(job)
        risks[who, day - 1, slot], similar[who, day - 1, slot] = risk, near
    reached = real.stage.copy()
    if stage is not None:
        stage(reached)
    # No other candidates, so no question is asked.
    none = tuple(
        replace(m, **{f.name: getattr(m, f.name)[:0] for f in fields(m)}) for m in real.mornings
    )
    kept = {f.name: getattr(real, f.name) for f in fields(real)} | {
        "openings": openings, "risks": risks, "stage": reached, "mornings": none,
        "places": tuple(p[:0] for p in real.places),
    }  # fmt: skip
    return HandSlates(**kept, similar=similar)


def world(
    base: Sequence[Place] = BASE,
    new: Sequence[Place] = NEW,
    others: Mapping[str, Sequence[Place]] | None = None,
    *,
    scene: Scene | None = None,
    stage: Callable[[Any], None] | None = None,
) -> World:
    """`others` are slates of secondary policies, which are those of `base` unless given."""
    scene = scene or _scene()[0]
    ids = scene.panel.person_ids
    code = np.full((len(ids), len(scene.corpus.openings)), replay.BAD, dtype=np.int8)
    plain = np.zeros(code.shape, dtype=np.bool_)
    for job in GOOD:
        code[OWNER[job], at(job)] = replay.GOOD
    for job in PLAIN:
        plain[OWNER[job], at(job)] = True
    drawn = invented.make(SETTINGS, {"evaluate": len(ids)}, 1, 3).cards
    cards = {card.person_id: card for card in drawn}
    for person_id, (appetite, family, years) in zip(ids, CARDS, strict=False):
        said = appetite != "not_stated"
        # An appetite that nobody mentioned is on the card all the same, and must not be used.
        cards[person_id] = cards[person_id].model_copy(update={
            "role_family": family, "years_experience": years, "mentions_stretch": said,
            "stretch": appetite.removeprefix("stated_") if said else "stretch",
        })  # fmt: skip
    policies = pipeline.load_policies(SETTINGS.policies)
    made = World(
        name="invented", scene=scene, splits={"calibrate": ids[5:], "evaluate": ids[:5]},
        cards=cards, labels={"code": code}, plainly_bad=plain, model=small.model(),
        policies=policies, rule=pipeline.load_rule(SETTINGS),
        cities=Cities.load(SETTINGS.data / "cities.yaml"),
    )  # fmt: skip
    slates = {OLD: base, NEW_POLICY: new} | dict.fromkeys(SECONDARY, base) | dict(others or {})
    for place in (place for places in slates.values() for place in places if place.job in SPARE):
        code[place.who, at(place.job)] = replay.GOOD
    for policy, places in slates.items():
        made._slates[policy_hash(policies[policy])] = hand_slates(made, policy, places, stage)
    return made


def judge(
    said: Mapping[str, int | None] = JUDGED,
    no_answer: Sequence[str] = NO_ANSWER,
    *,
    good_passed: int = 58,
    bad_caught: int = 51,
) -> Judge:
    """Made-up answers: those of code, apart from `said`. The two rates are far apart, so that one
    cannot stand in for the other."""
    ids = _scene()[0].corpus.opening_ids
    grades = {
        pair(job): grade(said.get(job, 3 if job in GOOD else 1))
        for job in OWNER
        if job not in PLAIN and job not in no_answer
    }
    grades |= {(person(5 + n), ids[at("cal")]): grade(1) for n in range(CALIBRATION)}
    grades |= {(person(n), ids[at(job)]): grade(3) for n in range(5) for job in SPARE}
    pairs, left = planted(), {"good": good_passed, "bad": bad_caught}
    answers = {}
    for one in pairs:
        right = True
        if one.set == "clear":
            left[one.answer] -= 1
            right = left[one.answer] >= 0
        answers[one.pair_id] = grade(3 if (one.answer == "good") == right else 0)
    return Judge(grades=grades, planted=pairs, planted_answers=answers, synthetic=True)


class Asked(NamedTuple):
    """A changed job drawn for a person to grade, and what came back."""

    job: str
    chance: float
    grade: int | str
    """0 to 3, "cannot tell", or "lost"."""
    rater: str = "r1"


def graded(asked: Sequence[Asked]) -> tuple[Sample, list[HumanGrade]]:
    """Made-up grades, each marked `synthetic`, which the real importer refuses."""
    slots, rows = [], []
    for n, one in enumerate(asked, 1):
        person_id, opening_id = pair(one.job)
        slot = {
            "slot_id": f"h2-{n:03d}", "sample": "H2", "morning": None, "person_id": person_id,
            "opening_id": opening_id, "inclusion_prob": one.chance,
        }  # fmt: skip
        slots.append(slot | {"primary": one.rater, "others": []})
        if one.grade != "lost":
            rows.append(human_grade(slot, one.grade, one.rater))
    sample = Sample.model_validate(
        {
            "seed": 1, "label_source": "full", "base_run": "made up", "new_run": "made up",
            "mornings_able": 9, "people_able": 4, "changed_pairs": 9, "synthetic": True,
            "slots": slots,
        }
    )  # fmt: skip
    return sample, rows


def human_grade(slot: Mapping[str, Any], value: int | str, rater: str = "r1") -> HumanGrade:
    unsure = value == "cannot tell"
    return HumanGrade.model_validate(
        {
            **slot, "rater": rater, "is_primary": True, "grade": None if unsure else value,
            "cannot_tell": unsure, "saw_full_text": True, "consent": True, "synthetic": True,
            "consent_date": "2026-12-25",
        }
    )  # fmt: skip
