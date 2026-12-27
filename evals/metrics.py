"""Metric rows (docs/SCHEMAS.md section 7) and the arithmetic behind the ones about mornings.

Pure functions of arrays. `ok` means that a row was measured, not that it is good news: a row
with a target it did not reach is `missed`, and `reason` says anything else a reader must know.
A baseline is named by the id of its own row, which has the same label source.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final, Literal

import numpy as np
import numpy.typing as npt

from morning_read import stats
from morning_read.engine import Run, Slates
from morning_read.schemas import LabelSource, MetricRow
from morning_read.stats import Effect
from morning_read.world import Scene

Floats = npt.NDArray[np.float64]
Bools = npt.NDArray[np.bool_]
Ints = npt.NDArray[np.int64]
Rows = list[MetricRow]

DRAWS: Final = 10_000
MORNINGS: Final = "share of mornings"
SENDS: Final = "share of jobs sent"
JOBS: Final = "jobs per person-week"
PEOPLE: Final = "share of people"


# --------------------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------------------


INCOMPLETE: Final = "it could not be worked out, because something it rests on is missing"


def row(
    id: str,
    value: float | None,
    *,
    unit: str,
    source: LabelSource,
    n: int | None = None,
    interval: tuple[float, float] | None = None,
    method: str | None = None,
    baseline: str | None = None,
    status: Literal["ok", "missed", "withheld", "not_run"] = "ok",
    reason: str | None = None,
) -> MetricRow:
    """One row. A number that could not be worked out is shown as missing, never as nan."""
    low, high = interval or (None, None)
    if not all(math.isfinite(one) for one in (value, low, high) if one is not None):
        value = low = high = method = None
        status, reason = "not_run", INCOMPLETE
    return MetricRow(
        id=id, value=value, low=low, high=high, n=n, unit=unit, label_source=source,
        interval_method=method, baseline_id=baseline, status=status, reason=reason,
    )  # fmt: skip


def share(id: str, hits: int, n: int, *, source: LabelSource, **more: Any) -> MetricRow:
    """A share of independent things, with its Wilson interval."""
    more.setdefault("unit", "share")
    if n == 0:
        return row(id, None, n=0, source=source, unit=more["unit"], status="not_run",
                   reason="there was nothing to count")  # fmt: skip
    return row(id, hits / n, n=n, source=source, interval=stats.wilson(hits, n), method="wilson",
               **more)  # fmt: skip


def count(id: str, value: int, *, unit: str, source: LabelSource, why: str, **more: Any) -> MetricRow:  # fmt: skip
    """Everything was counted, so there is no interval. `why` says so in the reader's terms."""
    return row(id, value, unit=unit, source=source, reason=why, **more)


def effect(
    id: str,
    found: Effect,
    *,
    people: int,
    unit: str,
    source: LabelSource,
    n: int | None = None,
    **more: Any,
) -> MetricRow:
    """An estimate with its 95% interval. A share of exactly zero shows how high it could be:
    no resample of zeros can (EVAL_PLAN section 8, rule 2). `people` is the number of separate
    units behind such a zero."""
    if found.no_interval is not None:
        why = f"no interval: {found.no_interval}"
        more["reason"] = f"{more['reason']}; {why}" if more.get("reason") else why
        if not (unit.startswith("share") and found.estimate == 0):
            return row(id, found.estimate, n=people if n is None else n, unit=unit, source=source,
                       **more)  # fmt: skip
        low = high = 0.0
    else:
        low, high = found.interval()
    method = found.method
    if unit.startswith("share") and found.estimate == 0 and high == 0:
        high, method = stats.zero_upper_bound(people), "zero_upper_bound_people"
    return row(id, found.estimate, n=people if n is None else n, unit=unit, source=source,
               interval=(low, high), method=method, **more)  # fmt: skip


def blank(
    rows: Iterable[MetricRow], source: LabelSource, status: Literal["withheld", "not_run"], reason: str
) -> Rows:  # fmt: skip
    """The same rows for another label source, with no result and the reason why."""
    return [
        row(r.id, None, unit=r.unit, source=source, baseline=r.baseline_id, status=status,
            reason=reason)
        for r in rows
    ]  # fmt: skip


# --------------------------------------------------------------------------------------
# Who got what
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Sends:
    """Jobs offered and which of them were sent, both `[people, mornings, places]`."""

    openings: Ints
    """Position in the corpus, or -1 for an empty place."""
    sent: Bools

    def of(self, table: npt.NDArray[Any]) -> Bools:
        """A `[people, openings]` table looked up at each place, False where it is empty."""
        rows = np.arange(len(self.openings))[:, None, None]
        found = table[rows, np.maximum(self.openings, 0)].astype(np.bool_)
        return np.asarray(found & (self.openings >= 0), dtype=np.bool_)

    def only(self, who: Ints) -> Sends:
        return Sends(self.openings[who], self.sent[who])


def of_run(run: Run) -> Sends:
    return Sends(run.slates.openings, run.sent)


@lru_cache(maxsize=16)
def resamples(people: int, draws: int, seed: int) -> Floats:
    """The people draws that `replay.compare` uses, so that equal rates get equal intervals."""
    counts = stats.resample_counts(people, draws, (seed, 0))
    counts.setflags(write=False)
    return counts


def ratio(
    id: str, top: Floats, bottom: Floats, weights: Floats, *, unit: str, source: LabelSource,
    **more: Any,
) -> MetricRow:  # fmt: skip
    """A ratio of totals over people. `n` is the total below the line."""
    total = int(bottom.sum())
    if total == 0:
        return row(id, None, n=0, unit=unit, source=source, status="not_run",
                   baseline=more.get("baseline"),
                   reason="nothing to divide by: no such job was there")  # fmt: skip
    found = stats.bootstrap_ratio(top, bottom, weights)
    return effect(
        id, found, people=int((bottom > 0).sum()), n=total, unit=unit, source=source, **more
    )


def morning_rows(
    prefix: str,
    sends: Sends,
    bad: Bools,
    weights: Floats,
    source: LabelSource,
    suffix: str = "",
    **more: Any,
) -> Rows:
    """The five rows of EVAL_PLAN section 3.2 that every way of sending gets.

    A row about today's rule carries the plain name. A baseline goes before the name, as in
    `send_all.coverage`, and another policy after it, as in `coverage:stretch-1y`.

    `bad` has the shape of `sends.sent`. The gate is compared with the similarity cut-off, another
    policy with today's rule, and a baseline with nothing.
    """
    who, mornings, _ = sends.sent.shape
    is_bad, is_good = sends.sent & bad, sends.sent & ~bad
    offered_good = (sends.openings >= 0) & ~bad
    per_person = {
        "sent": sends.sent, "bad": is_bad, "good": is_good, "offered": offered_good,
    }  # fmt: skip
    total = {k: v.sum(axis=(1, 2)).astype(np.float64) for k, v in per_person.items()}
    places = np.full(who, float(np.prod(sends.sent.shape[1:])))

    def base(name: str) -> dict[str, Any]:
        return {
            "baseline": name if suffix else None if prefix else f"similarity_cutoff.{name}"
        } | more

    def mean(name: str, values: Floats, unit: str, n: int) -> MetricRow:
        found = stats.bootstrap_people(values, weights)
        return effect(
            prefix + name + suffix, found, people=who, n=n, unit=unit, source=source, **base(name)
        )

    return [
        mean("bad_morning_rate", is_bad.any(axis=2).mean(axis=1), MORNINGS, who),
        ratio(prefix + "bad_share_sent" + suffix, total["bad"], total["sent"], weights,
              unit=SENDS, source=source, **base("bad_share_sent")),
        ratio(prefix + "good_sends_kept" + suffix, total["good"], total["offered"], weights,
              unit="share of good slate jobs", source=source, **base("good_sends_kept")),
        mean("coverage", total["sent"] / places, "share of places", int(places.sum())),
        mean("empty_mornings", (~sends.sent.any(axis=2)).mean(axis=1), MORNINGS, who * mornings),
    ]  # fmt: skip


def bad_morning_rate(sends: Sends, bad: Bools) -> float:
    return float((sends.sent & bad).any(axis=2).mean())


def similarity_cutoff(percentile: Floats, sends: Sends, bad: Bools, rate: float) -> float:
    """The loosest cut-off on search similarity whose bad-morning rate is at most `rate`.

    All arrays are of calibration people. A slate job is sent when its percentile is above the
    cut-off, so a lower one sends more and can only add bad mornings.
    """
    filled = sends.openings >= 0
    for cut in [-1.0, *np.unique(percentile[filled]).tolist()]:
        above = np.where(filled, percentile, -np.inf) > cut
        if bad_morning_rate(Sends(sends.openings, above), bad) <= rate + 1e-12:
            return float(cut)
    raise AssertionError("the highest value sends nothing, which has no bad morning")


def false_silence(sends: Sends, good: Bools, live: Bools) -> tuple[Bools, Bools]:
    """Mornings with no send although a good job, not sent before, was in the pool.

    `good` is `[people, openings]` and `live` `[mornings, openings]`. Returns two tables of
    `[people, mornings]`: caused by the gate (a good job was on the slate and held) and caused
    by a filter before it.
    """
    shape = sends.sent.shape[:2]
    gate, earlier = np.zeros(shape, dtype=np.bool_), np.zeros(shape, dtype=np.bool_)
    slated_good = sends.of(good)
    before = np.zeros_like(good)
    for m in range(shape[1]):
        silent = ~sends.sent[:, m].any(axis=1) & (good & live[m] & ~before).any(axis=1)
        held = slated_good[:, m].any(axis=1)
        gate[:, m], earlier[:, m] = silent & held, silent & ~held
        who, slot = np.nonzero(sends.sent[:, m])
        before[who, sends.openings[who, m, slot]] = True
    return gate, earlier


def false_silence_rows(
    prefix: str, sends: Sends, good: Bools, live: Bools, weights: Floats
) -> Rows:
    """Judged with code labels always: only they cover the whole pool."""
    gate, earlier = false_silence(sends, good, live)
    return [
        effect(
            prefix + name, stats.bootstrap_people(table.mean(axis=1), weights),
            people=len(gate), n=gate.size, unit=MORNINGS, source="code",
            baseline=None if prefix else f"similarity_cutoff.{name}",
        )
        for name, table in (
            ("false_silence", gate | earlier),
            ("false_silence.by_gate", gate),
            ("false_silence.by_filter", earlier),
        )
    ]  # fmt: skip


def search_only(scene: Scene, who: Ints, places: int = 3) -> Sends:
    """The best search matches of each morning with no check at all, none of them twice."""
    corpus, mornings = scene.corpus, len(scene.corpus.dates)
    found = np.full((len(who), mornings, places), -1, dtype=np.int64)
    for row_, person in enumerate(who.tolist()):
        fresh = np.ones(len(corpus.openings), dtype=np.bool_)
        for m in range(mornings):
            pool = np.flatnonzero(corpus.live[m] & fresh)
            view = np.full(len(pool), scene.panel.view_of[person, m], dtype=np.int64)
            score = scene.bm25_percentile(m, view, pool)
            best = pool[np.argsort(-score, kind="stable")[:places]]
            found[row_, m, : len(best)] = best
            fresh[best] = False
    return Sends(found, found >= 0)


def top_share(openings: Ints, top: int = 10) -> tuple[int, int]:
    """Slate places taken by the most offered openings, and all places taken."""
    taken = np.sort(np.bincount(openings[openings >= 0]))[::-1]
    return int(taken[:top].sum()), int(taken.sum())


def company_halves(companies: Sequence[str], seed: int) -> Bools:
    """A random half of the employers, by seed. True for the first half."""
    order = np.random.default_rng((seed, 2)).permutation(len(companies))
    first = np.zeros(len(companies), dtype=np.bool_)
    first[order[: len(companies) // 2]] = True
    return first


def part_of(slates: Slates, mornings: slice, companies: Bools) -> tuple[Ints, Floats]:
    """Stored slates cut down to some mornings and employers. Other places become empty and are
    not filled again."""
    openings, risks = slates.openings[:, mornings], slates.risks[:, mornings]
    company = slates.scene.corpus.company_of[np.maximum(openings, 0)]
    keep = (openings >= 0) & companies[company]
    return np.where(keep, openings, -1), np.where(keep, risks, np.nan)
