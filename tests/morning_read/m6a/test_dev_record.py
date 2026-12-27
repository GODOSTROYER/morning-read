"""Isolate the exploratory grades from the released fixture store."""

from pathlib import Path

import pytest

from evals import dev_record
from morning_read.config import Settings
from morning_read.model_client import TASKS


def test_isolation(tmp_path: Path) -> None:
    main = Settings(tmp_path)
    side = dev_record.side(main)
    assert side.root.is_relative_to(main.work)
    assert side.work.is_relative_to(main.work)
    assert side.fixtures.is_relative_to(main.work)
    assert side.prompts.is_relative_to(main.work)
    assert side.mode == "record" and not side.has_api_key


def test_draw_cannot_overspend_or_touch_either_other_split() -> None:
    ids = ("p0001", "p0002")
    pairs = [("p0001", "first"), ("p0002", "first")]
    dev_record.check_plan(pairs, ids, used=3998)
    for bad in (pairs + pairs[:1], [*pairs, ("p0003", "other")]):
        with pytest.raises(ValueError):
            dev_record.check_plan(bad, ids, used=0)
    with pytest.raises(ValueError):
        dev_record.check_plan(pairs, ids, used=3999)
    assert TASKS["judge_fit"].cap == 4000


def test_can_start_with_a_new_private_recording_directory(tmp_path: Path) -> None:
    main = Settings(tmp_path)
    for p in (main.prompts / "LOCK.json", main.prompts / "judge_fit@1.md", main.manifest):
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text("original")
    root = dev_record.setup(main)
    assert root.manifest.read_bytes() == main.manifest.read_bytes()
    root.manifest.write_text("recorded")
    assert dev_record.setup(main).manifest.read_text() == "recorded"
    assert main.manifest.read_text() == "original"
