"""How much could better ordering alone recover? Never reorder a reserved slate."""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from evals import dev_compare as dc
from evals import dev_rank
from evals import dev_study as study
from evals.dev_record import STUDY
from morning_read.config import Settings, load_settings
from morning_read.hashing import hash_json
from morning_read.model_client import write_file


def rerank(jobs: np.ndarray, lexical: np.ndarray, skills: np.ndarray) -> np.ndarray:
    """Sum descending midranks. A stable sort gives final ties to the original order."""
    if jobs.ndim != 3 or jobs.shape != lexical.shape or jobs.shape != skills.shape:
        raise ValueError("incompatible score arrays")
    result = jobs.copy()
    for i, d in np.ndindex(jobs.shape[:2]):
        selected = jobs[i, d] >= 0
        total = np.zeros(selected.sum())
        for field in (lexical, skills):
            values = field[i, d, selected]
            if not np.isfinite(values).all():
                raise ValueError("a selected job lacks a score")
            diff = values[None, :] - values[:, None]
            total += (diff > 0).sum(axis=1) + 0.5 * (diff == 0).sum(axis=1)
        result[i, d, selected] = jobs[i, d, selected][np.argsort(total, kind="stable")]
    return result


def bound(old: np.ndarray, new: np.ndarray, grades: dc.Grades) -> dict[str, int]:
    """Best and worst changes on the same jobs, accounting for every unsupported switch."""
    if (
        old.ndim != 3
        or not np.array_equal(np.sort(old), np.sort(new))
        or not np.array_equal(old < 0, new < 0)
    ):
        raise ValueError("each morning must retain every job and empty slot")
    totals = {
        "mornings": int(np.prod(old.shape[:2])),
        "switched": 0,
        "unsupported": 0,
        "lower": 0,
        "upper": 0,
    }
    for i, d in np.argwhere(old[:, :, 0] != new[:, :, 0]).tolist():
        left, right = (i, int(old[i, d, 0])), (i, int(new[i, d, 0]))
        totals["switched"] += 1
        totals["unsupported"] += int(left not in grades or right not in grades)
        for pair, sign in ((left, -1), (right, 1)):
            if pair in grades:
                value = int((grades[pair] or 0) >= 2) * sign
                totals["lower"] += value
                totals["upper"] += value
            elif sign < 0:
                totals["lower"] -= 1
            else:
                totals["upper"] += 1
    return totals


def decompose(jobs: np.ndarray, grades: dc.Grades) -> dict[str, int]:
    """No sorting or oracle predictions. Classify each existing morning once."""
    totals = dict.fromkeys(("good_first", "good_later_only", "no_good_choice", "empty"), 0)
    for i, week in enumerate(jobs):
        for morning in week:
            answers = []
            for j in morning[morning >= 0]:
                if (i, j) not in grades:
                    raise ValueError("incomplete union")
                answers.append((grades[i, j] or 0) >= 2)
            if not answers:
                totals["empty"] += 1
            elif answers[0]:
                totals["good_first"] += 1
            elif any(answers):
                totals["good_later_only"] += 1
            else:
                totals["no_good_choice"] += 1
    return totals | {"mornings": sum(totals.values())}


def fitting_only(settings: Settings) -> dict[str, int]:
    fitting = dc.Fitting(settings)
    scene = fitting.data.scene
    baseline = fitting.methods(range(len(scene.panel.person_ids)))["baseline"][1]
    prior = dc.Ranking(scene, baseline).week(fitting.data)
    jobs = prior.openings
    i, d, k = np.nonzero(jobs >= 0)
    skills = np.full(jobs.shape, np.nan)
    skills[i, d, k] = fitting.sources["specific"]._overlap[scene.panel.view_of[i, d], jobs[i, d, k]]
    candidate = rerank(jobs, prior.feature("bm25_percentile"), skills)
    return bound(jobs, candidate, fitting.grades)


def analysis(settings: Settings) -> dict[str, Any]:
    fit = fitting_only(settings)
    data, state, old, new = study.locked(settings)
    plain = dev_rank.labels(settings, data).plainly_bad
    grades = dc.grades_for(settings, data, plain, "audit", study.questions(data, old, new))
    return {
        "fit_reordering": fit,
        "locked": hash_json(state),
        "existing_slates": {
            name: decompose(x, grades) for name, x in (("baseline", old), ("challenger", new))
        },
    }


if __name__ == "__main__":
    settings = load_settings()
    result = analysis(settings)
    file = settings.root / STUDY / "headroom" / "reports" / "report.json"
    write_file(file, json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")
    print(file)
