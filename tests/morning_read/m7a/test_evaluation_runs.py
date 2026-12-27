"""How often the evaluation people were scored: one row, counted from the record of use."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from evals import components, pipeline, report, run
from evals.panel_use import NO_POLICY, PANEL_USE, add_line
from evals.scored import NEW
from morning_read.config import Settings
from morning_read.schemas import MetricRow, PanelUse
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS


def use(policy: str) -> PanelUse:
    return PanelUse(
        date="2026-01-01", commit="abc1234", policy=policy, label_source="code", reason="a test"
    )


def runs(contents: run.Contents) -> MetricRow:
    [found] = [row for row in contents.metrics if row.id == "evaluation_runs"]
    return found


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    root = tmp_path / "repo"
    (root / "evals").mkdir(parents=True)
    return replace(SETTINGS, root=root)


def test_without_a_record_it_is_not_run(settings: Settings) -> None:
    row = components.evaluation_runs(settings)
    assert (row.status, row.value, row.label_source) == ("not_run", None, "none")
    assert row.reason == "no scored run is recorded yet"
    (settings.root / PANEL_USE).write_text("", "utf-8")
    assert components.evaluation_runs(settings) == row


def test_every_line_counts_also_a_repeat(settings: Settings) -> None:
    for policy in (NEW, NO_POLICY, NEW):
        add_line(settings.root, use(policy))
    row = components.evaluation_runs(settings)
    assert (row.status, row.value) == ("ok", 3)
    assert f"by policy: no matching policy 1, {NEW} 2" in str(row.reason)


def invented() -> run.Contents:
    return run.build(
        made.world(), "evaluate", corpus_kind="public", judge=made.judge(), draws=DRAWS
    )


def test_a_scored_run_counts_its_own_lines_and_a_rebuild_agrees(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """On the invented world; nothing is written to the real report."""
    (settings.root / "evals" / "GATE_FROZEN.json").write_text("[]", "utf-8")
    add_line(settings.root, use(NO_POLICY))
    contents, shown = invented(), []
    monkeypatch.setattr(run, "load_settings", lambda: settings)
    monkeypatch.setattr(run, "scored_commit", lambda *_: "abc1234")
    monkeypatch.setattr(run, "evaluation", lambda _: contents)
    monkeypatch.setattr(run, "keep_sample", lambda *_: "")
    write = report.write

    def to_a_folder(given: Settings, scored: run.Contents) -> None:
        shown.append(scored)
        write(given, scored, tmp_path / "out")

    monkeypatch.setattr(report, "write", to_a_folder)
    run.main(["--reason", "a test", "--date", "2026-01-01"])
    lines = (settings.root / PANEL_USE).read_text("utf-8").splitlines()
    assert len(lines) > 2
    assert runs(shown[0]).value == len(lines)

    monkeypatch.setattr(report, "check_unchanged", lambda *_: None)
    again = report.rebuild(settings)
    assert report.as_data(again) == report.as_data(shown[0])
    stored = json.loads((tmp_path / "out" / "report.json").read_text("utf-8"))["metrics"]
    assert [row for row in stored if row["id"] == "evaluation_runs"] == [runs(again).row()]


def test_before_the_first_report_earlier_looks_are_counted(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading scores of M5 used the same people, so they count without a matching policy."""
    monkeypatch.setattr(pipeline, "load_world", lambda *_: pytest.fail("people were loaded"))
    monkeypatch.setattr(report, "pending", lambda _: run.contents([], synthetic=False))
    add_line(settings.root, use(NO_POLICY))
    assert runs(report.rebuild(settings)).value == 1
