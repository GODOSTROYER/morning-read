"""What a scored run publishes is on record and says where it came from (review after M7).

EVERYTHING HERE IS SYNTHETIC: the hand world of `_hand`, with invented people, postings and judge.

- Every policy and label source whose results on the people are published gets its line in
  `evals/panel_use.jsonl`, also when the Holm labels of the secondary policies could not be made.
- Rule breaks must be 0 at the threshold chosen with code labels too, once the judge's threshold
  decides what is sent, and the rows say which threshold they were counted at.
- Planted pairs that the judge never answered still count as mistakes, and the reason says how
  many there were.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from evals import judge_quality, report, run, secondary
from evals.freeze import FROZEN
from evals.panel_use import PANEL_USE
from evals.run import Contents
from evals.scored import NEW
from evals.secondary import CAPPED, JUDGEABLE, SECONDARY
from morning_read import replay
from morning_read.config import Settings
from morning_read.schemas import MetricRow
from tests.morning_read.m7a import _hand as hand
from tests.morning_read.m7a._hand import BASE, Place
from tests.morning_read.m7a._hand import NEW as NEW_SLATES
from tests.morning_read.m7a._rehearsal import SETTINGS


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    root = tmp_path / "repo"
    (root / "evals").mkdir(parents=True)
    return replace(SETTINGS, root=root)


def row(made: Contents, name: str, source: str) -> MetricRow:
    [found] = [r for r in made.metrics if (r.id, r.label_source) == (name, source)]
    return found


def scored_run(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, made: Contents
) -> set[tuple[str, str]]:
    """`run.main` on contents made beforehand: the lines it wrote, as (policy, label source)."""
    (settings.root / FROZEN).write_text("[]", "utf-8")
    monkeypatch.setattr(run, "load_settings", lambda: settings)
    monkeypatch.setattr(run, "scored_commit", lambda *_: "abc1234")
    monkeypatch.setattr(run, "evaluation", lambda _: made)
    monkeypatch.setattr(run, "keep_sample", lambda *_: "")
    monkeypatch.setattr(report, "write", lambda *_: None)
    monkeypatch.setattr(report, "targets", lambda *_: "")
    run.main(["--reason", "a test", "--date", "2026-01-01"])
    lines = (settings.root / PANEL_USE).read_text("utf-8").splitlines()
    return {(json.loads(line)["policy"], json.loads(line)["label_source"]) for line in lines}


def published(made: Contents, source: str) -> set[str]:
    """Policies with a value in some row of this label source."""
    return {
        r.id.split(":", 1)[1]
        for r in made.metrics
        if r.label_source == source and r.value is not None and ":" in r.id
    }


# --------------------------------------------------------------------------------------
# 1. A line for every policy that is published
# --------------------------------------------------------------------------------------


def test_a_secondary_policy_without_holm_labels_still_gets_its_line(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The effect of one secondary policy cannot be worked out, so none of the three gets a
    label or a comparison, yet their rows about the evaluation people are published."""
    flags = iter([True])
    monkeypatch.setattr(secondary, "missing", lambda _found: next(flags, False))
    made = run.build(hand.world(), "evaluate", corpus_kind="public", draws=hand.DRAWS)
    assert not [c for c in made.comparisons if c.role == "secondary"]
    assert set(SECONDARY) <= published(made, "code")
    lines = scored_run(settings, monkeypatch, made)
    assert {(policy, "code") for policy in (NEW, *SECONDARY)} <= lines
    assert all(source != "none" for _, source in lines)


def test_with_the_judge_each_published_label_source_gets_its_line(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(secondary, "missing", lambda _found: True)
    made = run.build(
        hand.world(), "evaluate", corpus_kind="public", judge=hand.judge(), draws=hand.DRAWS
    )
    assert not [c for c in made.comparisons if c.role == "secondary"]
    lines = scored_run(settings, monkeypatch, made)
    assert {(policy, "code") for policy in (NEW, *SECONDARY)} <= lines
    assert {(policy, "full") for policy in (NEW, *JUDGEABLE)} <= lines
    assert (CAPPED, "full") not in lines  # always scored by code, so never published as full


def test_the_lines_are_those_of_the_published_rows() -> None:
    """Invented rows: one with a value, one without, one that needs no labels."""
    made = run.contents(
        [
            row_of(f"d_bad:{JUDGEABLE[0]}", "code", 0.5),
            row_of(f"d_bad:{JUDGEABLE[1]}", "full", None),
            row_of(f"rule_breaks:{CAPPED}", "none", 0.0),
        ],
        synthetic=True,
    )
    assert run.uses(made) == {("code", JUDGEABLE[0])}


def row_of(name: str, source: str, value: float | None) -> MetricRow:
    if value is None:
        return MetricRow(
            id=name, value=None, low=None, high=None, n=None, unit="u", label_source=source,  # type: ignore[arg-type]
            interval_method=None, baseline_id=None, status="not_run", reason="invented",
        )  # fmt: skip
    return MetricRow(
        id=name, value=value, low=None, high=None, n=1, unit="u", label_source=source,  # type: ignore[arg-type]
        interval_method=None, baseline_id=None, status="ok", reason="invented",
    )  # fmt: skip


# --------------------------------------------------------------------------------------
# 2. Rule breaks at both thresholds
# --------------------------------------------------------------------------------------

FORBIDDEN_LATE = Place(0, 5, hand.FORBIDDEN[0], 0.45)
"""A job of the excluded employer, above the judged threshold of 0.3 and below that of code."""


def loose_code_world() -> hand.World:
    """Code calls the calibration jobs good, so its threshold lets everything through; the
    judge calls them bad, so its threshold stays at 0.3."""
    world = hand.world(
        base=(*BASE, FORBIDDEN_LATE),
        new=(*NEW_SLATES, FORBIDDEN_LATE),
        others=dict.fromkeys(SECONDARY, BASE),
    )
    world.labels["code"][5:, hand.at("cal")] = replay.GOOD
    return world


def test_a_rule_broken_only_at_the_code_threshold_fails_a_gate() -> None:
    made = run.build(
        loose_code_world(), "evaluate", corpus_kind="public", judge=hand.judge(), draws=hand.DRAWS
    )
    assert made.thresholds["code"]["risk"] != made.thresholds["full"]["risk"]
    for name in ("rule_breaks", f"rule_breaks:{NEW}"):
        found = row(made, name, "none")
        assert (found.value, found.status) == (0, "missed")  # the count at the judged threshold
        assert "at the threshold chosen with full labels: 0" in str(found.reason)
        assert "at the threshold chosen with code labels: 1" in str(found.reason)
        assert f"{name} (code threshold)" in made.gates_failed
        assert name not in made.gates_failed


def test_with_one_threshold_the_rows_are_as_before() -> None:
    made = run.build(hand.world(), "evaluate", corpus_kind="public", draws=hand.DRAWS)
    assert row(made, "rule_breaks", "none").reason is None
    assert made.gates_failed == ()


def test_clean_at_both_thresholds_names_both() -> None:
    made = run.build(
        hand.world(), "evaluate", corpus_kind="public", judge=hand.judge(), draws=hand.DRAWS
    )
    found = row(made, "rule_breaks", "none")
    assert found.status == "ok"
    assert "at the threshold chosen with full labels: 0" in str(found.reason)
    assert "at the threshold chosen with code labels: 0" in str(found.reason)
    assert made.gates_failed == ()


# --------------------------------------------------------------------------------------
# 3. Planted pairs without an answer
# --------------------------------------------------------------------------------------


def unanswered(good: int) -> hand.Judge:
    """A judge right on every clear pair it answered, with `good` clear good pairs unanswered."""
    judge = hand.judge(good_passed=60, bad_caught=60)
    gone = [p.pair_id for p in judge.planted if p.set == "clear" and p.answer == "good"][:good]
    answers = {k: v for k, v in judge.planted_answers.items() if k not in gone}
    return replace(judge, planted_answers=answers)


@pytest.mark.parametrize(("good", "status"), [(10, "withheld"), (5, "judge_error")])
def test_the_reason_counts_the_planted_pairs_without_an_answer(good: int, status: str) -> None:
    judge = unanswered(good)
    assert judge.quality == (60 - good, 60)
    assert judge_quality.quality_row(*judge.quality) == status
    made = run.build(hand.world(), "evaluate", corpus_kind="public", judge=judge, draws=hand.DRAWS)
    note = f"{good} of the 60 good and 0 of the 60 bad planted pairs have no answer from the judge"
    names = ["judge.specificity", "judge.sensitivity", f"d_bad:{NEW}"]
    names += ["bad_morning_rate"] if status == "withheld" else []
    for name in names:
        assert note in str(row(made, name, "full").reason), name


def test_wrong_answers_alone_keep_the_words_of_the_plan() -> None:
    judge = hand.judge(good_passed=50, bad_caught=60)
    made = run.build(hand.world(), "evaluate", corpus_kind="public", judge=judge, draws=hand.DRAWS)
    plain = judge_quality.consequence(*judge.quality)["text"]
    assert row(made, "bad_morning_rate", "full").reason == plain
    assert row(made, "judge.specificity", "full").reason == plain
