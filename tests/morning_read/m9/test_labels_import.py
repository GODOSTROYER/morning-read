"""The importer: what it refuses, what it stores, and that no invented grade gets anywhere.

Every grade in this file is invented, marked `synthetic: true` where it is read as a file, and
lives in a test's own folder.
"""

from __future__ import annotations

import inspect
import json
import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from typer.testing import CliRunner

from evals import report, run
from evals.judge_labels import SyntheticRefused
from morning_read import stats
from morning_read.cli import app
from morning_read.config import Settings
from morning_read.labels import grades, packet
from morning_read.labels.packet import Key, Question
from morning_read.schemas import HumanGrade
from tests.morning_read.m7a import _rehearsal as made

from ._labels_world import REPO, TODAY, files, page_data, panel, rater_file, sample, write_world

SENT, CHANGED = panel()
SAMPLE = sample(SENT, CHANGED)


def as_key(synthetic: bool) -> Key:
    return key_of(SAMPLE.slots, synthetic)


def key_of(drawn: Sequence[packet.Slot], synthetic: bool) -> Key:
    pairs: dict[tuple[str, str], list[packet.Slot]] = {}
    for slot in drawn:
        pairs.setdefault((slot.person_id, slot.opening_id), []).append(slot)
    questions = [
        Question(item_id=f"q{n:012d}", slots=slots)
        for n, (_, slots) in enumerate(sorted(pairs.items()))
    ]
    return Key(
        synthetic=synthetic, payment="This is not paid.", raters=["r1", "r2", "r3"],
        withdrawn=[], questions=questions, without_text=[],
    )  # fmt: skip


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
    assert len({row.slot_id for row in rows if row.is_primary}) == 240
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
    """PPI++ worked out by hand from the stored rows. The next test takes a file to the report."""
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


def test_an_invented_file_moves_the_report_as_expected_and_leaves_the_real_one(
    tmp_path: Path,
) -> None:
    """The whole way: files marked synthetic, the reader, `evals.run`, and a report in a folder."""
    judged = made.judge()
    drawn = made.sample(judged).sample
    assert drawn.synthetic
    key = key_of(drawn.slots, synthetic=False)  # as real as a key can look
    ids = sorted({(slot.person_id, slot.opening_id) for slot in drawn.slots})
    first = {pair for pair in ids[::7]}
    more = first | set(ids[::4])

    def reported(bad: set[tuple[str, str]], folder: Path) -> tuple[run.Contents, Any]:
        rows = []
        folder.mkdir()
        for rater in key.raters:
            path = folder / f"{rater}.jsonl"
            path.write_text(rater_file(key, rater, lambda p, o: 1 if (p, o) in bad else 3), "utf-8")
            with pytest.raises(ValueError, match="synthetic"):
                grades.read_file(path.read_text("utf-8"), key, TODAY)  # what `import` calls
            read = grades.read_file(path.read_text("utf-8"), key, TODAY, accept_synthetic=True)
            assert all(row.synthetic for row in read.rows)
            rows += read.rows
        contents = run.build(
            made.world(), "evaluate", corpus_kind="public", judge=judged, human=rows,
            draws=made.DRAWS,
        )  # fmt: skip
        report.write(made.SETTINGS, contents, folder / "report")
        return contents, json.loads((folder / "report" / "report.json").read_text("utf-8"))

    real = {
        path: path.read_bytes()
        for path in [*made.SETTINGS.reports.glob("report.*"), REPO.root / "docs" / "RESULTS.md"]
        if path.is_file()
    }
    (_, before), (contents, after) = reported(first, tmp_path / "a"), reported(more, tmp_path / "b")

    def value(data: Any, source: str) -> float:
        name = "bad_morning_rate"
        [row] = [r for r in data["metrics"] if (r["id"], r["label_source"]) == (name, source)]
        return float(row["value"])

    mornings: dict[tuple[str, int], tuple[float, bool]] = {}
    for slot in drawn.slots:
        if slot.sample == "H1" and slot.morning is not None:
            at = (slot.person_id, slot.morning)
            hit = (slot.person_id, slot.opening_id) in more
            mornings[at] = (1 / slot.inclusion_prob, hit or mornings.get(at, (0, False))[1])
    people = len(made.world().ids("evaluate"))
    by_hand = sum(weight for weight, hit in mornings.values() if hit) / (5 * people)
    assert value(after, "human") == pytest.approx(by_hand)
    assert value(after, "human") > value(before, "human")
    assert value(after, "combined") > value(before, "combined")
    assert value(after, "full") == value(before, "full")  # the judge alone does not move

    assert after["synthetic"] is True
    with pytest.raises(SyntheticRefused):
        report.write(made.SETTINGS, contents)
    assert all(path.read_bytes() == content for path, content in real.items())
    assert not (tmp_path / "evals").exists()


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
    packet.write_sample(settings, sample(SENT, CHANGED, synthetic=False))
    packet.export(settings, payment="This is not paid.")
    monkeypatch.setenv("MR_ROOT", str(settings.root))
    monkeypatch.setattr("morning_read.cli_labels.today", lambda: TODAY)
    return settings


def test_a_refused_file_changes_nothing(project: Settings, tmp_path: Path) -> None:
    before = files(project.root)
    key = packet.read_key(project)
    for number, changes in enumerate([{"synthetic": True}, {"synthetic": False, "consent": False}]):
        path = tmp_path / f"{number}.jsonl"
        path.write_text(rater_file(key, "r1", good, **changes), "utf-8")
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


def send(project: Settings, folder: Path, *raters: str, lines: int | None = None) -> str:
    """Files as those raters would send them, made up here and kept in the test's own folder."""
    key, paths = packet.read_key(project), []
    for rater in raters:
        text = rater_file(key, rater, good, synthetic=False).splitlines(keepends=True)
        paths.append(folder / f"{rater}.jsonl")
        paths[-1].write_text("".join(text[:lines]), "utf-8")
    return mr("import", *map(str, paths))


def tally(project: Settings) -> list[grades.Count]:
    return grades.counts(packet.read_sample(project), grades.load(project))


def mr(*words: str) -> str:
    done = CliRunner().invoke(app, ["labels", *words])
    assert done.exit_code == 0, done.output
    return done.output


def test_import_replaces_a_raters_rows_and_leaves_the_report(
    project: Settings, tmp_path: Path
) -> None:
    before = files(project.root)
    assert "No report was changed" in send(project, tmp_path, "r2", "r1")
    after = files(project.root)
    assert set(after) - set(before) == {"evals/human/grades.jsonl"}
    assert {name: after[name] for name in before} == before
    order = [(row.slot_id, row.rater) for row in grades.load(project)]
    assert order == sorted(order)
    # The same files again change nothing. A shorter one replaces what was there.
    send(project, tmp_path, "r2", "r1")
    assert files(project.root) == after
    send(project, tmp_path, "r1", lines=1)
    assert len({row.opening_id for row in grades.load(project) if row.rater == "r1"}) == 1


def test_every_drawn_slot_is_recorded_as_returned_or_not(project: Settings, tmp_path: Path) -> None:
    drawn = {slot.slot_id: slot for slot in SAMPLE.slots}
    assert "human labels 0 of 240 planned" in mr("status")
    said = send(project, tmp_path, "r1")
    back = sum(slot.primary == "r1" for slot in SAMPLE.slots)
    assert {row.slot_id for row in grades.load(project) if row.is_primary} == {
        slot.slot_id for slot in SAMPLE.slots if slot.primary == "r1"
    }
    h1, h2 = tally(project)
    assert (h1.drawn + h2.drawn, h1.returned + h2.returned) == (240, back)
    assert h1.lost + h2.lost == 240 - back and h1.line() in said and h2.line() in said
    assert f"H2: {h2.drawn} drawn, {h2.returned} returned, {h2.drawn - h2.returned} lost" in said
    # A morning has one main rater, so it comes back whole.
    mornings = {
        (s.person_id, s.morning): s.primary == "r1" for s in SAMPLE.slots if s.sample == "H1"
    }
    assert (h1.mornings_drawn, h1.mornings_returned) == (len(mornings), sum(mornings.values()))
    assert h2.mornings_drawn == 0 and "may still come" in said

    waiting = {row.rater: row for row in grades.still_open(project, packet.read_key(project))}
    assert waiting["r1"].main == waiting["r1"].shared == []
    for rater in ("r2", "r3"):
        assert waiting[rater].main == [s for s in sorted(drawn) if drawn[s].primary == rater]
        assert waiting[rater].shared == [s for s in sorted(drawn) if rater in drawn[s].others]
        assert f"{rater}: {len(waiting[rater].main)} main" in said
    assert waiting["r3"].main[0] in said

    said = send(project, tmp_path, "r2", "r3")
    assert [count.lost for count in tally(project)] == [0, 0]
    assert "How a new input reaches the page" in said and "may still come" not in said


def test_a_gap_is_never_filled_or_hidden(project: Settings, tmp_path: Path) -> None:
    send(project, tmp_path, "r1", "r2")
    send(project, tmp_path, "r3", lines=-1)  # all but the last pair
    stored = grades.load(project)
    gaps = {slot.slot_id for slot in SAMPLE.slots} - {r.slot_id for r in stored if r.is_primary}
    assert sum(count.lost for count in tally(project)) == len(gaps)
    # Grades that come from another draw are not counted at all.
    other = SAMPLE.model_copy(update={"slots": SAMPLE.slots[1:]})
    first = [row for row in read_all(REAL, good) if row.slot_id == SAMPLE.slots[0].slot_id]
    with pytest.raises(ValueError, match="another draw"):
        grades.counts(other, first)


def test_a_morning_with_a_gap_does_not_count_as_whole() -> None:
    slots = [slot for slot in SAMPLE.slots if slot.sample == "H1"]
    pairs = [(slot.person_id, slot.morning) for slot in slots]
    many = next(n for n, pair in enumerate(pairs) if pairs.count(pair) > 1)
    rows = [row for row in read_all(REAL, good) if row.slot_id != slots[many].slot_id]
    h1, h2 = grades.counts(SAMPLE, rows)
    assert (h1.lost, h2.lost) == (1, 0) and h1.mornings_drawn - h1.mornings_returned == 1


def test_a_withdrawal_deletes_the_grades_and_closes_the_code(
    project: Settings, tmp_path: Path
) -> None:
    send(project, tmp_path, "r1", "r2", "r3")
    kept = [row for row in grades.load(project) if row.rater != "r2"]
    said = mr("withdraw", "r2")
    assert "r2 (withdrawn): " in said and "count as lost" in said and "may still come" not in said
    assert grades.load(project) == kept
    assert "r2" not in grades.grades_path(project).read_text("utf-8")
    assert not packet.page_path(project, "r2").exists()
    # Their slots stay drawn, and are lost: never filled, never taken out of the count.
    assert sum(count.drawn for count in tally(project)) == 240
    assert sum(count.lost for count in tally(project)) > 60
    # The file they sent, if somebody kept it, is refused, and so is a second withdrawal.
    again = CliRunner().invoke(app, ["labels", "import", str(tmp_path / "r2.jsonl")])
    assert again.exit_code == 2 and "withdrawn" in again.output
    assert CliRunner().invoke(app, ["labels", "withdraw", "r2"]).exit_code == 2


def test_an_optional_replacement_gets_exactly_the_slots_of_who_withdrew(
    project: Settings, tmp_path: Path
) -> None:
    send(project, tmp_path, "r1", "r3")
    kept = grades.load(project)
    before = packet.read_key(project)
    pages = {rater: packet.page_path(project, rater).read_bytes() for rater in ("r1", "r3")}
    refused = CliRunner().invoke(app, ["labels", "replace", "r2"])
    assert refused.exit_code == 2 and "has not withdrawn" in refused.output
    mr("withdraw", "r2")
    copy = tmp_path / "copy"
    shutil.copytree(project.root, copy)
    said = mr("replace", "r2")
    after = packet.read_key(project)

    def renamed(slot: packet.Slot) -> dict[str, Any]:
        row = slot.row()
        new = {"r2": "r4"}
        row["primary"] = new.get(row["primary"], row["primary"])
        return {**row, "others": [new.get(other, other) for other in row["others"]]}

    # Same draw, same chances, same questions. Only the code changed, and nobody else's page.
    assert [slot.row() for slot in after.slots] == [renamed(slot) for slot in before.slots]
    assert [q.item_id for q in after.questions] == [q.item_id for q in before.questions]
    assert grades.load(project) == kept
    assert pages == {r: packet.page_path(project, r).read_bytes() for r in ("r1", "r3")}
    data = page_data(packet.page_path(project, "r4"))
    asked = {item["id"] for group in data["groups"] for item in group["items"]}
    mine = {q.item_id for q in before.questions if "r2" in (q.slots[0].primary, *q.slots[0].others)}
    assert asked == mine and data["rater"] == "r4" and f"r4.html: {len(mine)} pairs" in said

    # The rule is fixed: the same steps on a copy give the same files.
    packet.replace(Settings(copy), "r2")
    for name in ("owner_only/key.json", "for_raters/r4.html"):
        assert (copy / "work/labels" / name).read_bytes() == (
            project.root / "work/labels" / name
        ).read_bytes()

    send(project, tmp_path, "r4")
    assert [count.lost for count in tally(project)] == [0, 0]
    # The next one gets a fresh code, never one that was used before.
    mr("withdraw", "r4")
    mr("replace", "r4")
    assert packet.read_key(project).raters == ["r1", "r5", "r3"]


def test_the_repository_holds_no_invented_grade() -> None:
    """Fails if a synthetic or agent grade is ever committed, or a report counts grades early."""
    stored = grades.load(REPO)  # stops on any row that is not a person's
    tracked = subprocess.run(
        ["git", "ls-files", "work", "evals/human"], cwd=REPO.root, capture_output=True, text=True
    ).stdout.split()
    assert set(tracked) <= {
        "evals/human/grades.jsonl",
        "evals/human/refcheck.jsonl",
    }
    if packet.sample_path(REPO).exists():
        assert not packet.read_sample(REPO).synthetic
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
