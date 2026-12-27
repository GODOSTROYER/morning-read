"""Which mornings and pairs people grade, and who grades them (docs/EVAL_PLAN.md section 2.4).

    from evals import labels_sample
    sample = labels_sample.from_runs(base_run, new_run, comparison, synthetic=False)
    packet.write_sample(settings, sample)      # evals/label_sample.json, for `mr labels export`

`sample_of` does the same from plain lists. Both are pure functions of what was sent, what changed
and a seed, and never see a grade.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from random import Random
from typing import Final

import numpy as np

from morning_read import engine, replay
from morning_read.config import SEED
from morning_read.labels.packet import PLANNED, RATERS, Sample, Slot

H1_PAIRS: Final = 120
TRIPLE: Final = 60
"""Pairs that all three raters grade."""

Pair = tuple[str, str]
"""Person id and opening id."""


@dataclass(frozen=True)
class Unit:
    """What one primary rater gets as a whole: a morning, or a single changed pair."""

    pairs: tuple[Pair, ...]


@dataclass(frozen=True)
class Morning:
    person_id: str
    morning: int
    pairs: tuple[Pair, ...]
    inclusion_prob: float


@dataclass(frozen=True)
class Draw:
    slots: list[Slot]
    mornings: list[Morning]
    """The H1 mornings."""
    people_able: int
    """People with at least one non-empty morning."""
    mornings_able: int
    changed_pairs: int


def draw(sent: Iterable[tuple[str, int, str]], changed: Iterable[Pair], seed: int = SEED) -> Draw:
    """Draw both samples and give every pair its raters.

    `sent` holds (person, morning 1 to 5, opening) for every `base` send, `changed` the pairs that
    the new policy added or removed under the fixed comparison, both for the evaluation people.
    """
    jobs: dict[str, dict[int, set[str]]] = {}
    for person_id, morning, opening_id in sent:
        jobs.setdefault(person_id, {}).setdefault(morning, set()).add(opening_id)
    mornings = _draw_mornings(jobs, seed)
    h1 = [pair for one in mornings for pair in one.pairs]

    frame = sorted(set(changed))
    size = min(len(frame), max(0, PLANNED - len(h1)))
    h2 = sorted(_stream(seed, "h2").sample(frame, size))

    # A pair in both samples belongs to its morning, so that it has one primary rater.
    in_h1 = set(h1)
    units = [Unit(one.pairs) for one in mornings]
    units += [Unit((pair,)) for pair in h2 if pair not in in_h1]
    raters = _assign(units, seed)

    slots = [
        _slot(f"h1-{number:03d}-{place}", "H1", one.morning, pair, one.inclusion_prob, raters)
        for number, one in enumerate(mornings, 1)
        for place, pair in enumerate(one.pairs, 1)
    ]
    slots += [
        _slot(f"h2-{number:03d}", "H2", None, pair, size / len(frame), raters)
        for number, pair in enumerate(h2, 1)
    ]
    return Draw(slots, mornings, len(jobs), sum(map(len, jobs.values())), len(frame))


def _stream(seed: int, name: str) -> Random:
    return Random(f"{seed} labels {name}")


def _draw_mornings(jobs: Mapping[str, Mapping[int, set[str]]], seed: int) -> list[Morning]:
    """People first, then one non-empty morning of each."""
    if not jobs:
        return []
    able = sorted(jobs)
    sizes = [len(openings) for days in jobs.values() for openings in days.values()]
    # 120 / (sends / mornings), in whole numbers so that rounding cannot drop one.
    m = min(len(able), H1_PAIRS * len(sizes) // sum(sizes))
    random = _stream(seed, "h1")
    found = []
    for person_id in random.sample(able, m):
        days = jobs[person_id]
        morning = random.choice(sorted(days))
        pairs = tuple((person_id, opening_id) for opening_id in sorted(days[morning]))
        found.append(Morning(person_id, morning, pairs, m / len(able) / len(days)))
    return sorted(found, key=lambda one: one.person_id)


def _assign(units: Sequence[Unit], seed: int) -> dict[Pair, tuple[str, list[str]]]:
    """A primary rater for every unit, and the pairs that go to the other two as well.

    Units go in random order to whoever has the fewest pairs, ties at random. Each rater then
    shares 20 of their own pairs, so all three end near 80 + 40 = 120.
    """
    random = _stream(seed, "raters")
    order = random.sample(list(units), len(units))
    own: dict[str, list[Unit]] = {rater: [] for rater in RATERS}
    load = dict.fromkeys(RATERS, 0)
    for unit in order:
        least = min(load.values())
        rater = random.choice([rater for rater in RATERS if load[rater] == least])
        own[rater].append(unit)
        load[rater] += len(unit.pairs)
    raters: dict[Pair, tuple[str, list[str]]] = {}
    for rater, mine in own.items():
        others = [other for other in RATERS if other != rater]
        shared = _shared(random.sample(mine, len(mine)), TRIPLE // len(RATERS))
        for unit in mine:
            for pair in unit.pairs:
                raters[pair] = (rater, others if pair in shared else [])
    return raters


def _shared(units: Sequence[Unit], size: int) -> set[Pair]:
    """`size` pairs in the given random order, in whole units; one is split only if it must be."""
    shared: set[Pair] = set()
    for unit in units:
        if len(shared) + len(unit.pairs) <= size:
            shared.update(unit.pairs)
    rest = [pair for unit in units for pair in unit.pairs if pair not in shared]
    return shared | set(rest[: size - len(shared)])


def _slot(
    slot_id: str,
    sample: str,
    morning: int | None,
    pair: Pair,
    inclusion_prob: float,
    raters: Mapping[Pair, tuple[str, list[str]]],
) -> Slot:
    primary, others = raters[pair]
    return Slot.model_validate(
        {
            "slot_id": slot_id,
            "sample": sample,
            "morning": morning,
            "person_id": pair[0],
            "opening_id": pair[1],
            "inclusion_prob": inclusion_prob,
            "primary": primary,
            "others": others,
        }
    )


def sample_of(
    sent: Iterable[tuple[str, int, str]],
    changed: Iterable[Pair],
    *,
    label_source: str,
    base_run: str,
    new_run: str,
    synthetic: bool,
    seed: int = SEED,
) -> Sample:
    """What goes into `evals/label_sample.json`, from the rows that `draw` takes."""
    drawn = draw(sent, changed, seed)
    return Sample(
        seed=seed,
        label_source=label_source,
        base_run=base_run,
        new_run=new_run,
        mornings_able=drawn.mornings_able,
        people_able=drawn.people_able,
        changed_pairs=drawn.changed_pairs,
        synthetic=synthetic,
        slots=drawn.slots,
    )


def from_runs(
    base: engine.Run,
    new: engine.Run,
    comparison: replay.Comparison,
    *,
    synthetic: bool,
    seed: int = SEED,
) -> Sample:
    """The sample for one fixed comparison: `base`, the new policy at the same threshold, and
    their comparison for the people to be graded."""
    if base.lam != new.lam:
        raise ValueError("the fixed comparison gives both policies the same threshold")
    scene = base.slates.scene
    sent = []
    for person_id, row in zip(
        comparison.person_ids, scene.panel.indices(comparison.person_ids).tolist(), strict=True
    ):
        for morning, place in np.argwhere(base.sent[row]).tolist():
            opening = int(base.slates.openings[row, morning, place])
            sent.append((person_id, morning + 1, scene.corpus.opening_ids[opening]))
    changed = [(change.person_id, change.opening_id) for change in comparison.changes]
    source = comparison.label_source
    if source not in ("code", "full"):
        raise ValueError(f"no such label source for a threshold: {source}")
    return sample_of(
        sent,
        changed,
        label_source=source,
        base_run=base.run_id(source),  # type: ignore[arg-type]
        new_run=new.run_id(source),  # type: ignore[arg-type]
        synthetic=synthetic,
        seed=seed,
    )
