"""Blinding, source binding, ranking metrics and release isolation, on invented inputs."""

import json
from pathlib import Path

import numpy as np
import pytest

from evals import dev_compare as compare
from evals import dev_study as study
from morning_read.model_client import fixture_key, hash_text


def test_changes_in_either_ranking_or_identity_invalidate_lock(tmp_path: Path):
    slates = np.array([[[10, 20, -1]]])
    path = tmp_path / "experiment" / "lock.json"
    state = {"people": ["x"], "baseline": slates.tolist(), "other": slates.tolist()}
    with pytest.raises(ValueError):
        study.require_lock(path, state)
    study.seal(path, state)
    study.require_lock(path, state)
    before = path.read_bytes()
    for edit in ({"people": ["y"]}, {"baseline": [[[11, 20, -1]]]}, {"other": [[[20, 10, -1]]]}):
        with pytest.raises(ValueError):
            study.require_lock(path, state | edit)
        with pytest.raises(ValueError):
            study.seal(path, state | edit)
    assert path.read_bytes() == before
    assert json.loads(before) == state


def test_substituted_or_missing_replies_fail_closed():
    refs = {
        "posting": hash_text("posting"),
        "posting_text": hash_text("posted text"),
        "fit_policy": hash_text("policy"),
        "person": hash_text("story"),
    }
    row = {
        "status": "asked",
        "model": "gpt-6.3-astra",
        "effort": "high",
        "grade": 3,
        "refs": refs,
        "key": fixture_key("judge_fit", "judge_fit@1", refs),
        "content": refs["posting"],
    }

    def check(other):
        return compare.verify_grade(other, "story", refs["posting"], "policy", False)

    assert check(row) == 3
    assert check(row | {"grade": None}) is None
    for edit in (
        {"key": "wrong"},
        {"content": hash_text("oops")},
        {"refs": refs | {"person": "wrong"}},
        {"model": "another"},
        {"grade": -1},
        {"grade": True},
        {"grade": 4},
        {"effort": "low"},
    ):
        with pytest.raises(ValueError):
            check(row | edit)
    with pytest.raises(ValueError):
        check({k: v for k, v in row.items() if k != "grade"})


def test_one_pair_counted_twice_does_not_inflate_the_improvement():
    a = np.array([[[0, 1, 2], [3, -1, -1]], [[0, 1, -1], [-1, -1, -1]]])
    b = np.array([[[1, 0, 2], [3, -1, -1]], [[1, 0, -1], [-1, -1, -1]]])
    grades = {(0, 0): 1, (0, 1): 3, (0, 2): None, (0, 3): 2, (1, 0): 2, (1, 1): 2}
    result = study.compare(a, b, grades)
    assert result["first"]["baseline"]["good"] == 2
    assert result["first"]["challenger"]["good"] == 3
    assert result["first"]["good_share_change"]["difference"] == 0.25
    assert result["all"]["good_share_change"]["difference"] == 0
    assert result["all"]["baseline"]["bad"] == 2
    assert result["all"]["challenger"]["uncertain"] == 1
    assert result["first"]["baseline"]["empty"] == 1
    with pytest.raises(ValueError):
        study.compare(a, b[:1], grades)


def test_fitting_score_uses_order_and_includes_people_with_no_positive():
    values = np.array([0.8, 0.1, 0.2, 0.2])
    good = np.array([True, False, False, False])
    who = np.array([0, 0, 1, 1])
    score, win = compare.quality(values, good, who, np.arange(4), 2)
    assert score == pytest.approx(0.5 / np.log2(3)) and win == 0
    assert compare.quality(-values, good, who, np.arange(4), 2) == (0.5, 1)
