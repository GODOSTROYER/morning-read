"""What one policy changes against `base`: the rows of number 4, and the comparison that the
pages read. The primary policy and the secondary ones go through the same functions."""

from __future__ import annotations

from collections.abc import Iterable
from functools import partial
from typing import Any, Final, cast

import numpy as np

from evals import metrics as m
from evals.metrics import Rows
from evals.pipeline import World
from evals.scored import NEW, OLD, Draws, Scored, bad_table
from morning_read import stats
from morning_read.schemas import Comparison, LabelSource, MetricRow

APPETITES: Final = ("stated_stretch", "stated_steady", "not_stated")
EMPLOYERS: Final = "employers_with_changes"
FEW_EMPLOYERS: Final = (
    "every changed job was counted; harm in bad or good jobs that comes from three employers or "
    "fewer cannot be confirmed by the intervals, however large it is"
)
DESCRIPTIVE: Final = "descriptive only: the group is small and no rule rests on it"


def empty(name: str, unit: str, source: LabelSource) -> MetricRow:
    return m.row(
        name, None, n=0, unit=unit, source=source, status="not_run", reason="nobody is in it"
    )


def effect_rows(world: World, scored: Scored, draws: Draws) -> Rows:
    """Number 4: both effects, how they hold up, and the same with a threshold of its own.

    With uncertain labels each effect is shown as read against the new policy, and the reason gives
    the range over all readings. A removed job that nobody could judge is then a good one lost, not
    a bad one avoided. Which mornings were bad is read the same way before and after the change.
    """
    source, found, new = scored.source, scored.found, scored.policy
    shown, mornings, people = scored.cautious, scored.worst_mornings, len(scored.ids)
    put = partial(m.effect, people=people, source=source)

    def spread(name: str) -> str | None:
        if len(scored.readings) == 1:
            return None
        values = [getattr(version, name).estimate for version in scored.readings]
        gaps = (
            f"; {found.unlabelled_changes} of {len(found.changes)} changed jobs have no label"
            if found.unlabelled_changes
            else ""
        )
        how = "as for the row after the change" if name == "bad_morning_old" else (
            "in the way that is worst for the new policy"
        )  # fmt: skip
        return (
            f"uncertain labels are read {how}; over the {len(values)} ways to read them the "
            f"estimate runs from {min(values):+.3f} to {max(values):+.3f}{gaps}"
        )

    names = {
        "d_bad": m.JOBS, "d_good": m.JOBS, "d_empty3": m.PEOPLE,
        "bad_morning_new": m.MORNINGS, "bad_morning_old": m.MORNINGS,
    }  # fmt: skip
    rows = [
        put(
            f"{name}:{new}", getattr(mornings if name.startswith("bad_morning") else shown, name),
            unit=unit, reason=spread(name),
        )
        for name, unit in names.items()
        if name != "d_empty3"
    ]  # fmt: skip
    # A difference of shares can be zero without being a share of zero.
    streaks = shown.d_empty3
    rows.append(
        m.row(f"d_empty3:{new}", streaks.estimate, n=people, unit=names["d_empty3"], source=source,
              interval=streaks.interval(), method=streaks.method)
    )  # fmt: skip
    for name, ranges in (
        ("d_bad", (shown.d_bad_without_one_company, shown.d_bad_without_one_morning)),
        ("d_good", (shown.d_good_without_one_company, shown.d_good_without_one_morning)),
    ):
        estimate = getattr(shown, name).estimate
        for left_out, between in zip(("company", "morning"), ranges, strict=True):
            rows.append(
                m.row(f"{name}.without_one_{left_out}:{new}", estimate, n=people, unit=m.JOBS,
                      source=source, interval=between, method=f"leave_one_{left_out}_out",
                      reason=f"the range when any one {left_out} is left out")
            )  # fmt: skip
    tables = [t for v in scored.readings for t in (v.bad_by_company, v.good_by_company)]
    rows.append(
        m.count(f"{EMPLOYERS}:{new}", stats.employers_with_changes(*tables), n=len(found.changes),
                unit="employers", source=source, why=FEW_EMPLOYERS)
    )  # fmt: skip
    own = "each policy with its own threshold; this row has no verdict"
    if len(scored.readings) > 1:
        own += "; uncertain labels count as bad here, also for a removed job"
    rows += [
        put(f"recalibrated.{name}:{new}", getattr(scored.again, name), unit=m.JOBS, reason=own)
        for name in ("d_bad", "d_good")
    ]
    floor = world.rule["label_coverage_floor"]
    enough = found.label_coverage >= floor
    rows.append(
        m.count(
            f"label_coverage:{new}", cast(Any, found.label_coverage), n=len(found.changes),
            unit="share of changed jobs", source=source, status="ok" if enough else "missed",
            why=f"{found.unlabelled_changes} of {len(found.changes)} changed jobs have no label; "
            f"a verdict needs {floor:.0%}",
        )
    )  # fmt: skip
    if new != NEW:
        return rows
    bad, good = _base_per_week(world, scored)
    for name, value in (("bad", bad), ("good", good)):
        rows.append(m.count(f"{OLD}.{name}_sends_per_week", cast(Any, value), n=people, unit=m.JOBS,
                            source=source, why="the scale for the margins"))  # fmt: skip
    return rows + _appetite_rows(world, scored, draws)


def _base_per_week(world: World, scored: Scored) -> tuple[float, float]:
    who = world.scene.panel.indices(scored.ids)
    sends = m.of_run(scored.old).only(who)
    bad = sends.of(bad_table(world, scored.source)[who])
    return (
        float((sends.sent & bad).sum()) / len(who),
        float((sends.sent & ~bad).sum()) / len(who),
    )


def _appetite_rows(world: World, scored: Scored, draws: Draws) -> Rows:
    shown, new = scored.cautious, scored.policy
    cards = [world.cards[person_id] for person_id in scored.ids]
    said = ["not_stated" if not c.mentions_stretch else f"stated_{c.stretch}" for c in cards]
    rows: Rows = []
    for appetite in APPETITES:
        inside = np.flatnonzero([one == appetite for one in said])
        for name, by_company in (("d_bad", shown.bad_by_company), ("d_good", shown.good_by_company)):  # fmt: skip
            full = f"by_appetite.{appetite}.{name}:{new}"
            if not len(inside):
                rows.append(empty(full, m.JOBS, scored.source))
                continue
            found = stats.bootstrap_people(
                by_company[inside].sum(axis=1), m.resamples(len(inside), draws.rates, draws.seed)
            )
            rows.append(m.effect(full, found, people=len(inside), unit=m.JOBS,
                                 source=scored.source, reason=DESCRIPTIVE))  # fmt: skip
    return rows


def comparison_record(
    world: World,
    scored: Scored,
    rows: Iterable[MetricRow],
    secondary: stats.SecondaryResult | None = None,
) -> Comparison:
    """The comparison in the shape that the pages read. `rows` are those of `effect_rows`.

    A secondary policy gets the label that `stats.secondary_results` gave it and nothing of the
    verdict: no word, no rule and no result by coding, since the label is about all codings.
    """
    found = scored.found
    by_id = {r.id.removesuffix(f":{scored.policy}"): r for r in rows}
    verdict, shown = found.verdict, scored.cautious
    if verdict is None:
        raise ValueError("an exploratory comparison never goes into the report")
    if (scored.policy == NEW) != (secondary is None):
        raise ValueError("only the primary comparison has a verdict")
    bad, good = _base_per_week(world, scored)
    moved: dict[str, list[str]] = {}
    for change in found.changes:
        moved.setdefault(change.person_id, []).append(change.opening_id)
    ship = world.rule["ship"]
    still = "" if found.changes else "no job changed; "
    return Comparison.model_validate(
        {
            "new": scored.policy, "old": OLD, "label_source": scored.source,
            "role": "secondary" if secondary else "primary",
            "result": secondary.label if secondary else verdict.result,
            "result_reason": f"{still}{secondary.reason}" if secondary else verdict.reason or None,
            "rule_fired": None if secondary else verdict.rule_fired,
            "label_coverage": found.label_coverage,
            "versions": [] if secondary else [
                {"cannot_tell": v.cannot_tell, "unlabelled": v.unlabelled, "result": v.result}
                for v in verdict.versions
            ],
            "fixed": {
                name: by_id[name].row()
                for name in ("d_bad", "d_good", "d_empty3", "bad_morning_new", "bad_morning_old")
            },
            "recalibrated": {n: by_id[f"recalibrated.{n}"].row() for n in ("d_bad", "d_good")},
            "margin_share_of_base": {
                "bad": stats.margin_share(ship["d_bad"]["at_most"], bad),
                "good": stats.margin_share(ship["d_good"]["at_least"], good),
            },
            "people": [
                {
                    "person_id": person_id,
                    "d_bad": round(float(shown.bad_by_company[p].sum())),
                    "d_good": round(float(shown.good_by_company[p].sum())),
                    "changed": sorted(moved[person_id]),
                }
                for p, person_id in enumerate(found.person_ids)
                if person_id in moved
            ],
        }
    )  # fmt: skip
