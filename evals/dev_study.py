"""Rank-only development study. No call to the release scorer, gate, or saved risk model."""

from __future__ import annotations

import argparse
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from evals import dev_compare as assess
from evals import dev_rank, dev_record
from evals.dev_guard import audit_slates
from evals.dev_record import STUDY
from morning_read.config import SEED, Settings, load_settings
from morning_read.hashing import hash_json
from morning_read.model_client import hash_text, read_jsonl, write_file


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n"


def require_lock(path: Path, state: dict[str, Any]) -> None:
    if not path.is_file() or path.read_text("utf-8") != _json(state):
        raise ValueError("missing or changed rankings, subjects, training records or methods")


def seal(path: Path, state: dict[str, Any]) -> None:
    if path.exists():
        require_lock(path, state)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(_json(state))


PROTOCOL = (
    "experiments/dev-fit/README.md",
    "evals/dev_compare.py",
    "evals/dev_rank.py",
    "evals/dev_guard.py",
    "evals/dev_record.py",
    "evals/dev_study.py",
    "evals/dev_skill.py",
    "evals/judge_items.py",
    "evals/build_labels.py",
    "evals/score.py",
    "evals/fit_policy.md",
    "prompts/judge_fit@1.md",
    "prompts/LOCK.json",
    "data/skills.yaml",
    "policies/base.yaml",
    "src/morning_read/engine.py",
    "src/morning_read/risk.py",
    "src/morning_read/world.py",
    "src/morning_read/checks.py",
    "src/morning_read/search.py",
    "src/morning_read/packs.py",
    "src/morning_read/model_client.py",
    "src/morning_read/recordings.py",
)


def source_hash(root: Path, files: Sequence[str]) -> str:
    return hash_json({name: hash_text((root / name).read_text("utf-8")) for name in files})


def predictions(
    settings: Settings,
) -> tuple[dev_rank.Study, dict[str, Any], np.ndarray, np.ndarray]:
    """Finalize selection before fetching even the reserved profiles. No audit outcomes here."""
    fitting = assess.Fitting(settings)
    quality = fitting.quality()
    choice = assess.choose(quality)
    audit = dev_rank.load(settings, "audit")
    first, second = fitting.finalists(audit, choice)
    old, new = first.week(audit), second.week(audit)
    state = {
        "method": choice,
        "protocol": source_hash(settings.root, PROTOCOL),
        "fit_agreement": agreement(fitting.grades, fitting.code.plainly_bad, fitting.code.bad),
        "fit_people": len(fitting.data.scene.panel.person_ids),
        "terms": {
            name: {
                feature: round(float(np.nansum(result.feature(feature))), 6)
                for feature in (
                    "unknown_pay",
                    "unknown_work_mode",
                    "unknown_experience",
                    "n_unknown",
                )
            }
            for name, result in (("baseline", old), ("challenger", new))
        },
        "base_report": hash_text((settings.reports / "report.json").read_text("utf-8")),
        "guard_findings": {
            name: len(audit_slates(audit.scene, audit.base, result))
            for name, result in (("baseline", old), ("challenger", new))
        },
        "five_fold": {
            k: dict(ndcg5=round(v[0], 10), concordance=round(v[1], 10)) for k, v in quality.items()
        },
        "policy": hash_json(audit.base.row()),
        "seed": SEED,
        "people": audit.scene.panel.input_hash,
        "corpus": audit.scene.corpus.input_hash,
        "fit": hash_text((settings.root / STUDY / "fit.jsonl").read_text("utf-8")),
        "baseline": hash_json(old.openings.tolist()),
        "challenger": hash_json(new.openings.tolist()),
    }
    return audit, state, old.openings, new.openings


def locked(settings: Settings) -> tuple[dev_rank.Study, dict[str, Any], np.ndarray, np.ndarray]:
    """Check both current and committed lock. Never reselect from audit grades."""
    result = predictions(settings)
    relative = STUDY / "lock.json"
    path = settings.root / relative
    require_lock(path, result[1])
    if (
        dev_record.committed_text(settings, relative) != _json(result[1])
        or subprocess.run(
            ["git", "diff", "--quiet", "HEAD", "--", *PROTOCOL], cwd=settings.root
        ).returncode
    ):
        raise ValueError("predictions must be committed before exporting questions")
    return result


def questions(study: dev_rank.Study, old: np.ndarray, new: np.ndarray) -> list[dev_rank.Pair]:
    return study.names(dev_rank.draw([old, new], old.shape[1] * old.shape[2] * 2))


def compare(
    a: np.ndarray,
    b: np.ndarray,
    grades: assess.Grades | np.ndarray,
    *,
    plain: np.ndarray | None = None,
) -> dict[str, Any]:
    if a.shape != b.shape or a.ndim != 3:
        raise ValueError("not paired slates")
    data = {}
    for depth, name in [(1, "first"), (a.shape[2], "all")]:
        left, right = (assess.counts(x, grades, depth, plain=plain) for x in (a, b))

        def totals(counts: dict[str, np.ndarray]) -> dict[str, int]:
            return {n: int(v.sum()) for n, v in counts.items()}

        data[name] = {
            "baseline": totals(left),
            "challenger": totals(right),
            "slots": depth * a.shape[0] * a.shape[1],
            "good_share_change": assess.paired(right["good"] - left["good"], a.shape[1] * depth),
            "bad_share_change": assess.paired(
                right["bad"] - left["bad"], a.shape[1] * depth, lower_is_better=True
            ),
            "bad_morning_change": assess.paired(
                right["bad_mornings"] - left["bad_mornings"], a.shape[1], lower_is_better=True
            ),
        }
    return data


def coverage(settings: Settings, phase: str) -> dict[str, int]:
    rows = read_jsonl(settings.root / STUDY / (phase + ".jsonl"))
    return {
        "drawn": len(rows),
        "graded": sum(r.get("grade") is not None for r in rows),
        "plain": sum(r["status"] == "plain" for r in rows),
        "unavailable": sum(r["status"] == "unavailable" for r in rows),
        "cannot_tell": sum("grade" in r and r["grade"] is None for r in rows),
        "assigned": sum(r["status"] == "asked" for r in rows),
        "exhausted": sum("exhausted" in r for r in rows),
        "accepted_packs": len({r["pack"] for r in rows if "pack" in r}),
    }


def agreement(grades: assess.Grades, plain: np.ndarray, bad: np.ndarray) -> dict[str, int]:
    """Only independent numeric judge grades are eligible for the confusion table."""
    table = dict.fromkeys(
        (
            "both_good",
            "both_bad",
            "code_good_only",
            "judge_good_only",
            "uncertain",
            "plain",
            "compared",
        ),
        0,
    )
    keys = (("both_bad", "judge_good_only"), ("code_good_only", "both_good"))
    for pair, value in grades.items():
        if plain[pair]:
            table["plain"] += 1
        elif value is None:
            table["uncertain"] += 1
        else:
            table[keys[int(not bad[pair])][int(value >= 2)]] += 1
            table["compared"] += 1
    return table


def transitions(a: np.ndarray, b: np.ndarray, grades: assess.Grades) -> dict[str, int]:
    """Count first-choice gains and losses for the same person and morning."""
    baseline, challenger = a[:, :, 0], b[:, :, 0]

    def useful(first: np.ndarray) -> np.ndarray:
        good = np.zeros_like(first, dtype=bool)
        for i, d in np.argwhere(first >= 0).tolist():
            good[i, d] = (grades[i, int(first[i, d])] or 0) >= 2
        return good

    old, new = useful(baseline), useful(challenger)
    return {
        "both_good": int((old & new).sum()),
        "both_not_good": int((~old & ~new).sum()),
        "gained": int((new & ~old).sum()),
        "lost": int((old & ~new).sum()),
        "same_filled_job": int(((baseline >= 0) & (baseline == challenger)).sum()),
        "both_empty": int(((baseline < 0) & (challenger < 0)).sum()),
    }


def report(settings: Settings) -> dict[str, Any]:
    study, state, old, new = locked(settings)
    labels = dev_rank.labels(settings, study)
    pairs = questions(study, old, new)
    grades = assess.grades_for(settings, study, labels.plainly_bad, "audit", pairs)
    return {
        "experiment": "development rankings before the gate",
        "people": len(old),
        "mornings": int(np.prod(old.shape[:2])),
        "primary": "full.first.good_share_change",
        "interval": "95% paired person-week percentile bootstrap, 10000 draws",
        "source": "synthetic dev profiles, reconstructed mornings, code and model grades",
        "candidate": state["method"],
        "selection": state["five_fold"],
        "locked": hash_json(state),
        "coverage": {name: coverage(settings, name) for name in ("fit", "audit")},
        "fitting_people": state["fit_people"],
        "agreement": {
            "fit": state["fit_agreement"],
            "audit": agreement(grades, labels.plainly_bad, labels.bad),
        },
        "first_transitions": transitions(old, new, grades),
        "unknowns": state["terms"],
        "grade_hash": hash_text((settings.root / STUDY / "audit.jsonl").read_text("utf-8")),
        "guard_findings": state["guard_findings"],
        "full": compare(old, new, grades, plain=labels.plainly_bad),
        "code": compare(old, new, labels.bad, plain=labels.plainly_bad),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("select", "lock", "prepare", "report"))
    action = parser.parse_args().action
    settings = load_settings()
    directory = settings.root / STUDY
    if action == "select":
        print(_json(assess.Fitting(settings).quality()))
    elif action == "lock":
        if (directory / "audit.jsonl").exists():
            raise ValueError("the reserved draw already exists")
        state = predictions(settings)[1]
        seal(directory / "lock.json", state)
        print("locked ranking", state["method"])
    elif action == "prepare":
        dev_record.export(settings, "audit")
        dev_record.snapshot(settings, "audit")
    else:
        result = report(settings)
        dest = directory / "reports" / "report.json"
        write_file(dest, _json(result))
        print(dest)
        print(_json(result["full"]["first"]))


if __name__ == "__main__":
    main()
