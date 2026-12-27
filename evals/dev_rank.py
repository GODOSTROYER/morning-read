"""Prospective rankers on a partition of dev only. No release thresholds or policies are set."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np
import yaml

from evals import build_labels
from evals.dev_guard import audit_slates
from morning_read import build_db, engine, risk
from morning_read.config import SEED, Settings
from morning_read.corpus import read_lock, read_openings
from morning_read.fields.rules import SkillNames
from morning_read.hashing import hash_json, number
from morning_read.model_client import read_jsonl
from morning_read.mornings import mornings, pools
from morning_read.policies import load_policy
from morning_read.schemas import MergedField, Person, Policy, ReaderField, SealedCard
from morning_read.text import Cities, load_colleges, person_text
from morning_read.world import Scene, make_corpus, panel_from_events

Pair = tuple[str, str]


def dev_rows(rows: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    return (r for r in rows if r["split"] == "dev" and r.get("variant_of") is None)


def partition(ids: Iterable[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    ordered = sorted(ids, key=lambda pid: (number("dev-ranking", SEED, pid), pid))
    if len(ordered) != 40 or len(set(ordered)) != 40:
        raise ValueError("expected 40 distinct development people")
    return tuple(ordered[:20]), tuple(ordered[20:])


@dataclass(frozen=True)
class Study:
    scene: Scene
    base: Policy
    texts: dict[str, str]

    def names(self, draws: Sequence[tuple[int, int]]) -> list[Pair]:
        return [
            (self.scene.panel.person_ids[i], self.scene.corpus.opening_ids[j]) for i, j in draws
        ]


def load(settings: Settings, part: str) -> Study:
    """Filter the shared files before parsing stories. Never load the released risk model."""
    if part not in ("fit", "audit"):
        raise ValueError("choose fit or audit")
    rows = list(dev_rows(read_jsonl(settings.frozen / "people.jsonl")))
    ids = partition(r["person_id"] for r in rows)[int(part == "audit")]
    people = [Person.model_validate(r) for r in rows if r["person_id"] in ids]
    date = read_lock(settings).capture_date
    colleges = load_colleges(settings.data / "colleges.yaml")
    reader = build_db._reader(settings, date)
    events = {p.person_id: build_db.person_events(reader, p, colleges) for p in people}
    texts = {p.person_id: person_text(p.turns, p.display_name, colleges) for p in people}
    openings = read_openings(settings)
    fields = defaultdict(list)
    for row in read_jsonl(settings.frozen / "fields.jsonl"):
        field = MergedField.model_validate(row)
        fields[field.content_hash].append(field)
    readers = (
        ReaderField.model_validate(r)
        for r in read_jsonl(settings.frozen / "reader_fields.jsonl")
        if r["reader"] in ("model", "rules")
    )
    tables = [(settings.data / name).read_text("utf-8") for name in ("cities.yaml", "skills.yaml")]
    corpus = make_corpus(
        openings,
        fields,
        mornings(date),
        pools(openings, date),
        Cities.load(settings.data / "cities.yaml").resolve,
        tidy_skills=SkillNames(yaml.safe_load(tables[1])).tidy,
        disagree=build_db.readers_disagree(readers),
        names_hash=hash_json(tables),
    )
    panel = panel_from_events(events, [date] * len(corpus.dates))
    return Study(Scene(corpus, panel), load_policy(settings.policies / "base.yaml"), texts)


def labels(settings: Settings, study: Study) -> build_labels.LabelTable:
    """Used by the evaluator. Only code labels on the fitting partition train the baseline."""
    ids = study.scene.panel.person_ids
    cards = [
        SealedCard.model_validate(r)
        for r in dev_rows(read_jsonl(settings.root / build_labels.CARDS))
        if r["person_id"] in ids
    ]
    result = build_labels.code_labels(settings, sorted(cards, key=lambda c: c.person_id))
    if result.person_ids != ids or result.opening_ids != study.scene.corpus.opening_ids:
        raise ValueError("label axes differ from the study")
    return result


def fit(study: Study, bad: np.ndarray, ids: Sequence[str]) -> risk.RiskModel:
    """Use the release estimator, but with only the supplied training people."""
    scene = study.scene
    rows = engine.training_set(scene, study.base, ids, seed=SEED)
    model = risk.fit(
        rows.features,
        bad[
            scene.panel.indices(rows.person_ids),
            [scene.corpus.index_of[j] for j in rows.opening_ids],
        ],
    )

    def short(xs: tuple[float, ...]) -> tuple[float, ...]:
        return tuple(round(x, 10) for x in xs)

    return risk.RiskModel(
        model.name,
        round(model.intercept, 10),
        short(model.weights),
        short(model.mean),
        short(model.scale),
    )


def overlap(own: set[str], wanted: set[str]) -> float:
    """Dice similarity with one extra denominator count. No evidence gives no credit."""
    return 2 * len(own & wanted) / (1 + len(own) + len(wanted))


class Evidence(Scene):
    @cached_property
    def _overlap(self) -> np.ndarray:
        demand = [set(v) for v in self.corpus.skills]
        supply = [
            set(self.corpus.tidy_skills(v.readings[0].get("skills") or ()))
            for v in self.panel.views
        ]
        return np.array([[overlap(p, j) for j in demand] for p in supply])


def predict(scene: Scene, base: Policy, model: risk.RiskModel, kind: str) -> engine.Slates:
    """A rank score is used only by the allocator. It is never sent to a risk gate."""
    source = scene
    if kind in ("skills", "lexical"):
        if kind == "skills":
            source = Evidence(scene.corpus, scene.panel)
        feature = "skill_overlap" if kind == "skills" else "bm25_percentile"
        weights = tuple(-1.0 if key == feature else 0.0 for key in risk.FEATURES)
        model = risk.RiskModel(
            base.risk_model, 0.0, weights, (0.0,) * len(weights), (1.0,) * len(weights)
        )
    elif kind != "baseline":
        raise ValueError(f"unknown method {kind}")
    slate = engine.run_slates(source, base, model)
    if audit_slates(scene, base, slate):
        raise ValueError("candidate changed a mandatory check")
    return slate


def draw(slates: Sequence[np.ndarray], limit: int) -> list[tuple[int, int]]:
    """Visit each position in turn, day then method, with no repeated pair."""
    if not slates or any(a.ndim != 3 or a.shape != slates[0].shape for a in slates):
        raise ValueError("need aligned [people, days, slots]")
    out = []
    combined = np.stack(slates, axis=-1).transpose(0, 2, 1, 3)
    for i, week in enumerate(combined):
        jobs = dict.fromkeys(int(j) for j in week.flat if j >= 0)
        out.extend((i, j) for j in list(jobs)[:limit])
    return out


def fitting_pool(settings: Settings) -> tuple[Study, list[Pair]]:
    study = load(settings, "fit")
    table = labels(settings, study)
    scene = study.scene
    methods = ("baseline", "skills", "lexical")
    baseline = fit(study, table.bad, scene.panel.person_ids)
    slates = [predict(scene, study.base, baseline, m).openings for m in methods]
    return study, study.names(draw(slates, 15))
