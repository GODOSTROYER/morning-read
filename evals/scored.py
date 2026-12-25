"""One comparison with `base`, scored with one label source: what the rows of the report rest on."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import partial
from typing import Final

import numpy as np

from evals import metrics as m
from evals import pipeline
from evals.pipeline import World
from morning_read import engine, replay
from morning_read.config import SEED
from morning_read.schemas import LabelSource

OLD: Final = "base"
NEW: Final = "stretch-1y"
"""The one primary comparison. `evals.secondary` compares the other policies."""


@dataclass(frozen=True, eq=False)
class Scored:
    """One comparison with `base`, with one label source, on some people."""

    source: LabelSource
    ids: tuple[str, ...]
    old: engine.Run
    new: engine.Run
    found: replay.Comparison
    again: replay.Recalibrated
    cutoff: float
    """The similarity cut-off, chosen on calibration people."""
    policy: str = NEW
    readings: tuple[replay.Version, ...] = ()
    """The effects for each way to read uncertain labels: those of the verdict, or, when too few
    changed jobs have a label for one, the same ways worked out for display alone."""

    @property
    def cautious(self) -> replay.Version:
        """The reading that is worst for the new policy. A changed job is either bad or good, so
        the most added bad jobs and the fewest added good ones come from the same reading."""
        return max(self.readings, key=lambda version: version.d_bad.estimate)

    @property
    def worst_mornings(self) -> replay.Version:
        """The reading with the most bad mornings under the new policy."""
        return max(self.readings, key=lambda version: version.bad_morning_new.estimate)


@dataclass(frozen=True)
class Draws:
    seed: int = SEED
    fixed: int | None = None
    """None takes the number in the verdict rule."""
    recalibrated: int = 2000

    @property
    def rates(self) -> int:
        return self.fixed or m.DRAWS


PUBLISHED: Final = Draws()
"""The numbers of draws in EVAL_PLAN section 5.2. Tests use fewer."""


def missing(found: replay.Comparison) -> bool:
    """Whether any quantity that a verdict rests on could not be worked out."""
    return not math.isfinite(found.label_coverage) or any(
        not (math.isfinite(one.estimate) and np.isfinite(one.draws).all())
        for v in found.versions
        for one in (v.d_bad, v.d_good, v.d_empty3, v.bad_morning_new, v.bad_morning_old)
    )


def compared(
    world: World, ids: tuple[str, ...], source: LabelSource, draws: Draws, policy: str = NEW
) -> Scored:
    lam = pipeline.calibrate(world, OLD, label_source=source)
    old, new = (pipeline.run_policy(world, p, lam=lam, seed=draws.seed) for p in (OLD, policy))
    who = world.scene.panel.indices(world.ids("calibrate"))
    calibration = m.of_run(old).only(who)
    bad = calibration.of(bad_table(world, source)[who])
    compare = partial(
        pipeline.compare_runs, world, old, new, people=ids, label_source=source, seed=draws.seed,
        draws=draws.fixed,
    )  # fmt: skip
    cutoff: float | None = world.kept.get(source, {}).get("similarity_cutoff")
    if cutoff is None:
        cutoff = m.similarity_cutoff(
            old.slates.feature("bm25_percentile")[who], calibration, bad,
            m.bad_morning_rate(calibration, bad),
        )  # fmt: skip
    # A verdict is asked for only when nothing it rests on is missing. Without one there is no
    # comparison in the report, and the missing effects are `not_run`.
    found = compare(verdict=False)
    if not missing(found):
        found = compare()
    return Scored(
        source,
        ids,
        old,
        new,
        found,
        pipeline.recalibrate_policies(
            world, OLD, policy, people=ids, label_source=source, seed=draws.seed,
            draws=draws.recalibrated,
        ),
        cutoff,
        policy,
        _all_readings(world, old, new, ids, source, draws, found),
    )  # fmt: skip


def _all_readings(
    world: World, old: engine.Run, new: engine.Run, ids: tuple[str, ...], source: LabelSource,
    draws: Draws, found: replay.Comparison,
) -> tuple[replay.Version, ...]:  # fmt: skip
    """The versions of `found`. Below the floor for label coverage these all count a missing label
    as bad, also for a removed job, so there the worst and the best case are worked out here from
    label tables with the gaps filled in. No verdict comes from them."""
    if found.label_coverage >= world.rule["label_coverage_floor"] or missing(found):
        return found.versions
    table = world.labels[source]
    added = (new.first_sent >= 0) & (old.first_sent < 0)
    gap = (table == replay.UNLABELLED) & (added | ((old.first_sent >= 0) & (new.first_sent < 0)))
    made = []
    for cannot_tell, unclear in (("bad", replay.BAD), ("good", replay.GOOD)):
        for unlabelled in ("worst", "best"):
            read = np.where(table == replay.CANNOT_TELL, unclear, table)
            read[gap] = np.where(added == (unlabelled == "worst"), replay.BAD, replay.GOOD)[gap]
            filled = pipeline.compare_runs(
                world.with_labels(source, read.astype(np.int8)), old, new, people=ids,
                label_source=source, verdict=False, seed=draws.seed, draws=draws.fixed,
            )  # fmt: skip
            [version] = filled.versions
            made.append(replace(version, cannot_tell=cannot_tell, unlabelled=unlabelled))
    return tuple(made)


def bad_table(world: World, source: str) -> replay.Bools:
    """What counts as bad in calibration and in number 3: everything not known to be good."""
    return np.asarray(world.labels[source] != replay.GOOD, dtype=np.bool_)
