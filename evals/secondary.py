"""The three secondary policies and the curve of panel caps (docs/EVAL_PLAN.md section 5.5).

Each policy is compared with `base` as the primary one is, at the threshold of `base`. The three
get their labels together, with Holm's correction, and never a verdict word. There are two
families: all three scored by code, and, once the judge may be used, two scored with its grades
beside `panel-cap-12`, which is always scored by code. The label of `panel-cap-12` comes from the
first family, so no grade can change it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from evals import metrics as m
from evals import pipeline
from evals.effects import comparison_record, effect_rows
from evals.metrics import Rows
from evals.pipeline import World
from evals.scored import OLD, Draws, Scored, bad_table, compared, missing
from morning_read import engine, replay, stats
from morning_read.config import SEED
from morning_read.schemas import Comparison, Policy

CAPPED: Final = "panel-cap-12"
JUDGEABLE: Final = ("stretch-1y-opt-in", "pay-unstated-holds")
SECONDARY: Final = (*JUDGEABLE, CAPPED)
CAPS: Final[tuple[int | None, ...]] = (None, 12, 6, 3)
P_VALUE: Final = "Holm-adjusted p-value"


@dataclass
class Found:
    rows: Rows = field(default_factory=list)
    comparisons: list[Comparison] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    judgeable: Rows = field(default_factory=list)
    """The rows scored by code that would also exist with the judge's grades."""


def build(world: World, judged: World | None, ids: tuple[str, ...], draws: Draws) -> Found:
    """Everything about the secondary policies. `judged` has `full` labels, if they may be used."""
    out = Found()
    by_code = {name: compared(world, ids, "code", draws, name) for name in SECONDARY}
    _family(world, by_code, SECONDARY, draws, out)
    out.judgeable = [row for row in out.rows if row.id.endswith(tuple(f":{n}" for n in JUDGEABLE))]
    _safety(world, by_code, draws, out)
    if judged is not None:
        by_judge = {name: compared(judged, ids, "full", draws, name) for name in JUDGEABLE}
        _family(judged, {**by_judge, CAPPED: by_code[CAPPED]}, JUDGEABLE, draws, out)
    return out


def _family(
    world: World, scored: Mapping[str, Scored], shown: Iterable[str], draws: Draws, out: Found
) -> None:
    """Labels for all of `scored` at once, and the rows of those in `shown`."""
    unknown = [name for name, one in scored.items() if missing(one.found)]
    labels = (
        {}
        if unknown
        else stats.secondary_results(
            world.rule, {name: one.found.secondary_inputs() for name, one in scored.items()}
        )
    )
    for name in shown:
        one = scored[name]
        effects = effect_rows(world, one, draws)
        out.rows += [*effects, *_morning_rows(world, one, draws)]
        label = labels.get(name)
        for which in ("harm", "within"):
            out.rows.append(
                m.row(
                    f"{which}_p:{name}", getattr(label, f"{which}_p", None), n=len(one.ids),
                    unit=P_VALUE, source=one.source, status="ok" if label else "not_run",
                    reason="the largest over all ways to read uncertain labels, corrected for "
                    "three policies" if label
                    else f"an effect could not be worked out for {', '.join(unknown)}",
                )
            )  # fmt: skip
        if label:
            out.comparisons.append(comparison_record(world, one, effects, label))


def _morning_rows(world: World, scored: Scored, draws: Draws) -> Rows:
    """What the policy does to people's mornings, beside the same rows for `base`."""
    who = world.scene.panel.indices(scored.ids)
    sends = m.of_run(scored.new).only(who)
    bad = sends.of(bad_table(world, scored.source)[who])
    weights = m.resamples(len(who), draws.rates, draws.seed)
    return m.morning_rows("", sends, bad, weights, scored.source, suffix=f":{scored.policy}")


def _safety(world: World, scored: Mapping[str, Scored], draws: Draws, out: Found) -> None:
    """Rule breaks, which must be 0, and plain violations sent."""
    who = world.scene.panel.indices(world.ids(next(iter(scored.values())).ids))
    weights = m.resamples(len(who), draws.rates, draws.seed)
    for name, one in scored.items():
        sends = m.of_run(one.new).only(who)
        broken = len(pipeline.breaks(world, one.new, one.ids))
        plain = sends.sent & sends.of(world.plainly_bad[who])
        out.rows += [
            m.share(
                f"rule_breaks:{name}", broken, int(sends.sent.sum()), unit=m.SENDS, source="none",
                baseline="search_only.rule_breaks",
                **({"status": "missed", "reason": "must be 0"} if broken else {}),
            ),
            m.ratio(
                f"violations_sent:{name}", plain.sum(axis=(1, 2)).astype(np.float64),
                sends.sent.sum(axis=(1, 2)).astype(np.float64), weights, unit=m.SENDS,
                source="code", baseline="search_only.violations_sent",
            ),
        ]  # fmt: skip
        if broken:
            out.failed.append(f"rule_breaks:{name}")


# --------------------------------------------------------------------------------------
# The curve of panel caps
# --------------------------------------------------------------------------------------


def capped(base: Policy, cap: int | None) -> Policy:
    """`base` with another limit on people per job. Only the limit of 12 is a shipped policy."""
    row = base.row()
    row["exposure"]["panel_cap_per_opening"] = cap
    return Policy.model_validate(row)


def cap_rows(world: World, ids: tuple[str, ...], *, seed: int = SEED) -> Rows:
    """Good jobs that `ids` no longer get when a job may go to fewer people each morning.

    The cap acts on everyone in the world at once. The threshold is that of `base`, by code.
    """
    lam = pipeline.calibrate(world, OLD, label_source="code")
    who = world.scene.panel.indices(ids)
    good = world.labels["code"][who] == replay.GOOD

    def reached(cap: int | None) -> replay.Bools:
        run: engine.Run = pipeline.run_policy(
            world, capped(world.policy(OLD), cap), lam=lam, seed=seed
        )
        return np.asarray((run.first_sent[who] >= 0) & good)

    free = reached(None)
    total = int(free.sum())
    everyone = len(world.scene.panel.person_ids)
    rows = []
    for cap in CAPS:
        left = int(reached(cap).sum())
        limit = "no limit" if cap is None else f"at most {cap} of {everyone} people a morning"
        rows.append(
            m.count(
                f"exposure.good_sends_lost.cap_{cap or 'none'}", total - left, n=total,
                unit="good jobs", source="code", baseline="exposure.good_sends_lost.cap_none",
                why=f"{limit} for each job: {left} good jobs sent in the week against {total}",
            )
        )  # fmt: skip
    return rows
