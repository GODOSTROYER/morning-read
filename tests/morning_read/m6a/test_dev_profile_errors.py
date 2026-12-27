"""Explain changes in fixed predictions without modifying the predeclared analysis."""

import numpy as np
import pytest

from evals import dev_profile_errors as review


def test_assign_each_gain_or_loss_to_one_complete_combination_of_reasons():
    old = np.array([[0, 1, 0, -1], [1, 1, 1, 1]])
    new = np.array([[1, 0, 2, -1], [0, 2, 1, 1]])
    why = {
        "few_skills": np.array([[True, False, True], [True, False, False]]),
        "experience": np.array([[True, False, False], [False, False, False]]),
    }
    bad = np.logical_or.reduce(list(why.values()))
    assert review.explain(old, new, bad, why) == {
        "gains": {"experience + few_skills": 1},
        "losses": {"experience + few_skills": 1, "few_skills": 1},
    }
    with pytest.raises(ValueError):
        review.explain(old, new, bad, {"experience": why["experience"]})
    with pytest.raises(ValueError):
        review.explain(old, np.zeros_like(new), bad, why)
    with pytest.raises(ValueError):
        review.explain(old, new + 12, bad, why)


def test_explanation_is_bound_to_both_rankings_and_checks_totals():
    old = np.array([[[0, 1, -1]]])
    new = np.array([[[1, 0, -1]]])
    hashes = {k: review.hash_json(v.tolist()) for k, v in [("original", old), ("reordered", new)]}
    review.verify_orders(hashes, old, new)
    with pytest.raises(ValueError):
        review.verify_orders(hashes, new, old)
    with pytest.raises(ValueError):
        review.verify_orders(hashes, old, old)
    description = {"gains": {"few_skills": 2}, "losses": {"few_skills": 1, "role_family": 2}}
    assert "1 of 3" in review.describe(description, {"gained": 2, "lost": 3})
    with pytest.raises(ValueError):
        review.describe(description, {"gained": 2, "lost": 4})
