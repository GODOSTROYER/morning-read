"""Same jobs, different order, never infer a missing grade from a score."""

import numpy as np
import pytest

from evals import dev_headroom as room


def test_only_reorders_the_same_filled_slots_and_shares_ties():
    old = np.array([[[1, 2, 3], [0, 4, -1], [5, -1, -1], [-1, -1, -1]]])
    a = np.array([[[0.2, 0.6, 0.5], [0.8, 0.4, np.nan], [0, np.nan, np.nan], [np.nan] * 3]])
    b = np.array([[[0.1, 0.9, 0.9], [0.4, 0.8, np.nan], [1, np.nan, np.nan], [np.nan] * 3]])
    result = room.rerank(old, a, b)
    assert result.tolist() == [[[2, 3, 1], [0, 4, -1], [5, -1, -1], [-1, -1, -1]]]
    np.testing.assert_array_equal(np.sort(old), np.sort(result))
    np.testing.assert_array_equal(room.rerank(old, b, a), result)
    np.testing.assert_array_equal(room.rerank(old, a * 0, b * 0), old)
    assert old[0, 0, 0] == 1
    a[0, 0, 0] = np.nan
    with pytest.raises(ValueError):
        room.rerank(old, a, b)


def test_same_unknown_pair_cancels_and_different_unknowns_are_bounded():
    old = np.array([[[1, 2, 3], [4, 5, -1], [6, 7, -1], [8, 9, -1], [10, 11, 12], [-1, -1, -1]]])
    new = old.copy()
    new[0, 1:5, :2] = old[0, 1:5, :2][:, :, ::-1]
    # 1 unobserved and unchanged. Then a sure gain, possible loss,
    # possible gain, and either outcome. All six mornings count.
    labels = {(0, 4): None, (0, 5): 2, (0, 6): 3, (0, 8): 0}
    got = room.bound(old, new, labels)
    assert got == dict(mornings=6, switched=4, unsupported=3, lower=-1, upper=3)
    assert room.bound(old, old, {})["lower"] == room.bound(old, old, {})["upper"] == 0
    wrong = new.copy()
    wrong[0, 0, 2] = 43
    with pytest.raises(ValueError):
        room.bound(old, wrong, labels)


def test_ceiling_explains_all_first_choice_misses():
    slate = np.array([[[1, 2, 3], [4, 5, -1], [6, 7, -1], [-1, -1, -1], [8, -1, -1]]])
    labels = {(0, j): v for j, v in enumerate([0, 2, 3, 1, 0, 2, 1, None, 0])}
    result = room.decompose(slate, labels)
    assert result == {
        "good_first": 1,
        "good_later_only": 1,
        "no_good_choice": 2,
        "empty": 1,
        "mornings": 5,
    }
    with pytest.raises(ValueError):
        room.decompose(slate, {})
