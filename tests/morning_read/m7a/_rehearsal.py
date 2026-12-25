"""Made-up judge answers and human grades for a small invented world.

EVERYTHING HERE IS SYNTHETIC. The grades are drawn by code to try out the path of the report. No
real writer accepts them, and none of them says anything about a judge or a person.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cache
from typing import Any

from evals import judge_labels, labels_sample, pipeline
from evals.judge_items import Asked
from evals.judge_labels import Judge
from evals.pipeline import World
from evals.scored import NEW, OLD, Draws, compared
from morning_read import replay
from morning_read.config import load_settings
from morning_read.hashing import number
from morning_read.labels.packet import Sample
from morning_read.schemas import HumanGrade, JudgeGradeStored, PlantedPair
from morning_read.world import Scene

SETTINGS = load_settings({})
DRAWS = Draws(fixed=200, recalibrated=30)
Pair = tuple[str, str]


@cache
def world() -> World:
    return pipeline.invented_world(SETTINGS, dev=16, calibrate=40, evaluate=80, openings=300)


def grade(value: int | None) -> JudgeGradeStored:
    return JudgeGradeStored.model_validate(
        {"grade": value, "cannot_tell": value is None, "why": "made up", "quote_ref": None}
    )


@cache
def slate_pairs(split: str) -> list[Pair]:
    """Everything offered to these people under either policy, unless plainly bad by code."""
    w, found = world(), set()
    ids, openings = w.scene.panel.person_ids, w.scene.corpus.opening_ids
    for policy in (OLD, NEW):
        slates = pipeline.slates(w, policy)
        for p in w.scene.panel.indices(w.ids(split)).tolist():
            found |= {(p, o) for o in slates.openings[p].ravel().tolist() if o >= 0}
    return sorted((ids[p], openings[o]) for p, o in found if not w.plainly_bad[p, o])


def one_in(share: float, *parts: str) -> bool:
    return number("rehearsal", *parts) / 2**64 < share


@cache
def slate_answers(cannot_tell: float, missing: float) -> dict[Pair, JudgeGradeStored | None]:
    """The truth of the invented world, mostly."""
    w = world()
    people, openings = w.scene.panel.index_of, w.scene.corpus.index_of
    made: dict[Pair, JudgeGradeStored | None] = {}
    for pair in [*slate_pairs("calibrate"), *slate_pairs("evaluate")]:
        good = w.labels["code"][people[pair[0]], openings[pair[1]]] == replay.GOOD
        if one_in(missing, "missing", *pair):
            made[pair] = None
        elif one_in(cannot_tell, "cannot_tell", *pair):
            made[pair] = grade(None)
        else:
            made[pair] = grade(3 if good else 1)
    return made


def planted() -> list[PlantedPair]:
    """120 clear pairs and 40 close calls with no text, for the counts alone."""
    kinds = [("clear", "good")] * 60 + [("clear", "bad")] * 60
    kinds += [("borderline", "good")] * 20 + [("borderline", "bad")] * 20
    return [
        PlantedPair.model_validate(
            {
                "pair_id": f"made-{n:03d}", "set": set_, "answer": answer, "person_text": "a",
                "posting_text": "b", "why_known": "c", "synthetic": True,
            }
        )
        for n, (set_, answer) in enumerate(kinds)
    ]  # fmt: skip


def judge(
    *,
    specificity: int = 59,
    sensitivity: int = 56,
    cannot_tell: float = 0.05,
    missing: float = 0.0,
    slates: Mapping[Pair, JudgeGradeStored | None] | None = None,
) -> Judge:
    """A judge with that many clear pairs right, sorted from its answers as the real one is."""
    pairs = planted()
    answers: dict[Asked, JudgeGradeStored | None] = {}
    right = {"good": specificity, "bad": sensitivity}
    for pair in pairs:
        said = pair.answer
        if pair.set == "clear":
            right[pair.answer] -= 1
            said = pair.answer if right[pair.answer] >= 0 else {"good": "bad", "bad": "good"}[said]
        answers[Asked(1, "planted", pair.pair_id)] = grade(3 if said == "good" else 0)
    slates = slate_answers(cannot_tell, missing) if slates is None else slates
    answers |= {Asked(5, *pair): answer for pair, answer in slates.items()}
    graded = [pair for pair, answer in slates.items() if answer and answer.grade is not None]
    for n, pair in enumerate(graded[:20]):
        first = slates[pair]
        assert first is not None and first.grade is not None
        answers[Asked(2, *pair, replicate=1)] = grade(first.grade if n else (first.grade + 1) % 4)
    for n, pair in enumerate(removed_pairs(30)):
        answers[Asked(3, *pair)] = grade(2 if n < 3 else 0)
    for person_id, opening_id in graded[:8]:
        answers[Asked(4, f"{person_id}-career_gap", opening_id)] = slates[person_id, opening_id]
    return judge_labels.from_answers(answers, pairs, synthetic=True)


def removed_pairs(count: int) -> list[Pair]:
    w = world()
    offered = {*slate_pairs("evaluate")}
    return [
        (person_id, opening_id)
        for person_id in w.ids("evaluate")[:count]
        for opening_id in w.scene.corpus.opening_ids[:1]
        if (person_id, opening_id) not in offered
    ]


# --------------------------------------------------------------------------------------
# Human grades
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Asked240:
    sample: Sample
    truth: Mapping[Pair, int]


def sample(judged: Judge) -> Asked240:
    w = world()
    full = w.with_labels("full", judge_labels.full_table(w, judged))
    scored = compared(full, w.ids("evaluate"), "full", DRAWS)
    drawn = labels_sample.from_runs(scored.old, scored.new, scored.found, synthetic=True)
    people, openings = w.scene.panel.index_of, w.scene.corpus.index_of
    truth = {
        (s.person_id, s.opening_id): int(
            w.labels["code"][people[s.person_id], openings[s.opening_id]]
        )
        for s in drawn.slots
    }
    return Asked240(drawn, truth)


def human(asked: Asked240, **changes: Any) -> list[HumanGrade]:
    """Every drawn slot graded by its primary rater, as the invented world has it."""
    return [
        HumanGrade.model_validate(
            {
                "slot_id": s.slot_id, "sample": s.sample, "morning": s.morning,
                "person_id": s.person_id, "opening_id": s.opening_id, "rater": s.primary,
                "is_primary": True, "cannot_tell": False, "saw_full_text": True,
                "grade": 0 if asked.truth[s.person_id, s.opening_id] == replay.BAD else 3,
                "inclusion_prob": s.inclusion_prob, "consent": True, "synthetic": True,
                "consent_date": "2026-12-25",
            }
            | changes
        )
        for s in asked.sample.slots
    ]  # fmt: skip


def after_removal(gone: Iterable[str]) -> World:
    """The world as it would be had these openings never been captured."""
    w, removed = world(), set(gone)
    corpus = w.scene.corpus
    keep = [n for n, opening_id in enumerate(corpus.opening_ids) if opening_id not in removed]
    left = replace(
        corpus,
        openings=tuple(corpus.openings[n] for n in keep),
        fields=tuple(corpus.fields[n] for n in keep),
        live=corpus.live[:, keep],
        disagree=corpus.disagree[keep],
    )
    return replace(
        w,
        scene=Scene(left, w.scene.panel),
        labels={source: table[:, keep] for source, table in w.labels.items()},
        plainly_bad=w.plainly_bad[:, keep],
        _slates={},
    )


def without(judged: Judge, pairs: Iterable[Pair]) -> Judge:
    gone = set(pairs)
    return replace(judged, grades={k: v for k, v in judged.grades.items() if k not in gone})
