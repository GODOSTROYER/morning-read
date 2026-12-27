"""Explain an alternative ordering of the same eligible jobs. The release never imports this."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from evals.dev_compare import Specific
from evals.dev_headroom import rerank
from evals.pipeline import invented_world
from morning_read import engine
from morning_read.config import load_settings


def _signals(slates: engine.Slates) -> tuple[np.ndarray, np.ndarray]:
    scene = slates.scene
    specific = Specific(scene.corpus, scene.panel)
    jobs = slates.openings
    skills = np.full(jobs.shape, np.nan)
    i, d, k = np.nonzero(jobs >= 0)
    skills[i, d, k] = specific._overlap[scene.panel.view_of[i, d], jobs[i, d, k]]
    return slates.feature("bm25_percentile"), skills


def order(slates: engine.Slates) -> np.ndarray:
    """Return alternative opening indices. Do not attach the old slot scores to new positions."""
    return rerank(slates.openings, *_signals(slates))


def midranks(values: Sequence[float]) -> list[float]:
    """A tie for first and second receives rank 1.5."""
    ordered = sorted(values, reverse=True)
    return [ordered.index(v) + (ordered.count(v) + 1) / 2 for v in values]


def example(slates: engine.Slates) -> list[dict[str, Any]]:
    """First changed first position in stable input order. No outcomes required."""
    scores = _signals(slates)
    alternative = rerank(slates.openings, *scores)
    changed = np.argwhere(slates.openings[:, :, 0] != alternative[:, :, 0])
    if not len(changed):
        return []
    i, d = changed[0].tolist()
    before = slates.openings[i, d]
    filled = before >= 0
    lexical, skill = (midranks(s[i, d, filled].tolist()) for s in scores)
    rows = []
    for j in alternative[i, d, filled].tolist():
        k = before[filled].tolist().index(j)
        rows.append(
            {
                "opening": slates.scene.corpus.opening_ids[j],
                "original_position": k + 1,
                "search_rank": lexical[k],
                "skill_rank": skill[k],
            }
        )
    return rows


def main() -> None:
    world = invented_world(load_settings(), dev=12, calibrate=0, evaluate=0)
    data = engine.run_slates(world.scene, world.policy("base"), world.model)
    print("Invented jobs in proposed order, before the send decision.")
    print("Add search and skill ranks. Lower goes first. Keep the original order on ties.")
    rows = example(data)
    if not rows:
        print("No first position changed.")
        return
    print("  Proposed   Original    Search   Skills     Sum    Opening")
    for k, row in enumerate(rows, 1):
        a, b = row["search_rank"], row["skill_rank"]
        print(
            f"{k:>10}{row['original_position']:>11}{a:>10.1f}{b:>9.1f}{a + b:>8.1f}    {row['opening']}"
        )


if __name__ == "__main__":
    main()
