"""The error analysis compares the same jobs under two definitions of usefulness."""

import numpy as np

from evals import dev_study as study


def test_compare_code_and_model_only_where_both_were_observed():
    plain = np.array([[True, False, False, False], [False, False, False, False]])
    bad = np.array([[True, False, True, False], [True, False, True, False]])
    grades = {(0, 0): 0, (0, 1): 1, (0, 2): 2, (0, 3): 3, (1, 0): 1, (1, 1): None, (1, 2): 3}
    result = study.agreement(grades, plain, bad)
    assert result == {
        "both_good": 1,
        "both_bad": 1,
        "code_good_only": 1,
        "judge_good_only": 2,
        "uncertain": 1,
        "plain": 1,
        "compared": 5,
    }
    assert study.agreement({}, plain, bad)["compared"] == 0


def test_paired_mornings_include_opposite_changes_and_empty_positions():
    a = np.array([[[0, 2], [2, 0], [1, 0], [3, -1], [-1, -1], [-1, -1]]])
    b = np.array([[[1, 0], [1, 2], [0, 1], [3, -1], [0, -1], [-1, -1]]])
    grades = {(0, 0): 2, (0, 1): 0, (0, 2): None, (0, 3): 3}
    result = study.transitions(a, b, grades)
    assert result == {
        "both_good": 1,
        "both_not_good": 2,
        "gained": 2,
        "lost": 1,
        "same_filled_job": 1,
        "both_empty": 1,
    }
    primary = study.compare(a, b, grades)["first"]
    assert (
        result["gained"] - result["lost"]
        == primary["challenger"]["good"] - primary["baseline"]["good"]
    )
