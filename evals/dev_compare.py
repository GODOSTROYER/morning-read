"""Grouped development diagnostics and a single blind, paired comparison of two rankings."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np

from evals import dev_rank as trial
from evals import dev_skill, judge_items
from evals.dev_guard import audit_slates
from evals.dev_record import STUDY, TASK, verify_snapshot
from morning_read import engine, risk
from morning_read.config import SEED, Settings
from morning_read.hashing import number
from morning_read.model_client import fixture_key, hash_text, read_jsonl
from morning_read.packs import MAX_TRIES
from morning_read.world import Scene

Grades = dict[tuple[int, int], int | None]


def counts(
    jobs: np.ndarray, grades: Grades | np.ndarray, depth: int, *, plain: np.ndarray | None = None
) -> dict[str, np.ndarray]:
    """Empty positions give zero good jobs. A lost or indeterminate grade is bad."""
    if not 1 <= depth <= jobs.shape[2]:
        raise ValueError("invalid slate depth")
    positions = jobs[:, :, :depth]
    selected = positions >= 0
    good = np.zeros_like(selected)
    unknown = np.zeros_like(selected)
    contradictions = np.zeros_like(selected)
    if isinstance(grades, np.ndarray) and (grades.dtype != np.bool_ or grades.ndim != 2):
        raise ValueError("expected a boolean code-label table")
    for i, d, k in np.argwhere(selected).tolist():
        pair = i, int(positions[i, d, k])
        if plain is not None:
            contradictions[i, d, k] = plain[pair]
        if isinstance(grades, np.ndarray):
            good[i, d, k] = not grades[pair]
            continue
        if pair not in grades:
            raise ValueError("pair missing from the planned comparison")
        value = grades[pair]
        unknown[i, d, k] = value is None
        good[i, d, k] = value is not None and value >= 2
    bad = selected & ~good
    return {
        "good": good.sum((1, 2)),
        "plain": contradictions.sum((1, 2)),
        "bad": bad.sum((1, 2)),
        "empty": (~selected.any(2)).sum(1),
        "uncertain": unknown.sum((1, 2)),
        "bad_mornings": bad.any(2).sum(1),
    }


def paired(difference: np.ndarray, units: int, *, lower_is_better: bool = False) -> dict[str, Any]:
    """Absolute share difference on fixed slots. Resample complete paired weeks."""
    if (
        difference.ndim != 1
        or not difference.size
        or units <= 0
        or not np.isfinite(difference).all()
    ):
        raise ValueError("one difference per paired person")
    resampled = np.random.default_rng(SEED).choice(
        difference, (10000, len(difference)), replace=True
    )
    improvement = -difference if lower_is_better else difference
    low, high = np.quantile(resampled.mean(axis=1) / units, [0.025, 0.975])
    return {
        "difference": float(difference.mean() / units),
        "lower": float(low),
        "upper": float(high),
        "better": int((improvement > 0).sum()),
        "worse": int((improvement < 0).sum()),
        "tied": int((difference == 0).sum()),
    }


def folds(ids: tuple[str, ...]) -> Iterator[tuple[list[int], list[int]]]:
    order = sorted(range(len(ids)), key=lambda i: number("dev-fold", SEED, ids[i]))
    for n in range(5):
        test = order[n::5]
        yield [i for i in order if i not in test], test


def pair_fit(x: np.ndarray, bad: np.ndarray, who: np.ndarray) -> risk.RiskModel:
    """Bradley-Terry contrasts between jobs for the same person, without an intercept."""
    blocks = []
    for i in np.unique(who):
        losses = x[(i == who) & bad]
        wins = x[(i == who) & ~bad]
        if len(losses) and len(wins):
            blocks.append((losses[:, None, :] - wins[None, :, :]).reshape(-1, x.shape[1]))
    if not blocks:
        raise ValueError("no informative within-person comparisons")
    diff = np.vstack(blocks)
    # Opposite order for each pair removes the intercept, retaining the usual L2 penalty.
    return risk.fit(np.vstack([diff, -diff]), np.repeat([True, False], len(diff)))


def choose(quality: dict[str, tuple[float, float]]) -> str:
    """One challenger. Use normalized top-five gain, then pair ordering, then name."""
    candidates = sorted(name for name in quality if name != "baseline")
    if not candidates or any(not np.isfinite(q).all() for q in quality.values()):
        raise ValueError("no valid comparison")
    return max(candidates, key=quality.__getitem__)


class Specific(Scene):
    @cached_property
    def _overlap(self) -> np.ndarray:
        own = [self.corpus.tidy_skills(v.readings[0].get("skills") or ()) for v in self.panel.views]
        return dev_skill.scores(own, self.corpus.skills, [j.title for j in self.corpus.openings])


@dataclass(frozen=True)
class Ranking:
    scene: Scene
    model: risk.RiskModel

    def week(self, study: trial.Study) -> engine.Slates:
        if study.base.exposure.panel_cap_per_opening is not None:
            raise ValueError("paired weeks require independent people")
        result = engine.run_slates(self.scene, study.base, self.model)
        if audit_slates(study.scene, study.base, result):
            raise ValueError("illegal admission or erased unknown")
        return result


def feature_table(study: trial.Study, scene: Scene, pairs: list[tuple[int, int]]) -> np.ndarray:
    """Score every comparison in the fitting pool on its common last-day representation."""
    last = len(scene.corpus.dates) - 1
    all_pairs = engine._pairs(scene, study.base, scene.check_codes(study.base))
    rows = {
        (int(p), int(j)): n
        for n, (p, j) in enumerate(zip(all_pairs.person, all_pairs.opening, strict=True))
        if not all_pairs.held[n] and scene.panel.view_of[p, last] == all_pairs.view[n]
    }
    idx = np.array([rows[pair] for pair in pairs], dtype=int)
    columns = engine._columns(scene, all_pairs, idx, last)
    return np.stack([columns[n] for n in risk.FEATURES], axis=1)


def verify_grade(
    row: dict[str, Any], text: str, content: str, policy: str, is_plain: bool
) -> int | None:
    """Reject missing assigned records, substitutions and accidental reuse across splits."""
    if row["content"] != content:
        raise ValueError("stale posting")
    status = row["status"]
    if status in ("plain", "unavailable"):
        if (status == "plain") != is_plain or row["key"] is not None or "grade" in row:
            raise ValueError("invalid unjudged assignment")
        return 0 if is_plain else None
    if "exhausted" in row:
        attempts = row["exhausted"]
        if (
            status != "asked"
            or is_plain
            or not row["key"]
            or "grade" in row
            or not isinstance(attempts, list)
            or len(attempts) != MAX_TRIES
            or len(set(attempts)) != MAX_TRIES
        ):
            raise ValueError("invalid attempt history")
        return None
    if status != "asked" or is_plain or "grade" not in row:
        raise ValueError("unfinished or inconsistent assignment")
    refs = row["refs"]
    valid = (
        set(refs) == {"person", "posting", "posting_text", "fit_policy"}
        and row["model"] == "gpt-6.3-astra"
        and row["effort"] == "high"
        and refs["posting"] == content
        and refs["person"] == hash_text(text)
        and refs["fit_policy"] == hash_text(policy)
        and fixture_key(TASK, judge_items.JUDGE_FIT, refs) == row["key"]
    )
    if not valid or not (
        row["grade"] is None or (type(row["grade"]) is int and row["grade"] in range(4))
    ):
        raise ValueError("wrong recorder, source, grade or key")
    return row["grade"]


def grades_for(
    settings: Settings,
    study: trial.Study,
    plain: np.ndarray,
    phase: str,
    expected: Sequence[trial.Pair],
) -> Grades:
    verify_snapshot(settings, phase)
    rows = read_jsonl(settings.root / STUDY / f"{phase}.jsonl")
    if sorted((r["person"], r["opening"]) for r in rows) != sorted(expected):
        raise ValueError("not the exact pairs in the draw")
    policy = judge_items.load_policy(settings)
    scene = study.scene
    found = {}
    for row in rows:
        i = scene.panel.index_of[row["person"]]
        j = scene.corpus.index_of[row["opening"]]
        found[i, j] = verify_grade(
            row,
            study.texts[row["person"]],
            scene.corpus.openings[j].content_hash,
            policy,
            bool(plain[i, j]),
        )
    return found


def simple(name: str) -> risk.RiskModel:
    """Fixed rank signals. The monotone sigmoid only supplies the engine's ordering."""
    weights = tuple(-1.0 if feature == name else 0.0 for feature in risk.FEATURES)
    return risk.RiskModel("risk@1", 0.0, weights, (0.0,) * len(weights), (1.0,) * len(weights))


class Fitting:
    """No parameter for external people or labels. Selection uses the fitting half alone."""

    def __init__(self, settings: Settings):
        self.data, pool = trial.fitting_pool(settings)
        self.code = trial.labels(settings, self.data)
        self.grades = grades_for(settings, self.data, self.code.plainly_bad, "fit", pool)
        self.pairs = sorted(self.grades)
        self.who = np.array([i for i, _ in self.pairs])
        self.good = np.array([(self.grades[pair] or 0) >= 2 for pair in self.pairs])
        scene = self.data.scene
        self.sources = {
            "original": scene,
            "dice": trial.Evidence(scene.corpus, scene.panel),
            "specific": Specific(scene.corpus, scene.panel),
        }
        self.features = {
            name: feature_table(self.data, v, self.pairs) for name, v in self.sources.items()
        }
        self.ties = scene.ties(
            self.data.base.tie_seed, self.who, np.array([j for _, j in self.pairs])
        )

    def methods(self, train: Sequence[int]) -> dict[str, tuple[str, risk.RiskModel]]:
        ids = self.data.scene.panel.person_ids
        base = trial.fit(self.data, self.code.bad, [ids[i] for i in train])
        result = {
            "baseline": ("original", base),
            "lexical": ("original", simple("bm25_percentile")),
            "skills": ("dice", simple("skill_overlap")),
            "specific": ("specific", simple("skill_overlap")),
        }
        keep = np.isin(self.who, train)
        for mode, table in self.features.items():
            x, bad = table[keep], ~self.good[keep]
            result["logistic_" + mode] = (mode, risk.fit(x, bad))
            result["paired_" + mode] = (mode, pair_fit(x, bad, self.who[keep]))
        return result

    def quality(self) -> dict[str, tuple[float, float]]:
        """Predict each fitting person's judged pool out of fold. Never fill unobserved pairs."""
        ids = self.data.scene.panel.person_ids
        predictions = {}
        for train, test in folds(ids):
            held = np.isin(self.who, test)
            for method, (mode, model) in self.methods(train).items():
                values = predictions.setdefault(method, np.full(len(self.who), np.nan))
                values[held] = model.risk_of(self.features[mode][held])
        return {
            name: quality(values, self.good, self.who, self.ties, len(ids))
            for name, values in predictions.items()
        }

    def finalists(self, study: trial.Study, chosen: str) -> tuple[Ranking, Ranking]:
        ids = self.data.scene.panel.person_ids
        if set(ids) & set(study.scene.panel.person_ids):
            raise ValueError("a training person entered the reserved panel")
        models = self.methods(list(range(len(ids))))
        kind, challenger = models[chosen]
        scene = study.scene
        other = type(self.sources[kind])(scene.corpus, scene.panel)
        return Ranking(scene, models["baseline"][1]), Ranking(other, challenger)


def quality(
    values: np.ndarray, good: np.ndarray, who: np.ndarray, ties: np.ndarray, people: int
) -> tuple[float, float]:
    """Mean binary nDCG@5. People without a good job score zero. Average concordance by person."""
    weights = 1 / np.log2(np.arange(5) + 2)
    gains, concordance = [], []
    if not np.isfinite(values).all():
        raise ValueError("missing predictions")
    for i in range(people):
        rows = np.flatnonzero(who == i)
        order = rows[np.lexsort((ties[rows], values[rows]))]
        ranks = good[order[:5]]
        ideal = weights[: int(good[rows].sum())].sum()
        gains.append(float(weights[: len(ranks)] @ ranks) / ideal if ideal else 0.0)
        pos, neg = values[rows[good[rows]]], values[rows[~good[rows]]]
        if len(pos) and len(neg):
            differences = neg[None, :] - pos[:, None]
            concordance.append(np.mean((differences > 0) + 0.5 * (differences == 0)))
    return float(np.mean(gains)), float(np.mean(concordance)) if concordance else 0.5
