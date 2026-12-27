"""Recorder attribution on invented questions only. No answers or truth from the project."""

from pathlib import Path
from typing import Any

import pytest

from evals import inputs, metrics, report, results, run
from evals.judge_items import Asked
from evals.judge_plan import PLAN, JudgePlan
from morning_read.config import Settings
from morning_read.hashing import hash_text
from morning_read.model_client import fixture_key, write_file
from morning_read.recordings import AstraFixture, RecordingStore
from morning_read.schemas import Fixture
from morning_read.web import app, changes, evidence, names
from morning_read.web.report import Report
from tests.morning_read.r1._page import look_up, read, says


@pytest.fixture
def recorded(tmp_path: Path) -> Settings:
    settings = Settings(tmp_path)
    write_file(settings.prompts / "LOCK.json", '{"judge_fit@1": "", "judge_fit@2": ""}')
    asked = (
        *(Asked(1, "p", job) for job in "xyz"),
        *(Asked(2, "p", job, 1) for job in "abcd"),
        *(Asked(5, "p", job) for job in "abcd"),
    )
    plan = JudgePlan(
        asked,
        (),
        (),
        {"p": hash_text("p")},
        {job: (hash_text(job), hash_text(job)) for job in "xyzabcde"},
        hash_text("policy"),
    )
    write_file(tmp_path / PLAN, plan.to_json())
    store = RecordingStore(settings.fixtures)

    def add(one: Asked, astra: bool, grade: int | None = 2, prompt: str = "judge_fit@2") -> None:
        refs = plan.refs(one)
        row: dict[str, Any] = dict(
            key=fixture_key("judge_fit", prompt, refs, one.replicate),
            task="judge_fit",
            prompt_version=prompt,
            schema_version=1,
            model_role="judge",
            replicate=one.replicate,
            input_refs=refs,
            recorded_at="2026-12-27",
            pack_id="retry",
            usage=None,
            response=dict(grade=grade, cannot_tell=grade is None, why="invented", quote_ref=None),
        )
        if astra:
            store.add(
                [
                    AstraFixture(
                        **row,
                        recorded_by="codex-subagent",
                        target_model="gpt-6.3-astra",
                        effort="high",
                    )
                ]
            )
        else:
            store.add(
                [Fixture(**row, recorded_by="claude-code-subagent", target_model="claude-opus-5-6")]
            )

    for one in asked:
        if one.opening_id == "z" or one == Asked(5, "p", "d"):
            add(one, True, prompt="judge_fit@1")  # stale, so missing for this plan
        elif one == Asked(2, "p", "c", 1):
            add(one, True, None)  # accepted answer, excluded from repeat agreement
        else:
            add(one, one.opening_id == "y" or one == Asked(2, "p", "a", 1))
    add(Asked(5, "p", "e"), False)  # off plan, even though the prompt matches
    add(Asked(5, "p", "a"), False, prompt="judge_fit@3")
    return settings


def test_only_current_planned_answers_and_comparable_repeats_count(recorded: Settings) -> None:
    rows = run.recording_rows(recorded)
    assert {r.id.removeprefix("judge.recordings."): (r.value, r.n) for r in rows} == {
        "all_questions.opus": (6, 11),
        "all_questions.astra": (3, 11),
        "all_questions.missing": (2, 11),
        "planted_pairs.opus": (1, 3),
        "planted_pairs.astra": (1, 3),
        "planted_pairs.missing": (1, 3),
        "cross_recorder": (1, 2),
    }
    assert all(r.reason and r.label_source == "none" and not names.unnamed(r.id) for r in rows)
    assert len({names.metric_title(r.id) for r in rows}) == len(rows)


def limits(data: dict[str, Any]) -> str:
    figures = changes.all_figures(Report.model_validate(data))
    return (
        app.environment()
        .get_template("limits.html")
        .render(
            recordings=[f for f in figures if f.row.id.startswith("judge.recordings.")],
            measured=evidence.measurements({}),
            nav="limits",
            first_person="p",
            capture_date="2026-12-27",
            always="",
            conflict=None,
            has_report=True,
            missed=[],
            cards=[],
            stress=[],
            simulated=[],
            sections=[],
        )
    )


def test_public_pages_use_the_report_and_explain_pooling(recorded: Settings) -> None:
    morning = metrics.count("bad_morning_rate", 0, unit="mornings", source="code", why="invented")
    data = report.as_data(run.contents([morning, *run.recording_rows(recorded)], synthetic=True))
    page = results.render(data, None)
    assert page
    html = limits(data)
    for text in (report.markdown(data), page, html):
        assert "Claude Opus 5.5" in text and "medium" in text
        assert "GPT-6.3 Astra" in text and "high" in text
        assert "shuffled" in text and "different mix" in text and "repeat" in text
        assert "subagents" in text and "interchangeable" in text
    numbers = read(html).numbers
    assert len(numbers) == 14
    assert all(says(text, look_up(data, pointer)) for pointer, text in numbers)
    index = next(
        i for i, row in enumerate(data["metrics"]) if row["id"].endswith("all_questions.astra")
    )
    data["metrics"][index].update(value=17, n=31)
    assert "17 of 31" in (results.render(data, None) or "")
    html = limits(data)
    for field, value in (("value", 17), ("n", 31)):
        assert f'data-figure="/metrics/{index}/{field}"' in html and f">{value}</a>" in html


def test_no_recordings_leave_no_attribution(tmp_path: Path) -> None:
    assert run.recording_rows(Settings(tmp_path)) == []
    data = report.as_data(run.contents([], synthetic=True))
    assert results.render(data, None) is None
    assert "Astra" not in report.markdown(data) + limits(data)


def test_legacy_run_ignores_astra_under_an_old_prompt(recorded: Settings) -> None:
    write_file(recorded.prompts / "LOCK.json", '{"judge_fit@3": ""}')
    assert run.recording_rows(recorded) == []


def test_removal_keeps_recording_counts_and_thresholds(recorded: Settings) -> None:
    made = run.contents(run.recording_rows(recorded), synthetic=True)
    kept = inputs.Kept(("removed",), {"code": {"risk": {"0.10": 0.4}}}, {})
    again = run.after_removal(made, kept)
    assert again.thresholds == kept.thresholds
    assert tuple(row for row in again.metrics if row.id != run.REMOVED) == made.metrics
