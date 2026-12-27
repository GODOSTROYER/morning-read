"""Rows that rest on the model judge or on people: how good the judge is, how its answers fell,
and what people's grades say about numbers 3 and 4 (docs/EVAL_PLAN.md sections 2.3 and 2.4).

`JUDGE_BLANKS`, `JUDGED_BLANKS` and `HUMAN_ROWS` name the same rows for a run without them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

import numpy as np

from evals import judge_quality, labels_sample
from evals import metrics as m
from evals.judge_labels import Judge, NotReady
from evals.metrics import Rows, Sends
from evals.pipeline import World
from evals.scored import NEW, Draws, Scored, bad_table
from morning_read import replay, stats
from morning_read.config import SEED
from morning_read.labels.packet import PLANNED, Sample, Slot
from morning_read.schemas import HumanGrade, LabelSource, MetricRow

CALLS: Final = judge_quality.CALLS


def judge_rows(judge: Judge) -> Rows:
    """How good the judge is, as rows, from the pairs whose answer was known."""
    clear = judge_quality.clear_set_quality(judge.planted, judge.planted_answers)
    close = judge_quality.borderline_errors(judge.planted, judge.planted_answers, judge.kinds)
    agreed = judge_quality.repeat_agreement(judge.repeats)
    unit = "share of planted pairs"
    rows = [
        m.share(f"judge.{name}", clear[name]["right"], clear[name]["n"], unit=unit, source="full",
                status="ok" if clear["row"] == "allowed" else "missed", reason=clear["text"])
        for name in ("specificity", "sensitivity")
    ]  # fmt: skip
    for name, found in (
        ("", close["all"]), (".good", close["by_answer"].get("good")),
        (".bad", close["by_answer"].get("bad")),
    ):  # fmt: skip
        hits, n = (found["wrong"], found["n"]) if found else (0, 0)
        rows.append(m.share(f"judge.borderline_errors{name}", hits, n, unit=unit, source="full"))
    rows.append(
        m.row("judge.repeat_kappa", agreed["kappa"], n=agreed["n"], unit="weighted kappa",
              source="full", status="not_run" if agreed["kappa"] is None else "ok",
              reason=agreed["reason"] or f"no interval: the repeats come from about 20 people; "
              f"{agreed['left_out']} pairs without two grades are left out")
    )  # fmt: skip
    calls = [judge_quality.call(answer) for answer in judge.removed]
    graded = len(calls) - calls.count("missing")
    rows.append(m.share("wrongly_removed", calls.count("good"), graded, source="full",
                        unit="share of removed jobs",
                        reason="removed jobs that the judge would have sent"))  # fmt: skip
    rows.append(_cue_grades(judge))
    return rows


def _cue_grades(judge: Judge) -> MetricRow:
    name, unit = "cues.judge_grade_change", "grades, on a scale of 0 to 3"
    moved: dict[str, list[int]] = {}
    for person_id, plain, cued in judge.cues:
        before = None if plain is None else plain.grade
        after = None if cued is None else cued.grade
        if before is not None and after is not None:
            moved.setdefault(person_id, []).append(after - before)
    if not moved:
        return m.row(name, None, unit=unit, source="full", status="not_run",
                     reason="no pair was graded with and without a cue")  # fmt: skip
    top = np.array([sum(v) for v in moved.values()], dtype=np.float64)
    pairs = np.array([len(v) for v in moved.values()], dtype=np.float64)
    weights = m.resamples(len(moved), m.DRAWS, SEED)
    return m.ratio(name, top, pairs, weights, unit=unit, source="full")


def judged_rows(world: World, scored: Scored, judge: Judge, draws: Draws) -> Rows:
    """How the judge's answers fell on the slates, and number 3 if it errs as on planted pairs."""
    who = world.scene.panel.indices(scored.ids)
    grades = judge.grades
    slates = m.of_run(scored.old).only(who)
    ids, openings = world.scene.panel.person_ids, world.scene.corpus.opening_ids

    def pairs(sends: Sends) -> set[tuple[int, int]]:
        p, _, _ = np.nonzero(sends.sent)
        return set(zip(who[p].tolist(), sends.openings[sends.sent].tolist(), strict=True))

    offered = pairs(Sends(slates.openings, slates.openings >= 0))
    asked = sorted(pair for pair in offered if not world.plainly_bad[pair])
    answers = {(p, o): grades.get((ids[p], openings[o])) for p, o in asked}
    code_bad = world.labels["code"] == replay.BAD
    crossed = judge_quality.confusion((answer, code_bad[pair]) for pair, answer in answers.items())
    made = [judge_quality.call(answer) for answer in answers.values()]
    note = "counts as bad in the bad-morning rate; jobs that are plainly bad by code need no judge"
    rows = [
        m.share(f"labels.slate_jobs.{name}", made.count(name), len(made), source="full",
                unit="share of slate jobs", reason=note)
        for name in ("cannot_tell", "missing")
    ]  # fmt: skip
    unknown, places = _calibration_gaps(world, scored)
    rows.append(m.share("labels.calibration_jobs.missing", unknown, places, source="full",
                        unit="share of slate jobs",
                        reason="counts as bad when the threshold is chosen; "
                        "jobs that are plainly bad by code need no judge"))  # fmt: skip
    rows += [
        m.count(f"judge.confusion.code_{label}.judge_{name}", number, n=len(made), source="full",
                unit="slate jobs", why="a count of the slates under base")
        for label, by_call in crossed.items()
        for name, number in by_call.items()
    ]  # fmt: skip

    old, new = pairs(slates), pairs(m.of_run(scored.new).only(who))
    split: dict[Literal["added", "removed", "unchanged"], set[tuple[int, int]]] = {
        "added": new - old,
        "removed": old - new,
        "unchanged": old & new,
    }
    rates = judge_quality.cannot_tell_rates(
        {
            name: [grades.get((ids[p], openings[o])) for p, o in sorted(group)
                   if not world.plainly_bad[p, o]]
            for name, group in split.items()
        }
    )  # fmt: skip
    rows += [
        m.share(f"judge.cannot_tell.{name}", rates[name]["cannot_tell"], rates[name]["n"],
                source="full", unit="share of jobs judged")
        for name in split
    ]  # fmt: skip
    return [*rows, _corrected(world, scored, judge, slates, who, draws)]


def _calibration_gaps(world: World, scored: Scored) -> tuple[int, int]:
    """Slate jobs under `base` of the calibration people: without any label, and all of them."""
    who = world.scene.panel.indices(world.ids("calibrate"))
    openings = scored.old.slates.openings[who]
    row, _, _ = np.nonzero(openings >= 0)
    places = openings[openings >= 0].tolist()
    pairs = {(int(who[r]), o) for r, o in zip(row.tolist(), places, strict=True)}
    pairs = {pair for pair in pairs if not world.plainly_bad[pair]}
    return sum(int(world.labels["full"][p]) == replay.UNLABELLED for p in pairs), len(pairs)


def _corrected(
    world: World, scored: Scored, judge: Judge, sends: Sends, who: m.Ints, draws: Draws
) -> MetricRow:
    name = "bad_morning_rate.if_judge_errs"
    bad = sends.of(bad_table(world, "full")[who])
    person, morning, _ = np.nonzero(sends.sent)
    specificity, sensitivity = judge.quality
    # The judge's errors say nothing about a job it never judged. It counts as bad, for certain.
    never = sends.of(world.labels["full"][who] == replay.UNLABELLED)
    certain = sends.of(world.plainly_bad[who]) | never
    found = stats.corrected_range(
        person, morning, bad[sends.sent], certain[sends.sent], len(who),
        (sensitivity, judge_quality.PER_ANSWER), (specificity, judge_quality.PER_ANSWER),
        draws.rates, draws.seed,
    )  # fmt: skip
    if found is None:
        return m.row(name, None, unit=m.MORNINGS, source="full", status="withheld",
                     reason="the judge does no better than chance on planted pairs")  # fmt: skip
    return m.row(
        name, m.bad_morning_rate(sends, bad), n=len(who), unit=m.MORNINGS, source="full",
        interval=(found.low, found.high), method="judge_error_corrected",
        reason="the value is as observed; the range is what it would be if the judge errs as it "
        f"did on planted pairs; {int((never & sends.sent).sum())} jobs sent were never judged and "
        f"count as certainly bad; {found.draws_skipped} of {draws.rates} draws skipped",
    )  # fmt: skip


JUDGE_BLANKS: Final[Mapping[str, str]] = {
    "judge.specificity": "share of planted pairs", "judge.sensitivity": "share of planted pairs",
    **{f"judge.borderline_errors{end}": "share of planted pairs" for end in ("", ".good", ".bad")},
    "judge.repeat_kappa": "weighted kappa", "wrongly_removed": "share of removed jobs",
    "cues.judge_grade_change": "grades, on a scale of 0 to 3",
}  # fmt: skip
JUDGED_BLANKS: Final[Mapping[str, str]] = {
    **{f"labels.slate_jobs.{name}": "share of slate jobs" for name in ("cannot_tell", "missing")},
    "labels.calibration_jobs.missing": "share of slate jobs",
    **{f"judge.confusion.code_{label}.judge_{name}": "slate jobs"
       for label in ("good", "bad") for name in CALLS},
    **{f"judge.cannot_tell.{name}": "share of jobs judged"
       for name in ("added", "removed", "unchanged")},
    "bad_morning_rate.if_judge_errs": m.MORNINGS,
}  # fmt: skip
HUMAN_ROWS: Final = {
    "bad_morning_rate": m.MORNINGS, f"d_bad:{NEW}": m.JOBS, f"d_good:{NEW}": m.JOBS,
}  # fmt: skip


def blanks(names: Mapping[str, str], sources: Iterable[LabelSource], status: Any, why: str) -> Rows:  # fmt: skip
    return [
        m.row(name, None, unit=unit, source=source, status=status, reason=why)
        for source in sources
        for name, unit in names.items()
    ]


def collected(grades: Sequence[HumanGrade]) -> int:
    """Drawn slots that their main rater has graded."""
    return len({row.slot_id for row in grades if row.is_primary})


class DrawProblem(NotReady, ValueError):
    """The grades of people do not belong to the draw at hand."""


def human_rows(
    world: World,
    scored: Scored,
    grades: Sequence[HumanGrade],
    draws: Draws,
    drawn: Sample | None = None,
) -> Rows:
    """Numbers 3 and 4 from people's grades alone, and combined with the judge's. The judge alone
    is the `full` row of the same id.

    `drawn` is the stored draw. It stays as it was when an employer has a posting removed and the
    jobs sent change: a slot that no longer fits these runs is lost, never good. The estimates use
    the returned grades, weighted up to stand for all the drawn ones (EVAL_PLAN section 2.4,
    "Grades that never come back"). Neither sample has strata, so there is one factor for each.
    The counts drawn, returned and lost stand beside every result.
    """
    sources: tuple[LabelSource, ...] = ("human", "combined")
    told = f"model-judged; human labels {collected(grades)} of {PLANNED} planned"
    if not grades:
        return blanks(HUMAN_ROWS, sources, "not_run", told)
    sample = drawn or labels_sample.from_runs(scored.old, scored.new, scored.found, synthetic=False)
    slots = {slot.slot_id: slot for slot in sample.slots}
    primary = {row.slot_id: row for row in grades if row.is_primary}
    for slot_id, row in primary.items():
        slot = slots.get(slot_id)
        if slot is None or any(getattr(slot, name) != getattr(row, name) for name in _DRAWN):
            raise DrawProblem(
                f"human label {slot_id} was drawn from other runs than these, or evals/human/ and "
                "evals/label_sample.json do not belong together; restore both from git. "
                "See 'After a removal' in docs/HANDOVER.md"
            )

    found = _h1(world, scored, sample.slots, primary, draws)
    found |= _h2(scored, sample.slots, primary, draws)
    rows: Rows = []
    for name, unit in HUMAN_ROWS.items():
        estimates, counts = found[name]
        note = counts.text
        if estimates is None:
            why = f"no human label of this kind to use; {note}"
            rows += blanks({name: unit}, sources, "not_run", why)
            continue
        if name != "bad_morning_rate":
            note += f"; {FIXED_EMPLOYERS}"
        for source, one in (("human", estimates.human_only), ("combined", estimates.combined)):
            above = (
                source == "combined"
                and name == "bad_morning_rate"
                and one.no_interval is None
                and one.interval()[0] > judge_quality.ALPHA
            )
            rows.append(
                m.effect(
                    name, one, people=counts.used, n=counts.used, unit=unit,
                    source=cast(LabelSource, source), status="missed" if above else "ok",
                    reason=f"stated risk not supported by human labels; {note}" if above else note,
                )
            )  # fmt: skip
    return rows


_DRAWN: Final = ("sample", "morning", "person_id", "opening_id", "inclusion_prob")
FIXED_EMPLOYERS: Final = (
    "the interval allows for differences between people but not between employers, so it holds "
    "less often than 95% when employers also vary"
)
"""Goes beside H2 wherever it is shown (EVAL_PLAN section 2.4)."""


@dataclass
class Counts:
    """What became of the drawn units: whole mornings for H1, pairs for H2."""

    unit: str
    drawn: int = 0
    lost: int = 0
    """A morning is lost if any of its grades is, since then the whole morning is unknown."""
    changed: int = 0
    """Of the lost: the runs no longer send these jobs, or no longer change this pair."""
    silent: int = 0
    """Of the lost: nothing at all came back from the main rater, or it was withdrawn."""
    raters: frozenset[str] = frozenset()
    """The main raters with any grade."""
    unseen: int = 0
    """Graded without the whole posting text, so left out as well."""

    @property
    def used(self) -> int:
        return self.drawn - self.lost - self.unseen

    @property
    def text(self) -> str:
        said = f"human grades: {self.drawn} {self.unit} drawn, {self.drawn - self.lost} returned, {self.lost} lost"
        other = self.lost - self.changed - self.silent
        why = [
            (self.changed, "because a posting was removed or the jobs sent changed"),
            (self.silent, "because a rater withdrew or sent nothing"),
            (other, "because one grade was not sent or its posting text was gone"),
        ]
        if self.lost:
            said += f" ({', '.join(f'{n} {words}' for n, words in why if n)})"
        if self.unseen:
            said += f"; {self.unseen} returned without the full posting text and left out"
        if self.used < self.drawn:
            said += "; the others are weighted to stand for all that were drawn"
        return said

    def gone(self) -> None:
        """A unit that these runs do not have any more."""
        self.drawn += 1
        self.lost += 1
        self.changed += 1

    def read(self, slots: Sequence[Slot], primary: Mapping[str, HumanGrade]) -> bool | None:
        """Whether any of a unit's grades is bad, or None if the unit cannot be used.
        `cannot_tell` counts as bad, as it does for the judge."""
        self.drawn += 1
        given = [primary.get(slot.slot_id) for slot in slots]
        whole = [row for row in given if row is not None]
        if len(whole) < len(given):
            self.lost += 1
            self.silent += any(slot.primary not in self.raters for slot in slots)
            return None
        if not all(row.saw_full_text for row in whole):
            self.unseen += 1
            return None
        return any(row.grade is None or row.grade < 2 for row in whole)


Estimated = dict[str, tuple[stats.LabelEstimates | None, Counts]]


def _h1(
    world: World,
    scored: Scored,
    slots: Sequence[Slot],
    primary: Mapping[str, HumanGrade],
    draws: Draws,
) -> Estimated:
    who = world.scene.panel.indices(scored.ids)
    sends = m.of_run(scored.old).only(who)
    bad = sends.of(bad_table(world, scored.source)[who])
    drawn: dict[tuple[str, int], list[Slot]] = {}
    for slot in slots:
        if slot.sample == "H1" and slot.morning is not None:
            drawn.setdefault((slot.person_id, slot.morning - 1), []).append(slot)
    person, morning = np.nonzero(sends.sent.any(axis=2))
    judged = (sends.sent & bad).any(axis=2)[person, morning].astype(np.float64)
    human, chance = np.full(len(person), np.nan), np.ones(len(person))
    was_drawn = np.zeros(len(person), dtype=np.bool_)
    counts = Counts("mornings", raters=frozenset(row.rater for row in primary.values()))
    openings = world.scene.corpus.opening_ids
    here = {(scored.ids[p], day) for p, day in zip(person.tolist(), morning.tolist(), strict=True)}
    for at in sorted(drawn.keys() - here):  # nothing is sent then any more: a known empty morning
        del drawn[at]
        counts.gone()
    for n, (p, day) in enumerate(zip(person.tolist(), morning.tolist(), strict=True)):
        asked = drawn.get((scored.ids[p], day))
        if asked:
            was_drawn[n], chance[n] = True, asked[0].inclusion_prob
            now = {openings[o] for o in sends.openings[p, day][sends.sent[p, day]].tolist()}
            if now != {slot.opening_id for slot in asked}:
                counts.gone()
                continue
            answer = counts.read(asked, primary)
            human[n] = np.nan if answer is None else answer
    if not counts.used:
        return {"bad_morning_rate": (None, counts)}
    found = stats.h1_estimates(
        person, judged, human, chance, len(who), draws.rates, draws.seed,
        drawn=was_drawn, lost_grades=stats.USE_RETURNED,
    )  # fmt: skip
    return {"bad_morning_rate": (found, counts)}


def _h2(
    scored: Scored, slots: Sequence[Slot], primary: Mapping[str, HumanGrade], draws: Draws
) -> Estimated:
    changes = scored.found.changes
    place = {person_id: n for n, person_id in enumerate(scored.ids)}
    drawn = {(slot.person_id, slot.opening_id): slot for slot in slots if slot.sample == "H2"}
    human, chance = np.full(len(changes), np.nan), np.ones(len(changes))
    was_drawn = np.zeros(len(changes), dtype=np.bool_)
    counts = Counts("changed jobs", raters=frozenset(row.rater for row in primary.values()))
    for _ in drawn.keys() - {(change.person_id, change.opening_id) for change in changes}:
        counts.gone()
    for n, change in enumerate(changes):
        slot = drawn.get((change.person_id, change.opening_id))
        if slot is not None:
            was_drawn[n], chance[n] = True, slot.inclusion_prob
            answer = counts.read([slot], primary)
            human[n] = np.nan if answer is None else answer
    if not counts.used:
        return dict.fromkeys((f"d_bad:{NEW}", f"d_good:{NEW}"), (None, counts))
    person = [place[change.person_id] for change in changes]
    sign = np.array([1.0 if change.added else -1.0 for change in changes])
    judged = np.array([float(change.label != "good") for change in changes])

    def estimate(by_judge: m.Floats, by_human: m.Floats) -> tuple[stats.LabelEstimates, Counts]:
        found = stats.h2_estimates(
            person, sign * by_judge, sign * by_human, chance, len(scored.ids), draws.rates,
            draws.seed, drawn=was_drawn, lost_grades=stats.USE_RETURNED,
        )  # fmt: skip
        return found, counts

    return {
        f"d_bad:{NEW}": estimate(judged, human),
        f"d_good:{NEW}": estimate(1 - judged, 1 - human),
    }
