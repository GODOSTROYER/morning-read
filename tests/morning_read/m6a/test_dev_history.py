"""History is evidence for the two masked comparisons, independent of any local work folder."""

import json
import subprocess
from pathlib import Path

import pytest

from evals import dev_extra, dev_study, judge_items
from evals.dev_record import STUDY
from morning_read.config import load_settings
from morning_read.hashing import hash_json, hash_text

ROOT = load_settings({}).root


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8")


def added(path: Path) -> str:
    result = git("log", "--diff-filter=A", "--format=%H", "--", path.as_posix()).splitlines()
    assert len(result) == 1
    return result[0]


def get(commit: str, path: Path | str) -> str:
    return git("show", f"{commit}:{Path(path).as_posix()}")


@pytest.mark.parametrize(
    ("lock", "phase", "protocol"),
    [
        ("lock.json", "audit", dev_study.PROTOCOL),
        ("extra-lock.json", "extra", dev_extra.PROTOCOL),
    ],
)
def test_method_was_fully_recoverable_before_each_question_draw(lock, phase, protocol):
    path = STUDY / lock
    version = added(path)
    assert get(version, path) == (ROOT / path).read_text("utf-8")
    frozen = json.loads(get(version, path))
    assert frozen["protocol"] == hash_json({p: hash_text(get(version, p)) for p in protocol})
    assert hash_text(get(version, STUDY / "fit.jsonl")) == frozen.get(
        "fit", frozen.get("earlier_draw")
    )
    questions = STUDY / (phase + ".jsonl")
    drawn = added(questions)
    assert version != drawn and git("merge-base", version, drawn).strip() == version
    plan = [json.loads(row) for row in get(drawn, questions).splitlines()]
    current = [json.loads(row) for row in (ROOT / questions).read_text("utf-8").splitlines()]
    assert plan
    for given, row in zip(plan, current, strict=True):
        assert set(given) == {"person", "opening", "content", "status", "key"}
        assert given.items() <= row.items()


def test_new_questions_fit_the_budget_and_have_no_overlap_with_earlier_draw():
    original = added(STUDY / "lock.json")
    followup = added(STUDY / "extra-lock.json")
    lock = json.loads(get(original, STUDY / "lock.json"))
    extra = json.loads(get(followup, STUDY / "extra-lock.json"))
    fit = get(followup, STUDY / "fit.jsonl")
    assert lock["fit"] == extra["earlier_draw"] == hash_text(fit)
    assert fit == (ROOT / STUDY / "fit.jsonl").read_text("utf-8")
    base = get(followup, "reports/report.json")
    assert hash_text(base) == lock["base_report"]
    released = {
        m["n"]
        for m in json.loads(base)["metrics"]
        if m["id"].startswith("judge.recordings.all_questions.")
    }
    assert len(released) == 1
    development = json.loads(get(followup, STUDY / "reports/report.json"))
    assert hash_text(get(followup, STUDY / "audit.jsonl")) == development["grade_hash"]
    earlier = [json.loads(row) for row in fit.splitlines()]
    later = [
        json.loads(row)
        for row in get(added(STUDY / "extra.jsonl"), STUDY / "extra.jsonl").splitlines()
    ]
    assert {r["person"] for r in later} <= {r["person"] for r in earlier}
    assert {(r["person"], r["content"]) for r in earlier}.isdisjoint(
        (r["person"], r["content"]) for r in later
    )
    questions = sum(r["key"] is not None for r in earlier + later)
    assert (
        released.pop() + development["coverage"]["audit"]["assigned"] + questions <= judge_items.CAP
    )
