"""What the pages say of the state of things follows the files, not a sentence someone wrote."""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from typing import Any

import httpx
import pytest
import sqlalchemy as sa

from morning_read import build_db, db
from morning_read.config import Settings
from morning_read.web import example
from morning_read.web.demo import NEW, OLD, Demo, load
from morning_read.web.report import Report

from . import _world
from ._page import read
from .conftest import ROOT, serve


@pytest.fixture(scope="module")
def copy(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """The files that the pages read, in a folder of their own that a test may change."""
    root = tmp_path_factory.mktemp("copy")
    shutil.copytree(ROOT / "policies", root / "policies")
    shutil.copytree(ROOT / "reports", root / "reports", ignore=shutil.ignore_patterns("private"))
    (root / "data").mkdir()
    for name in ("cities.yaml", "skills.yaml", "title_families.yaml"):
        shutil.copy(ROOT / "data" / name, root / "data" / name)
    settings = Settings(root)
    settings.database.parent.mkdir(parents=True)
    build_db.build(Settings(ROOT), settings.database)
    return settings


def words_of(demo: Demo, path: str = "/limits") -> str:
    with serve(demo) as url:
        return read(httpx.get(url + path, trust_env=False, timeout=30).text).words


def test_the_hand_check_is_counted_from_its_file(copy: Settings) -> None:
    path = copy.reports / "fields.json"
    fields = json.loads(path.read_text("utf-8"))
    hand = fields["checked_by_a_person"]
    before = words_of(load(copy))
    assert f"{hand['checked']} of {hand['planned']} planned" in before
    for checked, sentence in ((0, "has not been done"), (7, "not finished"), (50, "is complete")):
        fields["checked_by_a_person"] = hand | {"checked": checked, "planned": 50}
        path.write_text(json.dumps(fields), "utf-8")
        text = words_of(load(copy))
        assert f"{checked} of 50 planned" in text and sentence in text
    path.unlink()
    assert "of 50 planned" not in words_of(load(copy))


def test_the_day_of_the_capture_is_the_one_stored(copy: Settings) -> None:
    demo = load(copy)
    assert "One, on 25 December 2026" in words_of(demo)
    connection = db.connect(copy.database)
    with connection.begin() as rows:
        table = sa.Table("meta", sa.MetaData(), autoload_with=connection)
        key, value = table.c.keys()
        rows.execute(
            table.update().where(table.c[key] == "capture_date").values({value: '"2026-12-28"'})
        )
    connection.dispose()
    assert "One, on 28 December 2026" in words_of(load(copy))


def graded(value: float, reason: str) -> Demo:
    demo = _world.demo()
    data: dict[str, Any] = _world.report(demo)
    rows = [r for r in data["metrics"] if r["id"] != "human_labels"]
    rows.append(_world.row("human_labels", value, "labels", "none", n=240, reason="Made up."))
    if value:
        rows.append(
            _world.row("bad_morning_rate", 0.1, "share of mornings", "human", reason=reason)
        )
    return replace(demo, report=Report.model_validate(data | {"metrics": rows}))


def test_grades_from_people_are_the_reports_count() -> None:
    counts = "human grades: 80 mornings drawn, 78 returned, 2 lost"
    none, some = words_of(graded(0, "")), words_of(graded(230, counts))
    assert "human labels 0 of 240 planned" in none and "No grade has come back yet" in none
    assert "human labels 230 of 240 planned" in some and counts in some
    assert "No grade has come back yet" not in some


def test_a_number_that_was_judged_names_its_judge() -> None:
    demo = _world.demo()
    data = _world.report(demo)
    data["metrics"] = [r for r in data["metrics"] if r["id"] != "bad_morning_rate"]
    data["metrics"].append(_world.row("bad_morning_rate", 0.12, "share of mornings", "full"))
    text = words_of(replace(demo, report=Report.model_validate(data)), "/")
    item = text[text.index("How many mornings contain") : text.index("Does the looser rule")]
    assert "Judged by a model, not by a person" in item and "To be judged" not in item


# --------------------------------------------------------------------------------------
# The first page moves off a posting that has closed
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["gone", "changed"])
@pytest.mark.parametrize("with_model", [True, False])
def test_the_first_page_leaves_a_job_that_closed_or_changed(status: str, with_model: bool) -> None:
    demo = _world.demo(with_model=with_model, with_report=False)
    first = demo.opening_example
    assert first is not None
    moved = _world.demo(with_model=with_model, with_report=False)
    moved.sightings = {first.opening_id: status}
    second = moved.opening_example
    assert second is not None and second.opening_id != first.opening_id
    assert second.decision_changed == first.decision_changed
    same = _world.demo(with_model=with_model, with_report=False)
    same.sightings = {first.opening_id: "live", second.opening_id: status}
    assert same.opening_example == first


def test_a_choice_in_the_report_is_made_again_once_its_job_closed() -> None:
    demo = _world.demo()
    chosen = demo.opening_example
    assert chosen is not None and demo.report is not None
    report = demo.report.model_copy(update={"opening_example": chosen})
    assert replace(demo, report=report).opening_example == chosen
    closed = replace(demo, report=report, sightings={chosen.opening_id: "gone"})
    again = closed.opening_example
    assert again is not None and again.opening_id != chosen.opening_id
    old, new = closed.ruled[OLD], closed.ruled[NEW]
    assert old.run is not None and new.run is not None
    tested = [p.person_id for p in closed.people.values() if p.split == "evaluate"]
    assert again == example.choose(
        closed.scene, tested, old.codes, new.codes, (old.run, new.run), closed.sightings
    )
    assert closed.build_hash != demo.build_hash


def test_the_status_file_is_read_and_a_trace_says_what_it_holds(copy: Settings) -> None:
    first = load(copy).opening_example
    assert first is not None
    row = {"opening_id": first.opening_id, "checked_at": "2027-01-04", "status": "gone"}
    file = copy.data / "refetch_status.jsonl"
    file.write_text(json.dumps(row) + "\n", "utf-8")
    demo = load(copy)
    file.unlink()
    assert demo.opening_example is not None
    assert demo.opening_example.opening_id != first.opening_id
    path = f"/?person={first.person_id}&opening={first.opening_id}"
    assert "It had closed at the last check." in words_of(demo, path)
    assert "make demo" in words_of(demo, "/") and "passed over" in words_of(demo, "/")
