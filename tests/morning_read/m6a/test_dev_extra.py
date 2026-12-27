"""Blind replication of a fixed ordering rule on previously unasked pairs of the fit half."""

import numpy as np
import pytest

from evals import dev_extra as extra
from evals import dev_rank
from evals.pipeline import invented_world
from morning_read import engine
from morning_read.config import load_settings


def test_full_pool_matches_engine_and_excluding_draw_preserves_repeat_and_company_limits():
    world = invented_world(load_settings(), dev=12, calibrate=0, evaluate=0)
    scene = world.scene
    policy = world.policy("base")
    study = dev_rank.Study(scene, policy, {})
    expected = engine.run_slates(scene, policy, world.model)
    mask = np.zeros((len(scene.panel.person_ids), len(scene.corpus.openings)), dtype=bool)
    assert expected.openings.shape == (12, 5, 3)
    full = extra.allocate(study, world.model, mask)
    np.testing.assert_array_equal(full, expected.openings)
    for i, week in enumerate(full):
        mask[i, week[week >= 0]] = True
    rest = extra.allocate(study, world.model, mask)
    for i, week in enumerate(rest):
        jobs = week[week >= 0].tolist()
        assert not mask[i, jobs].any()
        assert len(jobs) == len(set(jobs))
        for day in week:
            companies = scene.corpus.company_of[day[day >= 0]].tolist()
            assert len(companies) == len(set(companies))
    assert np.all(extra.allocate(study, world.model, np.ones_like(mask)) == -1)
    with pytest.raises(ValueError):
        extra.allocate(study, world.model, mask[:1])


def test_duplicate_content_under_another_opening_id_is_excluded_per_person():
    people = ("one", "two")
    hashes = ("x", "y", "x", "z")
    excluded = extra.exclusions(people, hashes, [("one", "x"), ("two", "z")])
    assert excluded.tolist() == [[True, False, True, False], [False, False, False, True]]
    with pytest.raises(ValueError):
        extra.exclusions(people, hashes, [("three", "x")])
    with pytest.raises(ValueError):
        extra.exclusions(people, hashes, [("one", "missing")])


def test_both_orders_share_jobs_and_only_first_choices_are_graded():
    a = np.array([[[0, 1, 2], [3, -1, -1]], [[0, 1, 2], [-1, -1, -1]]])
    b = np.array([[[2, 0, 1], [3, -1, -1]], [[0, 2, 1], [-1, -1, -1]]])
    assert sorted(extra.draw(a, b)) == [(0, 0), (0, 2), (0, 3), (1, 0)]
    for bad in (a[:1], a[:, :, 0:1], np.full_like(a, -1)):
        with pytest.raises(ValueError):
            extra.draw(a, bad)
    bad = b.copy()
    bad[0, 0, 1] = 3
    with pytest.raises(ValueError):
        extra.draw(a, bad)


def test_missing_grade_bounds_allow_both_outcomes_and_shared_pairs_cancel():
    a = np.array([[[0], [1], [2], [3], [-1]], [[0], [1], [2], [-1], [-1]]])
    b = np.array([[[0], [2], [3], [1], [-1]], [[1], [0], [2], [-1], [-1]]])
    # Independent toggles must be consistent for the same pair across days.
    with pytest.raises(ValueError):
        extra.draw(np.repeat(a, 3, axis=-1), np.repeat(b, 3, axis=-1))
    b = np.array([[[0], [4], [5], [6], [-1]], [[3], [1], [2], [-1], [-1]]])
    grades = {
        (0, 0): None,
        (0, 1): 2,
        (0, 2): None,
        (0, 3): 1,
        (0, 4): None,
        (0, 5): 2,
        (0, 6): 2,
        (1, 0): None,
        (1, 3): None,
        (1, 1): 2,
        (1, 2): 3,
    }
    data = extra.sensitivity(a, b, grades)
    assert data == dict(mornings=10, switched=4, unsupported=3, lower=-1, upper=3)
    with pytest.raises(ValueError):
        extra.sensitivity(a, b, {})
