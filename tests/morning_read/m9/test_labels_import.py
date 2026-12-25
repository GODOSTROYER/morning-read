"""The importer: what it refuses, what it stores, and that no invented grade gets anywhere.

Every grade in this file is invented, marked `synthetic: true` where it is read as a file, and
lives in a test's own folder.
"""

from __future__ import annotations

import inspect
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from typer.testing import CliRunner

from morning_read import stats
from morning_read.cli import app
from morning_read.config import Settings
from morning_read.labels import grades, packet
from morning_read.labels.packet import Key, Question
from morning_read.schemas import HumanGrade

from ._labels_world import REPO, TODAY, files, panel, rater_file, sample, write_world

SENT, CHANGED = panel()
SAMPLE = sample(SENT, CHANGED)


def as_key(synthetic: bool) -> Key:
    pairs: dict[tuple[str, str], list[packet.Slot]] = {}
    for slot in SAMPLE.slots:
        pairs.setdefault((slot.person_id, slot.opening_id), []).append(slot)
    questions = [
        Question(item_id=f"q{n:012d}", slots=slots)
        for n, (_, slots) in enumerate(sorted(pairs.items()))
    ]
    return Key(synthetic=synthetic, questions=questions)


REAL, INVENTED = as_key(False), as_key(True)
"""The same design, once as if drawn from the real runs."""


def good(person_id: str, opening_id: str) -> int:
    return 2


# --------------------------------------------------------------------------------------
# What is refused
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("consent", [False, None, "true", 1])
def test_no_grade_without_consent(consent: Any) -> None:
    text = rater_file(REAL, "r1", good, synthetic=False, consent=consent)
    with pytest.raises(ValueError, match="no consent"):
        grades.read_file(text, REAL, TODAY)


@pytest.mark.parametrize("date", [None, "", "yesterday", "2027-02-30", "2027-01-10"])
def test_no_grade_without_a_date_of_consent(date: str | None) -> None:
    text = rater_file(REAL, "r1", good, synthetic=False, consent_date=date)
    with pytest.raises(ValueError, match="consent"):
        grades.read_file(text, REAL, TODAY)


@pytest.mark.parametrize("mark", [True, None, "false", 0])
def test_no_synthetic_grade(mark: Any) -> None:
    text = rater_file(REAL, "r1", good, synthetic=mark)
    with pytest.raises(ValueError, match="synthetic"):
        grades.read_file(text, REAL, TODAY)


@pytest.mark.parametrize(
    "rater", ["agent-1", "agent-r1", "Agent_7", "judge-run-0142", "r4", "Asha"]
)
def test_no_grade_from_an_agent_or_a_stranger(rater: str) -> None:
    text = rater_file(REAL, "r1", good, synthetic=False).replace('"r1"', f'"{rater}"')
    with pytest.raises(ValueError, match="agent" if rater not in ("r4", "Asha") else "one of r1"):
        grades.read_file(text, REAL, TODAY)


def test_one_bad_line_stops_the_whole_file() -> None:
    lines = rater_file(REAL, "r1", good, synthetic=False).splitlines(keepends=True)
    row = json.loads(lines[-1])

    def last(**changes: Any) -> str:
        return "".join(lines[:-1]) + json.dumps({**row, **changes})

    assert grades.read_file("".join(lines), REAL, TODAY).pairs == len(lines)
    for text, said in [
        (last(synthetic=True), f"line {len(lines)}: marked synthetic"),
        (last(consent=False), "no consent"),
        (last(grade=4), "less than or equal to 3"),
        (last(grade=None), "cannot_tell"),
        (last(cannot_tell=True), "cannot_tell"),
        (last(name="Asha"), "Extra inputs"),
        (last(item_id="q-unknown"), "not in this packet"),
        (last(item_id=json.loads(lines[0])["item_id"]), "twice"),
        ("".join(lines) + '{"item_id": ', "not readable"),
        ("", "no grade"),
    ]:
        with pytest.raises(ValueError, match=said):
            grades.read_file(text, REAL, TODAY)
    others = rater_file(REAL, "r2", good, synthetic=False)
    with pytest.raises(ValueError, match="was not given to r1"):
        grades.read_file(others.replace('"r2"', '"r1"'), REAL, TODAY)
    with pytest.raises(ValueError, match="second rater"):
        grades.read_file("".join(lines) + others, REAL, TODAY)


def test_a_packet_of_invented_people_cannot_be_imported() -> None:
    text = rater_file(INVENTED, "r1", good, synthetic=False)
    with pytest.raises(ValueError, match="invented people"):
        grades.read_file(text, INVENTED, TODAY)


# --------------------------------------------------------------------------------------
# What a file becomes
# --------------------------------------------------------------------------------------


def read_all(key: Key, grade: Callable[[str, str], int | None], **changes: Any) -> list[HumanGrade]:
    rows = []
    for rater in packet.RATERS:
        text = rater_file(key, rater, grade, **changes)
        rows += grades.read_file(text, key, TODAY, accept_synthetic=True).rows
    return rows


def test_a_file_becomes_the_rows_of_the_schema() -> None:
    rows = read_all(REAL, good)
    slots = {slot.slot_id: slot for slot in SAMPLE.slots}
    assert grades.collected(rows) == 240 == len({row.slot_id for row in rows if row.is_primary})
    for row in rows:
        slot = slots[row.slot_id]
        assert (row.sample, row.morning, row.person_id, row.opening_id, row.inclusion_prob) == (
            slot.sample, slot.morning, slot.person_id, slot.opening_id, slot.inclusion_prob,
        )  # fmt: skip
        assert row.is_primary == (row.rater == slot.primary)
        assert row.rater in (slot.primary, *slot.others)
    not_seen = read_all(REAL, good, saw_full_text=False)
    assert not any(row.saw_full_text for row in not_seen) and rows[0].saw_full_text


def test_a_posting_that_was_removed_stays_out() -> None:
    gone = SAMPLE.slots[0].opening_id
    text = rater_file(REAL, SAMPLE.slots[0].primary, good)
    read = grades.read_file(text, REAL, TODAY, removed=frozenset([gone]), accept_synthetic=True)
    assert read.removed > 0 and all(row.opening_id != gone for row in read.rows)


# --------------------------------------------------------------------------------------
# The combined estimate
# --------------------------------------------------------------------------------------


def h1_values(rows: list[HumanGrade], judge_bad: set[tuple[str, str]]) -> dict[str, Any]:
    """The arrays of `stats.h1_estimates`: one row per non-empty morning."""
    mornings: dict[tuple[str, int], list[str]] = {}
    for person_id, morning, opening_id in SENT:
        mornings.setdefault((person_id, morning), []).append(opening_id)
    human: dict[tuple[str, int], float] = {}
    chance: dict[tuple[str, int], float] = {}
    for row in rows:
        if row.sample == "H1" and row.is_primary:
            assert row.morning is not None
            at = (row.person_id, row.morning)
            bad = row.cannot_tell or (row.grade is not None and row.grade <= 1)
            human[at] = max(human.get(at, 0.0), float(bad))
            chance[at] = row.inclusion_prob
    keys = sorted(mornings)
    values = {
        "person": np.array([int(p[1:]) - 1 for p, _ in keys]),
        "judge": np.array(
            [float(any((p, o) in judge_bad for o in mornings[p, m])) for p, m in keys]
        ),
        "human": np.array([human.get(at, np.nan) for at in keys]),
        "inclusion": np.array([chance.get(at, 1.0) for at in keys]),
    }
    if "drawn" in inspect.signature(stats.h1_estimates).parameters:  # newer than this test
        values["drawn"] = np.array([at in human for at in keys])
    return values


def test_an_invented_file_changes_the_combined_estimate_as_expected() -> None:
    """PPI++ worked out by hand from the stored rows.

    To be completed on `evals/run.py`: the same file, given to the report path in a test folder.
    """
    everything = {(person, opening) for person, _, opening in SENT}
    ordered = sorted(everything)
    judge_bad = set(ordered[::6])
    # People agree with the judge except that they also find every eleventh job bad.
    people_bad = judge_bad | set(ordered[::11])

    def by(bad: set[tuple[str, str]]) -> Callable[[str, str], int | None]:
        return lambda person_id, opening_id: 1 if (person_id, opening_id) in bad else 3

    def estimates(bad: set[tuple[str, str]]) -> tuple[stats.LabelEstimates, dict[str, Any]]:
        values = h1_values(read_all(REAL, by(bad)), judge_bad)
        return stats.h1_estimates(**values, n_people=120, draws=300, seed=1), values

    same, _ = estimates(judge_bad)
    # Full agreement: whatever the judge's weight, the combined row stays between the others.
    ends = sorted([same.judge_only.estimate, same.human_only.estimate])
    assert ends[0] - 1e-9 <= same.combined.estimate <= ends[1] + 1e-9

    more, values = estimates(people_bad)
    assert more.judge_only.estimate == pytest.approx(same.judge_only.estimate)
    drawn = ~np.isnan(values["human"])
    weight = 1 / values["inclusion"][drawn]
    human = float((values["human"][drawn] * weight).sum()) / 600
    seen = float((values["judge"][drawn] * weight).sum()) / 600
    judge = float(values["judge"].sum()) / 600
    assert more.human_only.estimate == pytest.approx(human)
    assert more.combined.estimate == pytest.approx(human + more.judge_weight * (judge - seen))
    assert more.combined.estimate > same.combined.estimate


def test_one_grade_moves_the_human_row_by_its_weight() -> None:
    def rows(bad: tuple[str, str] | None) -> list[HumanGrade]:
        return read_all(REAL, lambda p, o: 0 if (p, o) == bad else 3)

    slot = next(slot for slot in SAMPLE.slots if slot.sample == "H1")
    before, after = (
        stats.h1_estimates(**h1_values(rows(bad), set()), n_people=120, draws=200, seed=1)
        for bad in (None, (slot.person_id, slot.opening_id))
    )
    assert before.human_only.estimate == 0
    assert after.human_only.estimate == pytest.approx(1 / slot.inclusion_prob / 600)


# --------------------------------------------------------------------------------------
# Nothing invented gets anywhere
# --------------------------------------------------------------------------------------


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    settings = write_world(tmp_path / "project")
    (settings.root / "reports").mkdir()
    (settings.root / "reports" / "report.json").write_text('{"metrics": []}\n', "utf-8")
    packet.write_json(packet.key_path(settings), REAL)
    monkeypatch.setenv("MR_ROOT", str(settings.root))
    return settings


def test_a_refused_file_changes_nothing(project: Settings, tmp_path: Path) -> None:
    before = files(project.root)
    for number, changes in enumerate([{"synthetic": True}, {"synthetic": False, "consent": False}]):
        path = tmp_path / f"{number}.jsonl"
        path.write_text(rater_file(REAL, "r1", good, **changes), "utf-8")
        done = CliRunner().invoke(app, ["labels", "import", str(path)])
        assert done.exit_code == 2 and str(path) in done.output
    assert files(project.root) == before


def test_synthetic_rows_are_neither_stored_nor_read_back(project: Settings) -> None:
    rows = grades.read_file(rater_file(REAL, "r1", good), REAL, TODAY, accept_synthetic=True).rows
    with pytest.raises(ValueError, match="never stored"):
        grades.store(project, "r1", rows)
    assert not grades.grades_path(project).exists() and grades.load(project) == []
    # Even if someone puts them there by hand, nothing that reads grades will count them.
    path = grades.grades_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row.row()) + "\n" for row in rows), "utf-8")
    with pytest.raises(ValueError, match="not a person's grade"):
        grades.load(project)


def test_import_replaces_a_rater_leaves_the_report_and_withdraw_deletes(
    project: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The way of a real file, with rows made up here and kept in the test's own folder."""
    monkeypatch.setattr("morning_read.cli_labels.today", lambda: TODAY)
    before = files(project.root)
    run = CliRunner()
    paths = []
    for rater in ("r2", "r1"):
        paths.append(tmp_path / f"{rater}.jsonl")
        paths[-1].write_text(rater_file(REAL, rater, good, synthetic=False), "utf-8")
    done = run.invoke(app, ["labels", "import", *map(str, paths)])
    assert done.exit_code == 0, done.output
    assert "No report was changed" in done.output and "of 240 planned" in done.output
    waiting = 240 - grades.collected(grades.load(project))
    assert waiting > 0 and f"{waiting} slots still have no grade" in done.output
    after = files(project.root)
    assert set(after) - set(before) == {"evals/human/grades.jsonl"}
    assert {name: after[name] for name in before} == before
    stored = grades.load(project)
    assert [(r.slot_id, r.rater) for r in stored] == sorted((r.slot_id, r.rater) for r in stored)

    # The same file again changes nothing. A shorter one replaces what was there.
    run.invoke(app, ["labels", "import", str(paths[1])])
    assert files(project.root) == after
    paths[1].write_text(paths[1].read_text("utf-8").splitlines()[0] + "\n", "utf-8")
    run.invoke(app, ["labels", "import", str(paths[1])])
    assert len({row.opening_id for row in grades.load(project) if row.rater == "r1"}) == 1

    for rater in ("r1", "r2"):
        assert run.invoke(app, ["labels", "withdraw", rater]).exit_code == 0
        assert all(row.rater != rater for row in grades.load(project))
    assert files(project.root) == before


def test_the_repository_holds_no_invented_grade() -> None:
    """Fails if a synthetic or agent grade is ever committed, or a report counts grades early."""
    stored = grades.load(REPO)  # stops on any row that is not a person's
    tracked = subprocess.run(
        ["git", "ls-files", "work", "evals/human"], cwd=REPO.root, capture_output=True, text=True
    ).stdout.split()
    assert set(tracked) <= {"evals/human/grades.jsonl", "evals/human/refcheck.jsonl"}
    if stored:
        return
    found = []

    def look(value: Any, where: str) -> None:
        if isinstance(value, dict):
            if value.get("label_source") in ("human", "combined") and value.get("status") == "ok":
                found.append(where)
            for name, child in value.items():
                look(child, f"{where}.{name}")
        elif isinstance(value, list):
            for number, child in enumerate(value):
                look(child, f"{where}[{number}]")

    for path in (REPO.root / "reports").glob("*.json"):
        look(json.loads(path.read_text("utf-8")), path.name)
    assert found == [], "a report shows a human result while no person has graded anything"
