"""Prospective ranking work must leave the release and its test subjects alone."""

import numpy as np
import pytest

from evals import dev_rank as trial
from evals.pipeline import invented_world
from morning_read import engine, risk
from morning_read.config import load_settings


def test_only_original_dev_rows_are_parsed() -> None:
    rows = [
        {"person_id": "p0001", "split": "dev", "variant_of": None},
        {"person_id": "p0002", "split": "calibrate"},
        {"person_id": "p0003", "split": "evaluate"},
        {"person_id": "p0001_cue", "split": "dev", "variant_of": "p0001"},
    ]
    assert list(trial.dev_rows(rows)) == rows[:1]


def test_split_is_reproducible_and_disjoint() -> None:
    ids = [f"p{k:04d}" for k in range(1, 41)]
    fit, audit = trial.partition(ids)
    assert len(fit) == len(audit) == 20 and set(fit).isdisjoint(audit)
    assert set(fit + audit) == set(ids)
    assert trial.partition(ids[::-1]) == (fit, audit)
    for bad in (ids[:-1], ids[:-1] + ids[:1]):
        with pytest.raises(ValueError):
            trial.partition(bad)


def test_no_skills_does_not_look_like_observed_agreement() -> None:
    assert trial.overlap({"python"}, set()) == trial.overlap({"python"}, {"java"}) == 0
    assert (
        0
        < trial.overlap({"python"}, {"python"})
        < trial.overlap({"python", "sql"}, {"python", "sql"})
    )
    assert trial.overlap({"python"}, {"python", "java"}) < trial.overlap({"python"}, {"python"})


def test_unchanged_ranking_reproduces_engine_and_keeps_exposure() -> None:
    world = invented_world(load_settings(), dev=12, calibrate=0, evaluate=0)
    base = world.policy("base")
    a = trial.predict(world.scene, base, world.model, "baseline")
    expected = engine.run_slates(world.scene, base, world.model)
    np.testing.assert_array_equal(a.openings, expected.openings)
    np.testing.assert_array_equal(a.risks, expected.risks)
    assert len(risk.FEATURES) == 11
    for kind in ("skills", "lexical"):
        s = trial.predict(world.scene, base, world.model, kind)
        assert s.openings.shape == (12, 5, 3)
        for week in s.openings:
            jobs = week[week >= 0].tolist()
            assert len(jobs) == len(set(jobs))
            for day in week:
                companies = s.scene.corpus.company_of[day[day >= 0]].tolist()
                assert len(companies) == len(set(companies))
    with pytest.raises(ValueError):
        trial.predict(world.scene, base, world.model, "unknown")


def test_draw_prioritizes_mornings_and_never_reuses_pairs() -> None:
    a = np.array([[[1, 3, 4], [2, -1, -1]]])
    b = np.array([[[1, 3, 5], [3, -1, -1]]])
    assert trial.draw([a, b], 3) == [(0, 1), (0, 2), (0, 3)]
    assert set(trial.draw([a, b], 6)) == {(0, n) for n in range(1, 6)}
    with pytest.raises(ValueError):
        trial.draw([a, b[:, :1]], 6)
