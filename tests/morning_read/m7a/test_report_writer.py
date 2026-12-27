"""The report files: the format of SCHEMAS section 7, the same bytes each time, no other number."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evals import components, judge_quality, pipeline, report, run
from evals.scored import NEW, OLD
from morning_read.schemas import Comparison, MetricRow
from morning_read.web.report import load_report
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS, world

ROOT = SETTINGS.root


@pytest.fixture(scope="module")
def written(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("report")
    contents = run.build(
        world(), "evaluate", corpus_kind="public", judge=made.judge(),
        others=components.rows(SETTINGS), draws=DRAWS,
    )  # fmt: skip
    report.write(SETTINGS, contents, folder)
    return folder


@pytest.fixture(scope="module")
def data(written: Path) -> Any:
    return json.loads((written / "report.json").read_text("utf-8"))


def test_the_file_has_the_schema_and_the_pages_can_read_it(written: Path, data: Any) -> None:
    assert set(data) <= {
        "metrics",
        "comparisons",
        "selftest",
        "opening_example",
        "synthetic",
        "scored",
    }
    for row in data["metrics"]:
        MetricRow.model_validate(row)
    stored = [Comparison.model_validate(row) for row in data["comparisons"]]
    assert [one.new for one in stored if one.role == "primary"] == [NEW, NEW]
    shown = load_report(written / "report.json")
    assert shown is not None and shown.opening_example is not None


def test_the_same_labels_give_the_same_bytes(written: Path, tmp_path: Path) -> None:
    again = run.build(
        world(), "evaluate", corpus_kind="public", judge=made.judge(),
        others=components.rows(SETTINGS), draws=DRAWS,
    )  # fmt: skip
    report.write(SETTINGS, again, tmp_path)
    for name in ("report.json", "report.md"):
        assert (tmp_path / name).read_bytes() == (written / name).read_bytes()


def numbers(found: Any) -> Iterator[float]:
    if isinstance(found, dict):
        for value in found.values():
            yield from numbers(value)
    elif isinstance(found, list):
        for value in found:
            yield from numbers(value)
    elif isinstance(found, int | float) and not isinstance(found, bool):
        yield float(found)


def test_every_number_in_a_table_is_in_the_json(written: Path, data: Any) -> None:
    held = {f"{value:.4g}" for value in numbers(data)}
    cells = 0
    for line in (written / "report.md").read_text("utf-8").splitlines():
        if not line.startswith("| `"):
            continue
        parts = [part.strip() for part in line.strip("|").split("|")]
        for cell in (parts[2], *parts[3].split(" to ")):
            if cell:
                cells += 1
                assert cell in held, line
    assert cells > 200


def test_the_report_names_who_judged_and_the_promise(written: Path) -> None:
    text = (written / "report.md").read_text("utf-8")
    assert "scored by code, not by a person or a model judge" in text
    assert "judged by a model" in text
    assert judge_quality.PROMISE in text
    assert "The published threshold comes from one draw of the 80" in text


def test_the_promise_is_in_the_words_of_the_spec() -> None:
    spec = (ROOT / "docs" / "SPEC.md").read_text("utf-8")
    [line] = re.findall(r"\*\*What it promises, in these words:\*\* \"([^\"]+)\"", spec)
    assert line == judge_quality.PROMISE


def test_a_better_baseline_is_named_first() -> None:
    def row(name: str, value: float, baseline: str | None = None) -> dict[str, Any]:
        return MetricRow(
            id=name, value=value, low=None, high=None, n=10, unit="share of mornings",
            label_source="code", interval_method=None, baseline_id=baseline, status="ok",
            reason="made up",
        ).row()  # fmt: skip

    rows = [
        row("good_sends_kept", 0.3, "similarity_cutoff.good_sends_kept"),
        row("similarity_cutoff.good_sends_kept", 0.4),
        row("bad_morning_rate", 0.1, "similarity_cutoff.bad_morning_rate"),
        row("similarity_cutoff.bad_morning_rate", 0.2),
    ]
    text = report.markdown({"metrics": rows, "comparisons": []})
    part = text.partition("## Where a simple baseline did better")[2].partition("\n## ")[0]
    assert "`similarity_cutoff.good_sends_kept` did better than `good_sends_kept`" in part
    assert "bad_morning_rate" not in part


def test_the_report_makes_no_banned_claim(written: Path) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from check_claims import find_claims  # type: ignore[import-not-found]
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    assert find_claims((written / "report.md").read_text("utf-8")) == []


# --------------------------------------------------------------------------------------
# Before the first scored run, and after it
# --------------------------------------------------------------------------------------


def test_before_the_first_scored_run_no_evaluation_person_is_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_: Any, **__: Any) -> None:
        pytest.fail("the real people were loaded")

    monkeypatch.setattr(pipeline, "load_world", refuse)
    waiting = report.pending(SETTINGS)
    assert not waiting.synthetic and waiting.comparisons == ()
    [rate] = [r for r in waiting.metrics if (r.id, r.label_source) == ("bad_morning_rate", "code")]
    assert (rate.status, rate.value, rate.reason) == ("not_run", None, "not yet run")
    # Nothing of the invented world that gave the names is left.
    known = {(r.id, r.label_source) for r in components.rows(SETTINGS)}
    for row in waiting.metrics:
        if (row.id, row.label_source) not in known and row.id != "human_labels":
            assert row.value is None and row.n is None, row.id
    assert report.as_data(waiting) == report.as_data(report.pending(SETTINGS))


def git(root: Path, *args: str) -> str:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    done = subprocess.run(["git", "-C", str(root), *who, *args], capture_output=True, text=True, check=True)  # fmt: skip
    return done.stdout.strip()


def test_a_changed_input_stops_the_rebuild(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    (tmp_path / "policies").mkdir()
    rule = tmp_path / "policies" / "base.yaml"
    rule.write_text("a: 1\n", "utf-8")
    git(tmp_path, "add", "policies")
    git(tmp_path, "commit", "-qm", "one")
    commit = git(tmp_path, "rev-parse", "HEAD")
    (tmp_path / "other.txt").write_text("not an input", "utf-8")
    report.check_unchanged(tmp_path, commit)
    rule.write_text("a: 2\n", "utf-8")
    with pytest.raises(report.Changed, match=r"policies/base\.yaml"):
        report.check_unchanged(tmp_path, commit)
    rule.write_text("a: 1\n", "utf-8")
    (tmp_path / "policies" / "new.yaml").write_text("a: 1\n", "utf-8")
    with pytest.raises(report.Changed, match=r"new\.yaml"):
        report.check_unchanged(tmp_path, commit)
    with pytest.raises(report.Changed, match="cannot compare"):
        report.check_unchanged(tmp_path, "0" * 40)


def test_the_last_scored_commit_is_read_from_the_record_of_use(tmp_path: Path) -> None:
    settings = replace(SETTINGS, root=tmp_path)
    assert report.last_scored(settings) is None
    path = tmp_path / report.PANEL_USE
    path.parent.mkdir(parents=True)
    lines = [{"policy": NEW, "commit": "a" * 40}, {"policy": "other", "commit": "b" * 40}]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), "utf-8")
    assert report.last_scored(settings) == "a" * 40


def test_every_input_of_a_scored_run_exists_or_is_still_to_come() -> None:
    to_come = {
        "evals/GATE_FROZEN.json", "evals/human", "evals/judge_plan.json", "fixtures/judge_fit",
    }  # fmt: skip
    gone = {name for name in run.SCORED if not (ROOT / name).exists()}
    assert gone <= to_come


def test_no_scored_run_before_the_freeze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run, "load_settings", lambda: replace(SETTINGS, root=tmp_path))
    monkeypatch.setattr(run, "evaluation", lambda _: pytest.fail("people were scored"))
    assert run.main(["--reason", "a test"]) == 1
    assert "not ready" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_the_path_runs_on_the_dev_people() -> None:
    """Real postings and dev people, without a number asserted. No evaluation person is loaded."""
    try:
        real = pipeline.load_world(SETTINGS, ("dev", "calibrate"))
    except FileNotFoundError as error:
        pytest.skip(str(error))
    contents = run.build(real, "dev", corpus_kind="public", draws=DRAWS)
    assert not contents.synthetic
    ids = set(real.ids("dev"))
    assert {p.person_id for c in contents.comparisons for p in c.people} <= ids
    found = {r.id: r for r in contents.metrics if r.label_source == "code"}
    assert found[f"d_bad:{NEW}"].n == len(ids)
    assert found[f"{OLD}.threshold"].status in ("ok", "not_run")
