"""Compares two runs over the same people and mornings (docs/EVAL_PLAN.md section 5).

The fixed comparison sets the verdict: both runs use the old policy's threshold. The caller makes
the runs, supplies the labels and the rule, and counts rule breaks. The recalibrated comparison
gives each policy its own threshold and never has a verdict.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final, Literal

import numpy as np
import numpy.typing as npt

from morning_read import engine, stats
from morning_read.stats import Effect

Floats = npt.NDArray[np.float64]
Bools = npt.NDArray[np.bool_]
Ints = npt.NDArray[np.int64]
Labels = npt.NDArray[np.int8]
"""`[people, openings]` of the whole panel, with the codes below."""

GOOD: Final = 0
BAD: Final = 1
CANNOT_TELL: Final = 2
UNLABELLED: Final = -1
CODES: Final[Mapping[str, int]] = {"good": GOOD, "bad": BAD, "cannot_tell": CANNOT_TELL}


def label_table(scene: engine.Scene, labels: Mapping[tuple[str, str], str]) -> Labels:
    """From `(person_id, opening_id)` to `good`, `bad` or `cannot_tell`. The rest is unlabelled."""
    people, openings = scene.panel.index_of, scene.corpus.index_of
    table = np.full((len(people), len(openings)), UNLABELLED, dtype=np.int8)
    for (person_id, opening_id), label in labels.items():
        table[people[person_id], openings[opening_id]] = CODES[label]
    return table


# --------------------------------------------------------------------------------------
# The fixed comparison
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    """One opening sent to one person by one run and not by the other."""

    person_id: str
    opening_id: str
    added: bool
    """Sent by the new policy only. Otherwise by the old one only."""
    morning: int
    """When it was sent, 1 to 5."""
    label: Literal["good", "bad", "cannot_tell", "unlabelled"]


@dataclass(frozen=True, eq=False)
class Version:
    """Effects under one coding of uncertain labels. Rows are the compared people."""

    cannot_tell: str | None
    unlabelled: str | None
    d_bad: Effect
    d_good: Effect
    d_empty3: Effect
    bad_morning_new: Effect
    bad_morning_old: Effect
    bad_by_company: Floats
    """`[people, companies]`, new minus old. All companies in the corpus are included."""
    good_by_company: Floats
    bad_by_morning: Floats
    good_by_morning: Floats

    @property
    def d_bad_without_one_company(self) -> tuple[float, float]:
        return stats.leave_one_company_out(self.bad_by_company)

    @property
    def d_good_without_one_company(self) -> tuple[float, float]:
        return stats.leave_one_company_out(self.good_by_company)

    @property
    def d_bad_without_one_morning(self) -> tuple[float, float]:
        return stats.leave_one_morning_out(self.bad_by_morning)

    @property
    def d_good_without_one_morning(self) -> tuple[float, float]:
        return stats.leave_one_morning_out(self.good_by_morning)

    def inputs(self) -> stats.VersionInputs:
        return stats.VersionInputs(
            self.d_bad, self.d_good, self.d_empty3, self.bad_morning_new.estimate,
            self.bad_morning_old.estimate, self.cannot_tell, self.unlabelled,
        )  # fmt: skip


@dataclass(frozen=True, eq=False)
class Comparison:
    person_ids: tuple[str, ...]
    label_source: str
    changes: tuple[Change, ...]
    label_coverage: float
    """Share of changed pairs that carry a label. `cannot_tell` is a label. 1 if none changed."""
    unlabelled_changes: int
    rule_breaks: int | None
    """None if the caller did not count them, which only an exploratory comparison may do."""
    versions: tuple[Version, ...]
    verdict: stats.Verdict | None
    """None for an exploratory comparison."""

    def secondary_inputs(self) -> stats.SecondaryInputs:
        """For `stats.secondary_results`, which needs all secondary policies at once."""
        if self.rule_breaks is None:
            raise ValueError("a verdict needs rule_breaks")
        return stats.SecondaryInputs(
            self.rule_breaks,
            self.label_source,
            self.label_coverage,
            [version.inputs() for version in self.versions],
        )


def compare(
    old: engine.Run,
    new: engine.Run,
    labels: Labels,
    *,
    label_source: str,
    rule: Mapping[str, Any] | None,
    seed: int,
    rule_breaks: int | None = None,
    person_ids: Iterable[str] | None = None,
    draws: int | None = None,
) -> Comparison:
    """What changes for `person_ids`, or for everyone, when `new` replaces `old`.

    `rule` is the content of the verdict rule file, or None for an exploratory comparison, which
    gets effects and no verdict. `rule_breaks` counts sends of the new policy that break a rule, and
    a verdict cannot do without it.
    A verdict also needs one threshold for both runs, the old policy's. Only a planted override may
    replace it.
    Uncertain labels are coded each way the rule asks for. An unlabelled job that both runs sent
    counts as bad in both.
    """
    scene = old.slates.scene
    people, openings = scene.panel.person_ids, scene.corpus.opening_ids
    _same_world(old.slates, new.slates, labels)
    if rule is not None and new.lam != _from_old_threshold(old, new):
        raise ValueError("a verdict needs the old policy's threshold in both runs")
    if rule is not None and rule_breaks is None:
        raise ValueError("a verdict needs rule_breaks, the number of sends that break a rule")
    chosen = _once(people if person_ids is None else person_ids)
    who = scene.panel.indices(chosen)
    if not len(who):
        raise ValueError("nobody to compare")
    draws = draws or (rule["intervals"]["draws"] if rule else 10_000)

    first_old, first_new, label = old.first_sent[who], new.first_sent[who], labels[who]
    added = (first_new >= 0) & (first_old < 0)
    removed = (first_old >= 0) & (first_new < 0)
    moved = added | removed
    missing = int((moved & (label == UNLABELLED)).sum())
    total = int(moved.sum())
    coverage = 1.0 if total == 0 else 1.0 - missing / total

    codings: list[tuple[str | None, str | None]] = [(None, None)]
    if rule is not None:
        codings = stats.required_versions(rule, label_source, coverage)
    weights = _people_counts(len(who), draws, seed)
    companies = _company_counts(len(scene.corpus.companies), draws, seed)
    versions = tuple(
        _version(old, new, who, label, added, removed, coding, weights, companies)
        for coding in codings
    )
    verdict = None
    if rule is not None and rule_breaks is not None:
        floor = rule["label_coverage_floor"]
        verdict = stats.verdict(
            rule,
            changed_openings=total,
            rule_breaks=rule_breaks,
            label_source=label_source,
            label_coverage=coverage,
            versions=[v.inputs() for v in versions] if coverage >= floor else [],
        )
    names = {code: name for name, code in CODES.items()} | {UNLABELLED: "unlabelled"}
    changes = tuple(
        Change(
            chosen[row], openings[o], bool(added[row, o]),
            int(max(first_old[row, o], first_new[row, o])) + 1, names[int(label[row, o])],  # type: ignore[arg-type]
        )
        for row, o in np.argwhere(moved).tolist()
    )  # fmt: skip
    return Comparison(
        chosen, label_source, changes, coverage, missing, rule_breaks, versions, verdict
    )


def _same_world(old: engine.Slates, new: engine.Slates, labels: Labels) -> None:
    worlds = [(s.scene.panel.person_ids, s.scene.corpus.opening_ids) for s in (old, new)]
    left, right = old.scene.corpus, new.scene.corpus
    # A fields hook can change readers' interpretations, but not the underlying postings.
    if (
        worlds[0] != worlds[1]
        or old.scene.panel.input_hash != new.scene.panel.input_hash
        or left.openings != right.openings
        or left.dates != right.dates
        or not np.array_equal(left.live, right.live)
    ):
        raise ValueError("both runs need the same people and openings")
    if labels.shape != tuple(map(len, worlds[0])):
        raise ValueError("labels must be [people, openings] of the whole panel")


def _from_old_threshold(old: engine.Run, new: engine.Run) -> float | None:
    """The threshold the new run has if it started from the old run's one. A planted override
    may replace it, and that is the change being judged; any other difference is refused."""
    override = new.slates.transforms.lambda_override
    return old.lam if override is None else override(old.lam)


def _once(person_ids: Iterable[str]) -> tuple[str, ...]:
    chosen = tuple(person_ids)
    if len(set(chosen)) != len(chosen):
        raise ValueError("a person is listed twice")
    return chosen


@lru_cache(maxsize=4)
def _people_counts(n: int, draws: int, seed: int) -> Floats:
    counts = stats.resample_counts(n, draws, (seed, 0))
    counts.setflags(write=False)
    return counts


@lru_cache(maxsize=4)
def _company_counts(n: int, draws: int, seed: int) -> Floats:
    counts = stats.resample_counts(n, draws, (seed, 1))
    counts.setflags(write=False)
    return counts


def coded_bad(
    label: Labels, added: Bools, removed: Bools, coding: tuple[str | None, str | None]
) -> Bools:
    """Which pairs count as bad under one coding. "worst" is worst for the new policy: what it
    added was bad and what it dropped was good."""
    cannot_tell, unlabelled = coding
    bad: Bools = np.isin(label, (BAD, UNLABELLED))
    if cannot_tell != "good":
        bad |= label == CANNOT_TELL
    if unlabelled is not None:
        missing = label == UNLABELLED
        good_now = removed if unlabelled == "worst" else added
        bad &= ~(missing & good_now)
    return bad


def _version(
    old: engine.Run,
    new: engine.Run,
    who: Ints,
    label: Labels,
    added: Bools,
    removed: Bools,
    coding: tuple[str | None, str | None],
    people: Floats,
    companies: Floats,
) -> Version:
    corpus = old.slates.scene.corpus
    bad = coded_bad(label, added, removed, coding)
    change = added.astype(np.float64) - removed
    at_company = np.eye(len(corpus.companies))[corpus.company_of]
    first = np.maximum(old.first_sent[who], new.first_sent[who])

    def split(counted: Bools) -> tuple[Floats, Floats]:
        signed = np.where(counted, change, 0.0)
        by_morning = [
            np.where(first == m, signed, 0.0).sum(axis=1) for m in range(old.sent.shape[1])
        ]
        return signed @ at_company, np.stack(by_morning, axis=1)

    bad_by_company, bad_by_morning = split(bad)
    good_by_company, good_by_morning = split(~bad)

    def streak(result: engine.Run) -> Floats:
        return stats.empty_streak(result.sent[who].sum(axis=2)).astype(np.float64)

    def bad_mornings(result: engine.Run) -> Effect:
        slots = result.slates.openings[who]
        rows = np.arange(len(who))[:, None, None]
        hit = result.sent[who] & bad[rows, np.maximum(slots, 0)]
        return stats.bootstrap_people(hit.any(axis=2).mean(axis=1), people)

    return Version(
        coding[0], coding[1],
        stats.wider_bootstrap(bad_by_company, people, companies),
        stats.wider_bootstrap(good_by_company, people, companies),
        stats.bootstrap_people(streak(new) - streak(old), people),
        bad_mornings(new), bad_mornings(old),
        bad_by_company, good_by_company, bad_by_morning, good_by_morning,
    )  # fmt: skip


# --------------------------------------------------------------------------------------
# The recalibrated comparison
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Recalibrated:
    old_lambda: float | None
    new_lambda: float | None
    """The threshold in use, after an override. None holds everything."""
    d_bad: Effect
    d_good: Effect


def recalibrated(
    old: engine.Slates,
    new: engine.Slates,
    labels: Labels,
    *,
    calibrate: Sequence[str],
    evaluate: Sequence[str],
    seed: int,
    draws: int = 2000,
) -> Recalibrated:
    """Both policies choose their own threshold on the calibration people, in every draw again.

    `cannot_tell` and unlabelled count as bad, as they do in calibration.
    """
    alpha = old.policy.gate.alpha
    if new.policy.gate.alpha != alpha:
        raise ValueError("both policies need the same stated risk")
    if set(calibrate) & set(evaluate):
        raise ValueError("a person is in both groups")
    _same_world(old, new, labels)
    indices = old.scene.panel.indices
    cal, who = indices(_once(calibrate)), indices(_once(evaluate))
    bad = labels != GOOD
    old_loss, old_at, old_lams = _curves(old, bad, cal, who)
    new_loss, new_at, new_lams = _curves(new, bad, cal, who)
    outcomes = {name: (old_at[name], new_at[name]) for name in ("d_bad", "d_good")}
    found = stats.nested_bootstrap(old_loss, new_loss, outcomes, alpha, draws, seed)
    return Recalibrated(
        old_lams[found.old_index] if found.old_index >= 0 else None,
        new_lams[found.new_index] if found.new_index >= 0 else None,
        found.effects["d_bad"],
        found.effects["d_good"],
    )


def _curves(
    slates: engine.Slates, bad: Bools, cal: Ints, who: Ints
) -> tuple[Floats, dict[str, Floats], list[float | None]]:
    """Calibration losses, distinct openings sent in the week, and the threshold in use, each at
    every grid point."""
    grid: list[float | None] = [float(lam) for lam in engine.GRID]
    loss = engine.losses(slates, bad, cal)
    override = slates.transforms.lambda_override
    if override is not None:
        given = [override(lam) for lam in grid]
        if override(None) is not None:
            # "Hold everything" is not a grid point, so it can only be replaced by a threshold
            # that is the same everywhere. Then the choice does not matter: always take the last.
            if len({*given, override(None)}) > 1:
                raise ValueError("an override of `None` must give the same threshold everywhere")
            loss = np.zeros_like(loss)
        grid = given
    # The lowest risk at which each opening was offered decides when it is first sent. What the
    # policy withholds at random is never sent, whatever the threshold.
    lowest = np.full(bad.shape, np.inf)
    offered = slates.openings >= 0
    p, m, slot = np.nonzero(offered & ~engine.held_at_random(slates, offered))
    np.minimum.at(lowest, (p, slates.openings[p, m, slot]), slates.risks[p, m, slot])
    rows, openings = np.nonzero(np.isfinite(lowest[who]))
    risk, is_bad = lowest[who][rows, openings], bad[who][rows, openings]
    counts = {}
    for name, counted in (("d_bad", is_bad), ("d_good", ~is_bad)):
        table = np.zeros((len(who), len(grid)))
        for column, lam in enumerate(grid):
            if lam is not None:
                sent = counted & (risk <= lam)
                table[:, column] = np.bincount(rows[sent], minlength=len(who))
        counts[name] = table
    return loss, counts, grid


# --------------------------------------------------------------------------------------
# Loss by stage
# --------------------------------------------------------------------------------------


def losses_by_stage(
    result: engine.Run, good: Bools, person_ids: Iterable[str] | None = None
) -> dict[str, int]:
    """Good pairs available in the week and never sent, by the furthest stage each one reached.

    `good` is `[people, openings]` of the whole panel. Every such pair is in exactly one stage.
    """
    scene = result.slates.scene
    who = scene.panel.indices(scene.panel.person_ids if person_ids is None else person_ids)
    stage = result.week_stage[who]
    lost = stage[good[who] & (stage != engine.CODE["sent"]) & (stage != engine.CODE["not_live"])]
    counts = np.bincount(lost, minlength=len(engine.STAGES)).tolist()
    return {
        name: counts[code] for name, code in engine.CODE.items() if name not in ("not_live", "sent")
    }
