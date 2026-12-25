"""The model judge's grades, sorted by what they are for, and the `full` labels made from them.

`full` labels are bad where code finds a plain violation, and the judge's grade elsewhere
(docs/EVAL_PLAN.md section 2). A judge's `cannot_tell` stays apart, and a pair with no answer
stays unlabelled: whoever counts decides, and the rule asks for both readings.

Grades made up for a rehearsal carry `synthetic`. `store_judge` refuses them, and
`evals.report` refuses a report made from them. People's grades are in `morning_read.labels`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
import sqlalchemy as sa

from evals.judge_items import Asked
from evals.judge_quality import Graded, call, clear_set_quality
from evals.pipeline import World
from morning_read import db, replay
from morning_read.schemas import PlantedPair

PLANTED_GROUP, REMOVED_GROUP, CUE_GROUP = 1, 3, 4
Pair = tuple[str, str]


class NotReady(RuntimeError):
    """An input is missing or does not fit the others. Commands print the message and stop."""


class SyntheticRefused(ValueError):
    """Made-up labels, or numbers made from them, were about to be kept as real ones."""


@dataclass(frozen=True)
class Judge:
    """Everything the judge answered, sorted by what it is for."""

    grades: Mapping[Pair, Graded | None]
    """By person and opening. None where the judge was asked and gave no usable answer."""
    planted: Sequence[PlantedPair]
    planted_answers: Mapping[str, Graded | None]
    kinds: Mapping[str, str] | None = None
    """The sort of close call, by planted pair."""
    repeats: Sequence[tuple[Graded | None, Graded | None]] = ()
    removed: Sequence[Graded | None] = ()
    cues: Sequence[tuple[str, Graded | None, Graded | None]] = ()
    """Person, grade without the cue, grade with it."""
    synthetic: bool = False
    calibration: tuple[str, ...] | None = None
    """The calibration people whose slates were judged, if that is not everyone."""

    @property
    def quality(self) -> tuple[int, int]:
        """Good jobs passed and bad jobs caught, each out of 60."""
        found = clear_set_quality(self.planted, self.planted_answers)
        return found["specificity"]["right"], found["sensitivity"]["right"]


def from_answers(
    answers: Mapping[Asked, Graded | None],
    planted: Sequence[PlantedPair],
    kinds: Mapping[str, str] | None = None,
    *,
    synthetic: bool = False,
) -> Judge:
    """Sort the answers of `judge_items.grades`. A pair is asked once, in its lowest group, so a
    job the checks removed under one policy may be on the slate of another."""
    once = {
        (one.person_id, one.opening_id): answer
        for one, answer in answers.items()
        if one.replicate == 0 and one.group not in (PLANTED_GROUP, CUE_GROUP)
    }

    def original(one: Asked) -> Pair:
        return one.person_id.split("-")[0], one.opening_id

    ordered = sorted(answers)
    return Judge(
        grades=once,
        planted=planted,
        planted_answers={o.opening_id: answers[o] for o in ordered if o.group == PLANTED_GROUP},
        kinds=kinds,
        repeats=[
            (once.get((o.person_id, o.opening_id)), answers[o]) for o in ordered if o.replicate
        ],
        removed=[answers[o] for o in ordered if o.group == REMOVED_GROUP],
        cues=[
            (original(o)[0], once.get(original(o)), answers[o])
            for o in ordered
            if o.group == CUE_GROUP
        ],
        synthetic=synthetic,
    )


def full_table(world: World, judge: Judge) -> replay.Labels:
    """`[people, openings]` of `full` labels. People and openings that are not in this world are
    skipped: an employer may have had a posting removed after it was judged."""
    named = {
        pair: made
        for pair, answer in judge.grades.items()
        if pair[0] in world.scene.panel.index_of
        and pair[1] in world.scene.corpus.index_of
        and (made := call(answer)) != "missing"
    }
    table = replay.label_table(world.scene, named)
    return np.where(world.plainly_bad, replay.BAD, table).astype(np.int8)


def judged_world(world: World, judge: Judge) -> World:
    """The world with `full` labels. Its calibration people are those the judge was asked about,
    because the others have no grades and would all count as bad."""
    made = world.with_labels("full", full_table(world, judge))
    if judge.calibration is None:
        return made
    return replace(made, splits={**world.splits, "calibrate": judge.calibration})


def store_judge(database: sa.Engine, judge: Judge) -> int:
    """Put the judge's grades into the `label` table, in place of older ones."""
    if judge.synthetic:
        raise SyntheticRefused("made-up grades do not go into the database")
    rows: list[db.Row] = [
        {
            "person_id": person_id, "opening_id": opening_id, "source": "judge",
            "rater": "judge", "replicate": 0, "grade": None if a.grade is None else str(a.grade),
            "cannot_tell": a.cannot_tell, "quote_ref": None, "pack_id": None,
            "inclusion_prob": None,
        }
        for (person_id, opening_id), a in sorted(judge.grades.items(), key=lambda row: row[0])
        if a is not None
    ]  # fmt: skip
    return db.replace_labels(database, "judge", rows)
