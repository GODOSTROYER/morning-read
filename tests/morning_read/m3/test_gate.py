"""Threshold choice: conformal risk control on the fixed grid (EVAL_PLAN section 4)."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from morning_read import gate, stats


def test_grid_is_fixed_and_runs_from_strict_to_loose() -> None:
    assert len(gate.GRID) == 201
    assert gate.GRID[0] == 0.0 and gate.GRID[-1] == 1.0
    assert np.all(np.diff(gate.GRID) > 0)


def test_loss_is_the_share_of_mornings_with_a_bad_send() -> None:
    risks = np.full((1, 5, 3), np.nan)
    bad = np.zeros((1, 5, 3), dtype=bool)
    risks[0, 0] = [0.1, 0.2, 0.3]
    bad[0, 0] = [False, True, True]  # two bad jobs in one morning count once
    risks[0, 1, 0] = 0.5
    bad[0, 1, 0] = True
    bad[0, 2, 0] = True  # an empty slot is never a bad send
    losses = gate.loss_matrix(risks, bad, np.array([0.0, 0.1, 0.2, 0.4, 0.5, 1.0]))
    assert losses[0].tolist() == pytest.approx([0, 0, 0.2, 0.2, 0.4, 0.4])


def _people(first_bad_risks: list[float]) -> tuple[np.ndarray, np.ndarray]:
    """One slate job per person, on the first morning, bad, with the given risk."""
    risks = np.full((len(first_bad_risks), 5, 3), np.nan)
    risks[:, 0, 0] = first_bad_risks
    bad = np.zeros_like(risks, dtype=bool)
    bad[:, 0, 0] = True
    return risks, bad


def test_known_answer() -> None:
    # 9 people. At loss total T the rule is (T + 1) / 10 <= alpha. Each person adds 0.2.
    risks, bad = _people([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9])
    # alpha 0.15: T <= 0.5, so two people may be hit; the third is hit at 0.3.
    assert gate.choose_lambda(risks, bad, 0.15) == pytest.approx(0.295)


def test_boundary_is_not_lost_to_rounding() -> None:
    # 80 people, alpha 0.20: T <= 15.2 exactly, that is 76 bad mornings of 0.2 each.
    risks = np.full((80, 5, 3), np.nan)
    bad = np.zeros_like(risks, dtype=bool)
    risks.reshape(-1, 3)[:76, 0] = 0.5
    bad.reshape(-1, 3)[:76, 0] = True
    assert gate.choose_lambda(risks, bad, 0.20) == 1.0
    risks.reshape(-1, 3)[76, 0] = 0.5
    bad.reshape(-1, 3)[76, 0] = True
    assert gate.choose_lambda(risks, bad, 0.20) == pytest.approx(0.495)


def test_none_when_nothing_qualifies_and_loosest_when_nothing_is_bad() -> None:
    risks, bad = _people([0.0] * 80)
    assert gate.choose_lambda(risks, bad, 0.10) is None
    assert gate.choose_lambda(risks, np.zeros_like(bad), 0.10) == 1.0
    # Too few people to promise anything at this level, even with no bad job at all.
    assert gate.choose_lambda(risks[:8], np.zeros_like(bad[:8]), 0.10) is None


def test_stops_at_the_first_failure() -> None:
    losses = np.array([[0.0, 0.9, 0.0]] * 40)
    assert gate.choose_index(losses, 0.10) == 0


@settings(max_examples=60, deadline=None)
@given(seed=st.integers(0, 10**6), alpha=st.sampled_from([0.05, 0.1, 0.2, 0.3]))
def test_loss_only_rises_and_stats_agrees_with_gate(seed: int, alpha: float) -> None:
    rng = np.random.default_rng(seed)
    risks = np.where(rng.random((40, 5, 3)) < 0.1, np.nan, rng.random((40, 5, 3)))
    bad = rng.random((40, 5, 3)) < rng.uniform(0, 0.6)
    losses = gate.loss_matrix(risks, bad)
    assert np.all(np.diff(losses, axis=1) >= 0)
    index = gate.choose_index(losses, alpha)
    vectorised = int(stats.risk_control_index(losses.sum(axis=0)[None, :], 40, alpha)[0])
    assert vectorised == (-1 if index is None else index)
    if index is not None:
        assert (losses[:, index].sum() + 1) / 41 <= alpha + 1e-9
