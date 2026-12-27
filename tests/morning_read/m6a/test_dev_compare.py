"""Measure ranking, not the chance a job was shown, and never use a reserved label to fit."""

import numpy as np
import pytest

from evals import dev_compare as compare
from morning_read import risk


def test_unjudged_slots_do_not_disappear() -> None:
    jobs = np.array([[[0, 1, -1], [2, -1, -1]], [[-1, -1, -1], [-1, -1, -1]]])
    status = compare.counts(jobs, {(0, 0): 3, (0, 1): 1, (0, 2): None}, 1)
    assert status["good"].tolist() == [1, 0]
    assert status["bad"].tolist() == [1, 0]
    assert status["empty"].tolist() == [0, 2]
    assert status["uncertain"].tolist() == [1, 0]
    assert compare.counts(jobs, {(0, 0): 3, (0, 1): 1, (0, 2): None}, 3)["bad"].tolist() == [2, 0]
    with pytest.raises(ValueError):
        compare.counts(jobs, {(0, 0): 3}, 3)


def test_uncertainty_resamples_people_as_whole_weeks() -> None:
    d = np.array([5, -5, 0, 5, -5])
    x = compare.paired(d, 5)
    assert x == compare.paired(d, 5)
    assert x["difference"] == 0 and x["lower"] < 0 < x["upper"]
    assert (x["better"], x["worse"], x["tied"]) == (2, 2, 1)
    assert compare.paired(np.array([1, 1, 1]), 5)["lower"] == 0.2
    assert compare.paired(np.array([0, 0]), 5)["upper"] == 0


def test_one_person_cannot_contribute_to_their_own_fit():
    parts = list(compare.folds(tuple(f"p{k:04d}" for k in range(20))))
    assert len(parts) == 5
    assert sorted(i for _, test in parts for i in test) == list(range(20))
    assert all(len(a) == 16 and len(b) == 4 and not set(a) & set(b) for a, b in parts)


def test_contrasts_compare_good_and_bad_only_within_person():
    x = np.zeros((5, len(risk.FEATURES)))
    x[:, 0] = [1, 4, 9, 12, 28]
    who = np.array([0, 0, 1, 1, 2])
    bad = np.array([False, True, True, False, True])
    model = compare.pair_fit(x, bad, who)
    assert model.weights[0] == pytest.approx(0, abs=1e-10)
    other = compare.pair_fit(x, bad, np.array([0, 0, 1, 2, 3]))
    assert other.weights[0] > 0 and all(v == 0 for v in other.weights[1:])
    with pytest.raises(ValueError):
        compare.pair_fit(x, bad, np.arange(5))


def test_frozen_selection_uses_no_audit_data():
    summary = {
        "baseline": (1.0, 0.55),
        "one": (0.3, 0.4),
        "two": (0.3, 0.51),
        "three": (0.21, 0.75),
    }
    assert compare.choose(summary) == "two"
    assert compare.choose(dict(reversed(list(summary.items())))) == "two"
    with pytest.raises(ValueError):
        compare.choose({"baseline": (1.0, 0.5)})
