"""Descriptive follow-up after scoring. Replay only the reported ordering."""

from __future__ import annotations

import json
from collections import Counter

import numpy as np

from evals import build_labels, dev_preview, dev_rank, pipeline
from evals import dev_profiles as fresh
from morning_read.config import load_settings
from morning_read.hashing import hash_json, hash_text
from morning_read.model_client import write_file


def verify_orders(hashes, old, new):
    for key, jobs in [("original", old), ("reordered", new)]:
        if hash_json(jobs.tolist()) != hashes[key]:
            raise ValueError(f"{key} differs from the reported order")


def explain(a, b, bad, reasons):
    """Use every flag on the bad side. A combination of flags is one explanation."""
    if not reasons or not np.array_equal(bad, np.logical_or.reduce(list(reasons.values()))):
        raise ValueError("rule coverage incomplete")
    if a.shape != b.shape or a.ndim != 2 or len(a) != len(bad) or not np.array_equal(a < 0, b < 0):
        raise ValueError("incompatible positions")
    if any(np.any((idx < -1) | (idx >= bad.shape[1])) for idx in (a, b)):
        raise ValueError("invalid job")
    totals = {"gains": Counter(), "losses": Counter()}
    for i, d in np.argwhere(a != b).tolist():
        left, right = a[i, d], b[i, d]
        if bad[i, left] == bad[i, right]:
            continue
        side, j = ("gains", left) if bad[i, left] else ("losses", right)
        flags = sorted(name for name, grid in reasons.items() if grid[i, j])
        totals[side][" + ".join(flags)] += 1
    return {name: dict(counts) for name, counts in totals.items()}


def describe(data, study):
    won, lost = study["gained"], study["lost"]
    if sum(data["gains"].values()) != won or sum(data["losses"].values()) != lost:
        raise ValueError("changed outcomes disagree with the signed comparison")
    return (
        f"Skill coverage was the only flag on the job rated bad in {data['losses'].get('few_skills', 0)} of {lost} losses "
        f"and {data['gains'].get('few_skills', 0)} of {won} gains. "
        "This counts the code flags on the less useful job in each switch. "
        "It does not establish which job a person would prefer."
    )


def main():
    s = load_settings()
    folder = s.root / fresh.STUDY
    text = (folder / "reports" / "report.json").read_text("utf-8")
    study = json.loads(text)
    inputs = study["inputs"]
    cards, _ = fresh.draw(s, fresh.SIZE, fresh.SEED)
    fit = dev_rank.load(s, "fit")
    if (
        inputs["seed"] != fresh.SEED
        or inputs["draw"] != hash_json([c.row() for c in cards])
        or inputs["training"] != fit.scene.panel.input_hash
        or inputs["corpus"] != fit.scene.corpus.input_hash
    ):
        raise ValueError("input mismatch")
    model = dev_rank.fit(fit, dev_rank.labels(s, fit).bad, fit.scene.panel.person_ids)
    scene = pipeline._card_scene(fit.scene.corpus, cards)
    slate = dev_rank.predict(scene, fit.base, model, "baseline")
    old, new = slate.openings, dev_preview.order(slate)
    verify_orders(inputs, old, new)
    labels = build_labels.code_labels(s, cards)
    if (
        labels.person_ids != scene.panel.person_ids
        or labels.opening_ids != scene.corpus.opening_ids
    ):
        raise ValueError("incompatible axes")
    counts = explain(old[:, :, 0], new[:, :, 0], labels.bad, labels.reasons)
    description = describe(counts, study)
    extra = {
        "input": hash_text(text),
        "scope": "Post hoc. Each gain or loss is counted once under the full combination of flags.",
        "summary": description,
        **counts,
    }
    write_file(
        folder / "diagnostic/reports/report.json",
        json.dumps(extra, indent=2, sort_keys=True) + "\n",
    )
    print(description)


if __name__ == "__main__":
    main()
