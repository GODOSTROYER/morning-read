"""One independent draw of new pairs for the fixed rank-sum ordering. Fit half only."""

from __future__ import annotations

import argparse
import json
import subprocess
from collections.abc import Sequence
from typing import Any

import numpy as np

from evals import dev_compare as dc
from evals import dev_headroom as room
from evals import dev_rank, dev_record, dev_study, judge_items
from evals.dev_record import STUDY
from morning_read import engine, risk
from morning_read.config import Settings, load_settings
from morning_read.exposure import SlateHistory
from morning_read.hashing import hash_json
from morning_read.model_client import hash_text, read_jsonl, write_file

LOCK = STUDY / "extra-lock.json"
PROTOCOL = (
    *dev_study.PROTOCOL,
    "evals/dev_extra.py",
    "evals/dev_extra_record.py",
    "evals/dev_headroom.py",
    "experiments/dev-fit/NEW_PAIRS.md",
    "src/morning_read/exposure.py",
)


def exclusions(
    people: Sequence[str], contents: Sequence[str], previous: Sequence[tuple[str, str]]
) -> np.ndarray:
    seen = {p: set() for p in people}
    valid = set(contents)
    for p, digest in previous:
        if p not in seen or digest not in valid:
            raise ValueError("unknown earlier assignment")
        seen[p].add(digest)
    return np.array([[h in seen[p] for h in contents] for p in people], dtype=bool)


def allocate(study: dev_rank.Study, model: risk.RiskModel, excluded: np.ndarray) -> np.ndarray:
    """Pass the original eligible rows to the engine with the previous draw removed."""
    scene, base = study.scene, study.base
    c, p = scene.corpus, scene.panel
    n, m = len(p.person_ids), len(c.openings)
    if (
        excluded.shape != (n, m)
        or excluded.dtype != np.bool_
        or base.exposure.panel_cap_per_opening is not None
        or model.name != base.risk_model
    ):
        raise ValueError("expected independent people and a boolean exclusion per pair")
    pairs = engine._pairs(scene, base, scene.check_codes(base))
    jobs = np.full((n, len(c.dates), engine.SLOTS), -1, dtype=np.int64)
    history = SlateHistory(n, m)
    for morning, day in enumerate(c.days.tolist()):
        view = p.view_of[:, morning]
        used = history.blocked(day, c.content_of, view, base.exposure.repeat_days)
        eligible = c.live[morning] & ~excluded & ~used
        selected = np.flatnonzero(
            eligible[pairs.person, pairs.opening] & (view[pairs.person] == pairs.view)
        )
        if not len(selected):
            continue
        rows = engine._scored(scene, base, model, engine.PLAIN, pairs, selected, morning)
        place, _ = engine._allocated(c, base, rows)
        take = place > 0
        who, what = rows.person[take], rows.opening[take]
        jobs[who, morning, place[take] - 1] = what
        history.add(day, who, what, c.content_of, view)
    return jobs


def draw(old: np.ndarray, new: np.ndarray) -> list[tuple[int, int]]:
    if (
        old.ndim != 3
        or old.shape != new.shape
        or old.shape[2] != engine.SLOTS
        or not np.array_equal(np.sort(old), np.sort(new))
        or not np.array_equal(old < 0, new < 0)
    ):
        raise ValueError("must preserve all three places")
    for week in old:
        jobs = week[week >= 0]
        if len(jobs) != len(np.unique(jobs)):
            raise ValueError("repeat in one week")
    return dev_rank.draw([old[:, :, :1], new[:, :, :1]], old.shape[1] * 2)


def predictions(settings: Settings) -> tuple[dev_rank.Study, np.ndarray, np.ndarray]:
    """Code labels from other fitting people only. Previous grades are never predictors."""
    study = dev_rank.load(settings, "fit")
    scene = study.scene
    panel, corpus = scene.panel, scene.corpus
    ids = panel.person_ids
    previous = read_jsonl(settings.root / STUDY / "fit.jsonl")
    excluded = exclusions(
        ids,
        [o.content_hash for o in corpus.openings],
        [(r["person"], r["content"]) for r in previous],
    )
    bad = dev_rank.labels(settings, study).bad
    jobs = np.full((len(ids), len(corpus.dates), engine.SLOTS), -1, dtype=np.int64)
    for train, test in dc.folds(ids):
        model = dev_rank.fit(study, bad, [ids[i] for i in train])
        jobs[test] = allocate(study, model, excluded)[test]
    i, d, k = np.nonzero(jobs >= 0)
    if excluded[i, jobs[i, d, k]].any():
        raise ValueError("previously drawn job reached the slate")
    skills = np.full(jobs.shape, np.nan)
    skills[i, d, k] = dc.Specific(corpus, panel)._overlap[panel.view_of[i, d], jobs[i, d, k]]
    lexical = np.full_like(skills, np.nan)
    for day in range(len(corpus.dates)):
        who, slot = np.nonzero(jobs[:, day, :] >= 0)
        lexical[who, day, slot] = scene.bm25_percentile(
            day, panel.view_of[who, day], jobs[who, day, slot]
        )
    return study, jobs, room.rerank(jobs, lexical, skills)


def plan(settings: Settings):
    data, old, new = predictions(settings)
    pairs = data.names(draw(old, new))
    state = {
        "method": "average rank of BM25 and title-aware skill cosine, stable tie",
        "protocol": dev_study.source_hash(settings.root, PROTOCOL),
        "earlier_draw": hash_text((settings.root / STUDY / "fit.jsonl").read_text("utf-8")),
        "profiles": data.scene.panel.input_hash,
        "corpus": data.scene.corpus.input_hash,
        "baseline": hash_json(old.tolist()),
        "reranked": hash_json(new.tolist()),
        "questions": hash_json(sorted(pairs)),
    }
    return state, data, old, new, pairs


def checked(settings: Settings):
    state, *other = plan(settings)
    path = settings.root / LOCK
    dev_study.require_lock(path, state)
    if (
        dev_record.committed_text(settings, LOCK) != path.read_text("utf-8")
        or subprocess.run(
            ["git", "diff", "--quiet", "HEAD", "--", *PROTOCOL], cwd=settings.root
        ).returncode
    ):
        raise ValueError("commit the follow-up before grading")
    return state, *other


def locked(settings: Settings) -> tuple[dev_rank.Study, list[dev_rank.Pair]]:
    _, data, _, _, pairs = checked(settings)
    return data, pairs


def sensitivity(a: np.ndarray, b: np.ndarray, grades: dc.Grades) -> dict[str, int]:
    """Bounds if unresolved answers went either way. Unchanged first jobs cancel."""
    if a.shape != b.shape or a.ndim != 3:
        raise ValueError("unpaired")
    n = int(np.prod(a.shape[:2]))
    result = dict(mornings=n, switched=0, unsupported=0, lower=0, upper=0)
    for i, d in np.ndindex(a.shape[:2]):
        left, right = (int(x[i, d, 0]) for x in (a, b))
        if any(j >= 0 and (i, j) not in grades for j in (left, right)):
            raise ValueError("missing assignment")
        if left == right:
            continue
        old, new = (grades[i, j] if j >= 0 else 0 for j in (left, right))
        result["switched"] += 1
        result["unsupported"] += int(old is None or new is None)
        result["lower"] += int((new or 0) >= 2) - int(old is None or old >= 2)
        result["upper"] += int(new is None or new >= 2) - int((old or 0) >= 2)
    return result


def report(settings: Settings) -> dict[str, Any]:
    from evals import dev_extra_record as recording

    state, data, old, new, pairs = checked(settings)
    recording.verify_snapshot(settings, "extra")
    path = settings.root / STUDY / "extra.jsonl"
    rows = read_jsonl(path)
    if sorted((r["person"], r["opening"]) for r in rows) != sorted(pairs):
        raise ValueError("assignment outside the signed draw")
    grades = {}
    s = data.scene
    labels = dev_rank.labels(settings, data)
    policy = judge_items.load_policy(settings)
    for r in rows:
        i = s.panel.index_of[r["person"]]
        j = s.corpus.index_of[r["opening"]]
        grades[i, j] = dc.verify_grade(
            r,
            data.texts[r["person"]],
            s.corpus.openings[j].content_hash,
            policy,
            bool(labels.plainly_bad[i, j]),
        )
    return {
        "locked": hash_json(state),
        "record": hash_text(path.read_text("utf-8")),
        "people": len(old),
        "source": "new pairs for the original fitting people",
        "coverage": dev_study.coverage(settings, "extra"),
        "first": dev_study.compare(old[:, :, :1], new[:, :, :1], grades, plain=labels.plainly_bad)[
            "first"
        ],
        "transitions": dev_study.transitions(old, new, grades),
        "sensitivity": sensitivity(old, new, grades),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("lock", "report"))
    args = parser.parse_args()
    s = load_settings()
    if args.action == "lock":
        if (s.root / STUDY / "extra.jsonl").exists():
            raise ValueError("already assigned")
        state, _, a, b, pairs = plan(s)
        dev_study.seal(s.root / LOCK, state)
        print(
            "rankings awaiting commit",
            len(pairs),
            "pairs",
            int((a[:, :, 0] != b[:, :, 0]).sum()),
            "switches",
        )
    else:
        result = report(s)
        dest = s.root / STUDY / "extra" / "reports" / "report.json"
        write_file(dest, json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")
        print(dest)


if __name__ == "__main__":
    main()
