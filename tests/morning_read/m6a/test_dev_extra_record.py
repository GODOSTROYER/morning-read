"""Invented assignments only, without a judge or a source posting."""

from pathlib import Path

import pytest

from evals import dev_extra_record as extra
from evals import dev_record as dr
from morning_read.config import Settings
from morning_read.model_client import canonical_json, write_file


def test_extra_inherits_identifiers_but_no_recordings(tmp_path: Path) -> None:
    settings = Settings(tmp_path)
    old = dr.side(settings)
    write_file(old.manifest, "existing identifiers")
    write_file(old.fixtures / "judge_fit" / "old", "")
    for name in ("LOCK.json", "judge_fit@1.md"):
        write_file(settings.prompts / name, name)
    new = extra.setup(settings)
    assert new == extra.side(settings) and new.root == settings.work / "dev-extra"
    assert new.manifest.read_bytes() == old.manifest.read_bytes()
    assert not (new.fixtures / "judge_fit").exists()
    write_file(new.manifest, "updated")
    assert extra.setup(settings).manifest.read_text() == "updated"
    assert old.manifest.read_text() == "existing identifiers"


def test_fresh_questions_use_only_fit_people_and_remaining_budget(tmp_path: Path) -> None:
    settings = Settings(tmp_path)
    study = tmp_path / dr.STUDY
    ids = tuple(f"p{i}" for i in range(20))
    fit = [dict(person=p, opening="old", content="seen", key=p) for p in ids]
    write_file(study / "fit.jsonl", "".join(canonical_json(row) + "\n" for row in fit))
    write_file(
        settings.reports / "report.json",
        '{"metrics":[{"id":"judge.recordings.all_questions.test","n":3900}]}',
    )
    write_file(study / "reports/report.json", '{"coverage":{"audit":{"assigned":78}}}')
    first = ("p0", "new", "fresh")
    extra._check_draw(settings, ids, [first, ("p1", "new", "fresh")])
    for bad in [
        [("p0", "old", "changed")],
        [("p0", "alias", "seen")],
        [("other", "new", "fresh")],
        [first, ("p0", "alias", "fresh")],
        [first, ("p0", "new", "changed")],
        [first, ("p1", "new", "fresh"), ("p2", "new", "fresh")],
    ]:
        with pytest.raises(ValueError):
            extra._check_draw(settings, ids, bad)
    with pytest.raises(ValueError):
        extra._check_draw(settings, (*ids[:-1], "other"), [first])
    assert not settings.work.exists()


def test_public_copy_is_read_only_and_private_plan_must_match(tmp_path, monkeypatch):
    settings = Settings(tmp_path)
    public = tmp_path / dr.STUDY / "extra.jsonl"
    private = extra.side(settings).work / "extra.jsonl"
    row = dict(person="a", opening="b", content="c", key=None, status="unavailable")
    text = canonical_json(row) + "\n"
    write_file(public, text)
    monkeypatch.setattr(dr, "committed_text", lambda *_: text)
    extra.verify_snapshot(settings, "extra")
    with pytest.raises(ValueError):
        extra.snapshot(settings, "extra")
    assert not settings.work.exists()
    write_file(private, text)
    extra.verify_snapshot(settings, "extra")
    changed = canonical_json(row | {"status": "plain"}) + "\n"
    write_file(private, changed)
    with pytest.raises(ValueError):
        extra.verify_snapshot(settings, "extra")
    write_file(public, changed)
    with pytest.raises(ValueError):
        extra.verify_snapshot(settings, "extra")
    for action in (extra.snapshot, extra.verify_snapshot):
        with pytest.raises(ValueError):
            action(settings, "fit")
