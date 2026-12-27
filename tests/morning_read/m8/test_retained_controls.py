"""An invented panel with complete code scores and independently varying judge coverage."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals import build_judge_labels, judge_plan
from evals.judge_labels import Judge
from morning_read import db
from morning_read.config import Settings
from morning_read.schemas import JudgeGradeStored
from morning_read.web import demo
from morning_read.web.report import Report
from tests.morning_read.r1 import _world as first
from tests.morning_read.r1._page import read

from . import _world
from .conftest import app_client
from .test_controls import TODAY, VERDICT, without_label


@pytest.fixture
def invented_world(monkeypatch: pytest.MonkeyPatch) -> demo.Demo:
    # No committed database or recorded messages are needed for the controls.
    monkeypatch.setattr(first, "recorded", lambda: {})
    return _world.demo(with_report=False)


def test_changed_jobs_count_model_answers_separately_from_code(invented_world: demo.Demo) -> None:
    world = invented_world
    world.report = Report.model_validate(_world.report(world))
    pairs = [
        (person.person_id, job)
        for person in world.report.comparisons[0].people
        for job in person.changed
    ]
    assert len(pairs) > 10 and all(pair in world.labels for pair in pairs)
    chosen = TODAY | {"experience": "1"}
    effects = []
    for count in (0, 1, len(pairs)):
        world.judged = frozenset(pairs[:count])
        with app_client(world) as client:
            response = client.post("/api/replay", json=chosen)
            page = read(client.get("/changes/explore", params=chosen).text).words
        body = response.json()
        assert body["changed"] == len(pairs)
        missing = len(pairs) - count
        assert body["not_judged"] == missing
        assert f"{missing} of {len(pairs)} changed jobs not judged" in page
        assert not VERDICT.search(without_label(response.text))
        assert not VERDICT.search(without_label(page))
        assert body["effects"] and "scored by code" in body["unit"]
        effects.append(body["effects"])
    assert effects[0] == effects[1] == effects[2]


def test_after_removal_keep_the_scored_code_limits(invented_world: demo.Demo) -> None:
    before = invented_world
    assert before.ruled["base"].run.sent.any()
    made = _world.report(before)
    made["metrics"].append(first.row("removed_after_scoring", 1, "postings", "none"))
    made["scored"] = {
        "input_hashes": {},
        "thresholds": {
            "code": {"risk": {"0.10": None, "0.20": 0.35}},
            "full": {"risk": {"0.10": 1.0, "0.20": 1.0}},
        },
    }
    made["selftest"]["scored"]["thresholds"] = {"code": {"risk": {"0.10": 1.0}}}
    world = _world.demo(with_report=False)
    world.report = Report.model_validate(made)
    with app_client(world) as client:
        body = client.post("/api/replay", json=TODAY | {"experience": "1"}).json()
        page = read(client.get("/changes/explore", params=TODAY).text).words
    assert body["sent"] == {"today": 0, "chosen": 0}
    assert "Jobs sent in all: 0, and 0 under today's rule" in page
    assert world.limit is None and world.limit_at(0.20) == 0.35


def test_selftest_limit_is_kept_before_the_first_report(invented_world: demo.Demo) -> None:
    made = _world.report(invented_world)
    made["selftest"]["scored"]["thresholds"] = {"code": {"risk": {"0.10": None}}}
    world = _world.demo(with_report=False)
    world.report = Report.model_validate({"selftest": made["selftest"]})
    assert world.limit is None
    assert world.limit_at(0.20) == invented_world.limit_at(0.20)


def test_the_demo_reads_only_answered_pairs_from_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invented_world: demo.Demo
) -> None:
    settings = Settings(tmp_path)
    path = tmp_path / "demo.sqlite"
    world = invented_world
    who = next(iter(world.people))
    one, two, three = world.corpus.opening_ids[:3]
    answer = JudgeGradeStored(grade=2, cannot_tell=False, why="Invented", quote_ref=None)
    unclear = JudgeGradeStored(grade=None, cannot_tell=True, why="Invented", quote_ref=None)
    judge = Judge(
        {(who, one): answer, (who, two): unclear, (who, three): None, (who, "gone"): answer},
        [],
        {},
    )
    database = db.connect(path)
    try:
        db.metadata.create_all(database)
        db.replace_labels(
            database,
            "code",
            [
                {
                    "person_id": who,
                    "opening_id": three,
                    "source": "code",
                    "rater": "code",
                    "replicate": 0,
                    "grade": "good",
                    "cannot_tell": False,
                }
            ],
        )
        with database.begin() as rows:
            db.add_rows(
                rows,
                db.PERSON,
                [
                    {
                        "person_id": who,
                        "display_name": "Invented",
                        "text_hash": "test",
                        "split": "evaluate",
                    }
                ],
            )
            db.add_rows(
                rows,
                db.OPENING,
                [
                    {c.name: job.row()[c.name] for c in db.OPENING.columns}
                    for job in world.corpus.openings
                ],
            )
    finally:
        database.dispose()
    monkeypatch.setattr(judge_plan, "load_judge", lambda _: judge)
    assert build_judge_labels.build(settings, path) == 2
    monkeypatch.setattr(
        db, "meta", lambda _: {"capture_date": first.made.CAPTURE, "corpus_kind": "invented"}
    )
    monkeypatch.setattr(db, "load_corpus", lambda *_: world.corpus)
    monkeypatch.setattr(demo.RulesReader, "load", lambda _: world.reader)
    monkeypatch.setattr(demo, "load_policies", lambda _: world.policies)
    loaded = demo.load(settings, path)
    assert loaded.judged == {(who, one), (who, two)}
    assert loaded.labels == {(who, three): "good"}
    monkeypatch.setattr(judge_plan, "load_judge", lambda _: None)
    assert build_judge_labels.build(settings, path) == 0
    assert not demo.load(settings, path).judged
