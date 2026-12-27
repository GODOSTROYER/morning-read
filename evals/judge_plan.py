"""Which pairs the judge grades: drawn once, committed, and only then asked.

    python -m evals.judge_plan draw           # writes evals/judge_plan.json; commit it
    python -m evals.judge_plan items          # everything planned, for `mr packs plan`
    python -m evals.judge_plan items --first  # the part to export and judge first

`draw` needs evaluation people, so it refuses before the freeze. The plan holds ids and hashes,
never a text, so the answers can be matched to their questions in a clone without raw postings.
Groups 5 to 10 are slates, which depend on no threshold and no grade (docs/EVAL_PLAN.md
section 2.2). Once an answer is stored, the plan can gain questions but not lose or change one.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

import numpy as np

from evals import judge_items, pipeline, planted
from evals.freeze_planted import PLANTED
from evals.judge_items import CAP, GROUPS, Asked, JudgeWork, Pair, PostingText
from evals.judge_labels import CUE_GROUP, REMOVED_GROUP, Judge, NotReady, from_answers
from evals.panel_use import Uncommitted, scored_commit
from evals.pipeline import World
from morning_read import engine
from morning_read.capture import raw_text, removed_ids
from morning_read.config import SEED, Settings, load_settings
from morning_read.corpus import read_openings
from morning_read.fields.read import Posting
from morning_read.model_client import fixture_key, hash_text, read_jsonl, write_file
from morning_read.packs import WorkItem, write_items
from morning_read.recordings import RecordingStore
from morning_read.schemas import JudgeGradeStored, Person
from morning_read.text import load_colleges, person_text

PLAN: Final = "evals/judge_plan.json"
REMOVED_COUNT: Final = 120
FEWER_CALIBRATION: Final = 60
"""Calibration people left when groups 1 to 8 do not fit under the cap."""
FIRST_GROUPS: Final = range(1, 5)
NEEDED: Final = range(1, 9)
"""The groups that the primary comparison needs."""
SLATES: Final[Mapping[int, tuple[str, tuple[str, ...]]]] = {
    5: ("base", ("evaluate",)),
    6: ("base", ("calibrate",)),
    7: ("stretch-1y", ("evaluate",)),
    8: ("stretch-1y", ("calibrate",)),
    9: ("stretch-1y-opt-in", ("evaluate", "calibrate")),
    10: ("pay-unstated-holds", ("evaluate", "calibrate")),
}
"""The policy and the people of each group made of slates."""
Row = tuple[int, str, str]


class PlanProblem(NotReady):
    """The plan is missing, or does not fit the files it was drawn from."""


@dataclass(frozen=True)
class Variant:
    """One person's words with one cue added, under an id of their own."""

    variant_id: str
    person_id: str


@dataclass(frozen=True)
class Texts:
    """What the judge may read. `people` includes the variants."""

    people: Mapping[str, str]
    postings: Mapping[str, PostingText]
    variants: tuple[Variant, ...]


@dataclass(frozen=True)
class GroupSize:
    group: int
    kept: int
    cut: int
    no_text: int


@dataclass(frozen=True)
class JudgePlan:
    """The questions and what identifies their texts."""

    asked: tuple[Asked, ...]
    sizes: tuple[GroupSize, ...]
    calibration: tuple[str, ...]
    """The calibration people whose slates are judged. The threshold rests on them alone."""
    people: Mapping[str, str]
    """Person id to the hash of the words the judge reads."""
    postings: Mapping[str, tuple[str, str]]
    """Opening id to the content hash and the hash of the text the judge reads."""
    fit_policy: str
    cap: int = CAP
    seed: int = SEED
    waiting: tuple[int, ...] = ()
    """Groups whose policy file did not exist when the plan was drawn."""

    @property
    def cap_bound(self) -> bool:
        return any(row.cut for row in self.sizes)

    def refs(self, one: Asked) -> dict[str, str]:
        content, text = self.postings[one.opening_id]
        return {
            "person": self.people[one.person_id],
            "posting": content,
            "posting_text": text,
            "fit_policy": self.fit_policy,
        }

    def first(self) -> tuple[Asked, ...]:
        """Every question about the people of groups 1 to 4, their slates included.

        Repeats and cues need the grade of the pair they repeat. Whole slates cost no more packs
        than single pairs would, and a removed job does not arrive alone in a pack.
        """
        people = {one.person_id for one in self.asked if one.group in FIRST_GROUPS}
        people |= {one.person_id.split("-")[0] for one in self.asked if one.group == CUE_GROUP}
        return tuple(one for one in self.asked if one.person_id in people)

    def table(self) -> str:
        lines = [f"{'group':42}{'judged':>8}{'cut':>6}{'no text':>9}"]
        by_group = {row.group: row for row in self.sizes}
        for group, name in GROUPS.items():
            row = by_group.get(group, GroupSize(group, 0, 0, 0))
            if group in self.waiting:
                lines.append(f"{group:>2} {name:39}  waits for policies/{SLATES[group][0]}.yaml")
            else:
                lines.append(f"{group:>2} {name:39}{row.kept:>8}{row.cut:>6}{row.no_text:>9}")
        lines.append(f"total: {len(self.asked)} of at most {self.cap}")
        lines.append(f"calibration people: {len(self.calibration)}")
        return "\n".join(lines)

    def to_json(self) -> str:
        head = {
            "calibration_people": list(self.calibration),
            "cap": self.cap,
            "fit_policy": self.fit_policy,
            "groups": [vars(row) for row in self.sizes],
            "people": dict(self.people),
            "postings": {k: list(v) for k, v in self.postings.items()},
            "seed": self.seed,
            "waiting": list(self.waiting),
        }
        rows = ",\n".join(f"  {json.dumps(list(one))}" for one in self.asked)
        text = json.dumps(head, indent=1, sort_keys=True)
        return f'{text[:-2]},\n "questions": [\n{rows}\n ]\n}}\n'

    @classmethod
    def from_json(cls, text: str) -> JudgePlan:
        row: dict[str, Any] = json.loads(text)
        return cls(
            asked=tuple(Asked(*one) for one in row["questions"]),
            sizes=tuple(GroupSize(**one) for one in row["groups"]),
            calibration=tuple(row["calibration_people"]),
            people=row["people"],
            postings={k: (v[0], v[1]) for k, v in row["postings"].items()},
            fit_policy=row["fit_policy"],
            cap=row["cap"],
            seed=row["seed"],
            waiting=tuple(row["waiting"]),
        )


# --------------------------------------------------------------------------------------
# The draw
# --------------------------------------------------------------------------------------


def slate_pairs(world: World, policy: str, people: Iterable[str]) -> set[Pair]:
    """Every job on a slate of these people, whatever the threshold would do with it."""
    ids, openings = world.scene.panel.person_ids, world.scene.corpus.opening_ids
    who = world.scene.panel.indices(people)
    offered = pipeline.slates(world, policy).openings[who]
    row, _, _ = np.nonzero(offered >= 0)
    places = offered[offered >= 0]
    return {
        Pair(ids[int(who[r])], openings[o])
        for r, o in zip(row.tolist(), places.tolist(), strict=True)
    }


def removed_pairs(world: World, people: Iterable[str]) -> set[Pair]:
    """Jobs that were open this week and that a check of the rules in force ruled out."""
    ids, openings = world.scene.panel.person_ids, world.scene.corpus.opening_ids
    who = world.scene.panel.indices(people)
    failed = pipeline.slates(world, "base").stage[who] == engine.CODE["check_fail"]
    found = np.argwhere(failed.any(axis=1)).tolist()
    return {Pair(ids[int(who[r])], openings[o]) for r, o in found}


def _ranked(pairs: Iterable[Pair], seed: int, name: str) -> list[Pair]:
    return sorted(pairs, key=lambda pair: judge_items.rank(seed, name, *pair))


def _cue_pairs(slates: Collection[Pair], variants: Iterable[Variant], seed: int) -> list[Row]:
    """One slate job for each person and cue: another job for each cue while there are enough."""
    of_person: dict[str, list[str]] = {}
    for variant in sorted(variants, key=lambda v: v.variant_id):
        of_person.setdefault(variant.person_id, []).append(variant.variant_id)
    rows = []
    for person_id, variant_ids in of_person.items():
        jobs = _ranked((pair for pair in slates if pair.person_id == person_id), seed, "cue")
        rows += [
            (CUE_GROUP, variant_id, jobs[n % len(jobs)].opening_id)
            for n, variant_id in enumerate(variant_ids)
            if jobs
        ]
    return rows


def lists(
    world: World,
    texts: Texts,
    plainly_bad: Collection[Pair],
    calibration: Sequence[str],
    seed: int,
) -> list[Row]:
    """Groups 3 to 10 as rows for `judge_items.build`. No grade is looked at."""
    people = {"evaluate": world.ids("evaluate"), "calibrate": tuple(calibration)}
    rows: list[Row] = []
    slates: dict[int, set[Pair]] = {}
    for group, (policy, splits) in SLATES.items():
        if policy not in world.policies:
            continue
        ids = [person_id for split in splits for person_id in people[split]]
        slates[group] = slate_pairs(world, policy, ids)
        rows += [(group, *pair) for pair in slates[group]]

    def readable(pairs: Iterable[Pair]) -> set[Pair]:
        return {p for p in pairs if p.person_id in texts.people and p.opening_id in texts.postings}

    removed = _ranked(readable(removed_pairs(world, people["evaluate"])), seed, "removed")
    rows += [(REMOVED_GROUP, *pair) for pair in removed[:REMOVED_COUNT]]
    originals = readable(slates[5]) - set(plainly_bad)
    shown = [v for v in texts.variants if v.person_id in set(people["evaluate"])]
    return rows + _cue_pairs(originals, shown, seed)


def draw(
    world: World,
    texts: Texts,
    fit_policy: str,
    group_1: tuple[Iterable[Row], Mapping[str, str], Mapping[str, PostingText]],
    *,
    cap: int = CAP,
    seed: int = SEED,
    fewer: int = FEWER_CALIBRATION,
) -> JudgePlan:
    """The whole plan. With groups 1 to 8 over the cap, `fewer` calibration people are left."""
    ids, openings = world.scene.panel.person_ids, world.scene.corpus.opening_ids
    bad = {Pair(ids[p], openings[o]) for p, o in np.argwhere(world.plainly_bad).tolist()}
    planted_rows, planted_people, planted_postings = group_1
    people = {**texts.people, **planted_people}
    postings = {**texts.postings, **planted_postings}

    def made(calibration: Sequence[str]) -> JudgeWork:
        rows = [*planted_rows, *lists(world, texts, bad, calibration, seed)]
        return judge_items.build(rows, people, postings, fit_policy, bad, cap=cap, seed=seed)

    calibration = world.ids("calibrate")
    work = made(calibration)
    if any(row.cut for row in work.counts if row.group in NEEDED) and fewer < len(calibration):
        order = sorted(calibration, key=lambda p: judge_items.rank(seed, "calibration", p))
        calibration = tuple(sorted(order[:fewer]))
        work = made(calibration)
    return JudgePlan(
        asked=tuple(work.asked),
        sizes=tuple(GroupSize(r.group, r.kept, r.cut, r.no_text) for r in work.counts),
        calibration=calibration,
        people={p: hash_text(people[p]) for p in sorted({one.person_id for one in work.asked})},
        postings={
            o: (postings[o].content_hash, hash_text(postings[o].text))
            for o in sorted({one.opening_id for one in work.asked})
        },
        fit_policy=hash_text(fit_policy),
        cap=cap,
        seed=seed,
        waiting=tuple(g for g, (policy, _) in SLATES.items() if policy not in world.policies),
    )


# --------------------------------------------------------------------------------------
# Texts, items and answers
# --------------------------------------------------------------------------------------


def load_texts(settings: Settings) -> Texts:
    """Redacted words of everyone, and the postings whose full text is on this disk."""
    colleges = load_colleges(settings.data / "colleges.yaml")
    rows = [Person.model_validate(row) for row in read_jsonl(settings.frozen / "people.jsonl")]
    removed = removed_ids(settings)
    postings = {}
    for opening in read_openings(settings):
        text = raw_text(opening.content_hash, settings)
        if text is not None and opening.opening_id not in removed:
            digest = opening.content_hash
            block = Posting(digest, text, opening.title, opening.location_text).block
            postings[opening.opening_id] = PostingText(digest, block)
    return Texts(
        {row.person_id: person_text(row.turns, row.display_name, colleges) for row in rows},
        postings,
        tuple(Variant(r.person_id, r.variant_of) for r in rows if r.variant_of is not None),
    )


def items(
    plan: JudgePlan,
    people: Mapping[str, str],
    postings: Mapping[str, PostingText],
    fit_policy: str,
    asked: Iterable[Asked] | None = None,
) -> list[WorkItem]:
    """Work items for the plan, or for some of its questions. Every text must be the planned one.

    A posting that is gone from this disk is left out; its pairs stay unlabelled.
    """
    if hash_text(fit_policy) != plan.fit_policy:
        raise PlanProblem(f"{judge_items.POLICY} changed since the plan was drawn; draw it again")
    found = []
    for one in plan.asked if asked is None else asked:
        posting = postings.get(one.opening_id)
        if posting is None:
            continue
        refs = judge_items.judge_refs(people.get(one.person_id, ""), posting, fit_policy)
        if refs != plan.refs(one):
            raise PlanProblem(f"a text of {one.person_id} and {one.opening_id} changed since the plan")  # fmt: skip
        found.append(judge_items.item_of(one, people, postings, fit_policy))
    return found


def answers(
    settings: Settings, plan: JudgePlan, prompt_version: str
) -> dict[Asked, JudgeGradeStored | None]:
    """The recorded grade of every question, from committed files only."""
    store = RecordingStore(settings.fixtures)
    found = {}
    for one in plan.asked:
        row = store.find(
            "judge_fit", fixture_key("judge_fit", prompt_version, plan.refs(one), one.replicate)
        )
        found[one] = None if row is None else JudgeGradeStored.model_validate(row.response)
    return found


def answered(settings: Settings) -> bool:
    return bool(RecordingStore(settings.fixtures).rows("judge_fit"))


def load(settings: Settings) -> JudgePlan:
    path = settings.root / PLAN
    if not path.is_file():
        raise PlanProblem(f"{PLAN} does not exist; run python -m evals.judge_plan draw")
    return JudgePlan.from_json(path.read_text("utf-8"))


def load_judge(settings: Settings) -> Judge | None:
    """Everything the judge answered, sorted by use, or None before any judging."""
    from morning_read.cli import newest_prompt

    if not answered(settings):
        return None
    plan = load(settings)
    found = answers(settings, plan, newest_prompt(settings, "judge_fit"))
    kinds = {posting.pair_id: posting.kind for posting in planted.design(settings).postings}
    judge = from_answers(found, judge_items.load_planted(settings), kinds)
    return replace(judge, calibration=plan.calibration)


def save(settings: Settings, plan: JudgePlan) -> str:
    """Store a plan. With answers already recorded, it may only gain questions."""
    path = settings.root / PLAN
    text = plan.to_json()
    if path.is_file():
        old = JudgePlan.from_json(path.read_text("utf-8"))
        if old.to_json() == text:
            return f"{PLAN} is unchanged"
        if answered(settings):
            _only_grows(old, plan)
    elif answered(settings):
        raise PlanProblem("the judge has answered already, so a first plan would come too late")
    write_file(path, text)
    return f"wrote {PLAN}; commit it before any pack goes out"


def _only_grows(old: JudgePlan, new: JudgePlan) -> None:
    kept = {one[1:]: new.refs(one) for one in new.asked}
    if old.calibration != new.calibration or any(
        kept.get(one[1:]) != old.refs(one) for one in old.asked
    ):
        raise PlanProblem("the judge has answered already; this draw would drop or change questions")  # fmt: skip


# --------------------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------------------


def draw_recorded(settings: Settings) -> JudgePlan:
    pairs = judge_items.load_planted(settings)
    if not pairs:
        raise PlanProblem(f"{PLANTED} does not exist")
    world = pipeline.load_world(settings, ("dev", "calibrate", "evaluate"))
    return draw(
        world, load_texts(settings), judge_items.load_policy(settings),
        judge_items.planted_inputs(pairs),
    )  # fmt: skip


def write_work(settings: Settings, *, first: bool = False) -> str:
    """Hand the planned questions to `mr packs`. The plan must be in git."""
    plan = load(settings)
    scored_commit(settings.root, [PLAN, str(judge_items.POLICY), str(PLANTED)])
    texts = load_texts(settings)
    _, people, postings = judge_items.planted_inputs(judge_items.load_planted(settings))
    asked = plan.first() if first else plan.asked
    made = items(
        plan, {**texts.people, **people}, {**texts.postings, **postings},
        judge_items.load_policy(settings), asked,
    )  # fmt: skip
    write_items(settings, "judge_fit", made)
    return f"{len(made)} of {len(plan.asked)} questions ready for mr packs; {len(asked) - len(made)} without a text"  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan what the judge grades.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("draw", help="draw the plan and store it")
    ready = commands.add_parser("items", help="write the questions for mr packs")
    ready.add_argument("--first", action="store_true", help="groups 1 to 4 and their slates only")
    asked = parser.parse_args(argv)
    settings = load_settings()
    try:
        if asked.command == "draw":
            plan = draw_recorded(settings)
            print(plan.table())
            print(save(settings, plan))
        else:
            print(write_work(settings, first=asked.first))
    except (NotReady, Uncommitted, pipeline.NotFrozen, FileNotFoundError) as error:
        print(f"not ready: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
