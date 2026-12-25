"""The primary comparison scored with one label source: what every row of the report rests on."""

from __future__ import annotations

import math
from dataclasses import dataclass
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
"""The one primary comparison. The secondary policies join in M7b: compare each as `compared`
does, pass all their `secondary_inputs()` to `stats.secondary_results` at once for the Holm
correction, and hand each label to `evals.run.comparison_record` with the role `secondary`."""


@dataclass(frozen=True, eq=False)
class Scored:
    """The primary comparison with one label source, on some people."""

    source: LabelSource
    ids: tuple[str, ...]
    old: engine.Run
    new: engine.Run
    found: replay.Comparison
    again: replay.Recalibrated
    cutoff: float
    """The similarity cut-off, chosen on calibration people."""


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


def compared(world: World, ids: tuple[str, ...], source: LabelSource, draws: Draws) -> Scored:
    lam = pipeline.calibrate(world, OLD, label_source=source)
    old, new = (pipeline.run_policy(world, p, lam=lam, seed=draws.seed) for p in (OLD, NEW))
    who = world.scene.panel.indices(world.ids("calibrate"))
    calibration = m.of_run(old).only(who)
    bad = calibration.of(bad_table(world, source)[who])
    compare = partial(
        pipeline.compare_runs, world, old, new, people=ids, label_source=source, seed=draws.seed,
        draws=draws.fixed,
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
            world, OLD, NEW, people=ids, label_source=source, seed=draws.seed,
            draws=draws.recalibrated,
        ),
        m.similarity_cutoff(
            old.slates.feature("bm25_percentile")[who], calibration, bad,
            m.bad_morning_rate(calibration, bad),
        ),
    )  # fmt: skip


def bad_table(world: World, source: str) -> replay.Bools:
    """What counts as bad in calibration and in number 3: everything not known to be good."""
    return np.asarray(world.labels[source] != replay.GOOD, dtype=np.bool_)
