"""Example of using the measured order, preserving every release decision and trace."""

import json

import numpy as np
import pytest

from evals import dev_compare, dev_headroom, dev_preview, dev_results
from evals.pipeline import invented_world
from morning_read import engine
from morning_read.config import load_settings


def test_preview_is_the_signed_rule_and_does_not_edit_eligibility_or_the_slate():
    world = invented_world(load_settings(), dev=12, calibrate=0, evaluate=0)
    data = engine.run_slates(world.scene, world.policy("base"), world.model)
    original = data.openings.copy()
    scores = data.risks.copy()
    alternative = dev_preview.order(data)
    np.testing.assert_array_equal(data.openings, original)
    np.testing.assert_array_equal(data.risks, scores)
    np.testing.assert_array_equal(np.sort(alternative), np.sort(original))
    np.testing.assert_array_equal(alternative < 0, original < 0)
    assert not np.shares_memory(alternative, data.openings)
    specific = dev_compare.Specific(world.scene.corpus, world.scene.panel)
    skill = np.full(data.openings.shape, np.nan)
    for i, d, k in np.argwhere(original >= 0).tolist():
        skill[i, d, k] = specific._overlap[world.scene.panel.view_of[i, d], original[i, d, k]]
    expected = dev_headroom.rerank(original, data.feature("bm25_percentile"), skill)
    np.testing.assert_array_equal(alternative, expected)
    assert np.any(original != alternative)
    example = dev_preview.example(data)
    assert len(example) > 1 and example[0]["original_position"] != 1
    assert sorted(row["original_position"] for row in example) == list(range(1, len(example) + 1))
    assert all(
        set(row) == {"original_position", "opening", "search_rank", "skill_rank"} for row in example
    )
    assert all(row["opening"] in world.scene.corpus.opening_ids for row in example)
    json.dumps(example, allow_nan=False)


def test_tied_and_reversed_feature_orders_are_explained_by_midranks():
    assert dev_preview.midranks([3.0, 5.0, 5.0]) == [3.0, 1.5, 1.5]
    assert dev_preview.midranks([0.0, 0.0]) == [1.5, 1.5]
    assert dev_preview.midranks([0.5]) == [1.0]
    assert dev_preview.midranks([]) == []


def test_direction_check_counts_people_instead_of_jobs():
    assert dev_results.sign_check(3, 0) == 0.25
    assert dev_results.sign_check(0, 3) == 0.25
    assert dev_results.sign_check(5, 1) == pytest.approx(14 / 64)
    assert dev_results.sign_check(4, 4) == 1
    assert dev_results.sign_check(0, 0) == 1
