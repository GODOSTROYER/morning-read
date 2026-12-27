"""Checks for precommitted methods and recording integrity, using invented cases."""

from pathlib import Path

import numpy as np
import pytest

from evals import dev_compare as dc
from evals import dev_record as recording
from evals import dev_study as experiment
from morning_read import packs
from morning_read.config import Settings
from morning_read.model_client import hash_text


def test_fewer_bad_jobs_is_better_and_signs_stay_in_original_units():
    a = np.array([[[0, 1, 2]], [[0, 1, 2]]])
    b = np.array([[[1, 2, 3]], [[0, 1, 2]]])
    grades = {(0, 0): 0, (0, 1): 3, (0, 2): 2, (0, 3): 2, (1, 0): 1, (1, 1): 2, (1, 2): 3}
    data = experiment.compare(a, b, grades)
    for n in ("first", "all"):
        for metric in ("bad_share_change", "bad_morning_change"):
            change = data[n][metric]
            assert change["difference"] < 0
            assert (change["better"], change["tied"], change["worse"]) == (1, 1, 0)
        change = data[n]["good_share_change"]
        assert change["difference"] > 0 and change["better"] == 1


def test_code_flag_is_not_a_judge_grade_and_empties_do_not_count_as_bad():
    slate = np.array([[[0, 1, -1], [2, -1, -1]]])
    bad = np.array([[False, True, False]])
    data = experiment.compare(slate, slate, bad)
    assert data["all"]["baseline"]["good"] == 2
    assert data["all"]["baseline"]["bad"] == 1
    assert data["first"]["baseline"]["bad"] == 0
    with pytest.raises(ValueError):
        dc.counts(slate, bad.astype(int), 3)


def test_plain_contradictions_distinct_from_failed_system_checks():
    a = np.array([[[0, 1, -1], [2, -1, -1]]])
    b = np.array([[[1, 0, -1], [2, -1, -1]]])
    plain = np.array([[False, True, False]])
    pair = experiment.compare(a, b, plain, plain=plain)
    assert pair["first"]["baseline"]["plain"] == 0
    assert pair["first"]["challenger"]["plain"] == 1
    assert pair["all"]["challenger"]["plain"] == pair["all"]["baseline"]["plain"] == 1


def test_reservation_cannot_be_overridden_before_lock(tmp_path, monkeypatch):
    s = Settings(tmp_path)

    def absent(_):
        raise ValueError("need lock first")

    monkeypatch.setattr(experiment, "locked", absent)
    for f in (recording.prepare, recording.export):
        with pytest.raises(ValueError, match="lock first"):
            f(s, "audit")
        with pytest.raises(TypeError):
            f(s, "audit", reserved=(None, []))
    assert not s.work.exists()


def test_changed_protocol_invalidates_seal(tmp_path: Path):
    p = tmp_path / "rule.py"
    p.write_text("rule = 1")
    first = experiment.source_hash(tmp_path, ("rule.py",))
    assert first == experiment.source_hash(tmp_path, ("rule.py",))
    p.write_text("rule = 2")
    assert first != experiment.source_hash(tmp_path, ("rule.py",))


def test_unanswered_is_only_final_after_the_last_allowed_attempt():
    key = "1" * 64
    state = packs._State()
    base = {"status": "asked", "key": key, "content": hash_text("job")}

    def check():
        return dc.verify_grade(
            base | recording.unanswered(state, key), "story", base["content"], "rules", False
        )

    for n in range(packs.MAX_TRIES):
        with pytest.raises(ValueError):
            check()
        state.rejected.setdefault(key, []).append(f"judge-{n + 1:04d}")
    assert check() is None
    with pytest.raises(ValueError):
        dc.verify_grade(
            base | {"exhausted": ["judge-0001"]}, "story", base["content"], "rules", False
        )


def test_if_recordings_are_present_they_must_match_committed_rows(monkeypatch, tmp_path):
    s = Settings(tmp_path)
    file = recording.side(s).work / "fit.jsonl"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.touch()
    recorded = {"person": "person", "key": "key", "grade": 1}
    monkeypatch.setattr(recording, "snapshot_rows", lambda *_: [recorded])
    monkeypatch.setattr(
        recording, "committed_text", lambda *_: '{"grade":1,"key":"key","person":"person"}\n'
    )
    public = s.root / recording.STUDY / "fit.jsonl"
    public.parent.mkdir(parents=True, exist_ok=True)
    public.write_text('{"grade":1,"key":"key","person":"person"}\n')
    recording.verify_snapshot(s, "fit")
    public.write_text('{"grade":2,"key":"key","person":"person"}\n')
    with pytest.raises(ValueError):
        recording.verify_snapshot(s, "fit")
    monkeypatch.setattr(recording, "committed_text", lambda *_: public.read_text())
    with pytest.raises(ValueError):
        recording.verify_snapshot(s, "fit")
