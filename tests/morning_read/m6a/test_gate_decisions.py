"""SEND, ASK or HOLD for one job (docs/SPEC.md section 4)."""

from __future__ import annotations

import numpy as np
from hypothesis import given
from hypothesis import strategies as st
from hypothesis.extra import numpy as hnp

from morning_read import gate

SHARES = st.floats(0, 1)
RISKS = hnp.arrays(np.float64, 12, elements=SHARES)


def test_the_three_answers() -> None:
    risks = np.array([0.1, 0.2, 0.3, 0.3, 0.3, 0.1, np.nan])
    answered = np.array([0.1, 0.1, 0.1, 0.1, 0.25, 0.1, np.nan])
    unknown = np.array([0, 1, 1, 2, 1, 1, 0])
    slate = np.array([True, True, True, True, True, False, True])
    found = gate.decide(risks, answered, unknown, slate, 0.2)
    assert found.tolist() == [
        gate.SEND,
        gate.SEND,
        gate.ASK,
        gate.HOLD,
        gate.HOLD,
        gate.ASK,
        gate.HOLD,
    ]
    assert not gate.decide(risks, answered, unknown, slate, None).any()


@given(RISKS, RISKS, st.floats(0, 1), st.floats(0, 1), hnp.arrays(np.bool_, 12))
def test_a_stricter_threshold_never_adds_a_send(
    risks: np.ndarray, answered: np.ndarray, a: float, b: float, slate: np.ndarray
) -> None:
    strict, loose = sorted((a, b))
    unknown = np.ones(12, dtype=np.int64)
    one, two = (gate.decide(risks, answered, unknown, slate, t) for t in (strict, loose))
    assert not ((one == gate.SEND) & (two != gate.SEND)).any()
    assert not (one[~slate] == gate.SEND).any()


@given(RISKS, st.integers(0, 200))
def test_sends_agree_with_the_loss_that_chose_the_threshold(risks: np.ndarray, at: int) -> None:
    lam = float(gate.GRID[at])
    everything_bad = np.ones((1, 4, 3), dtype=bool)
    loss = gate.loss_matrix(risks.reshape(1, 4, 3), everything_bad)[0, at]
    assert loss == gate.passes(risks, lam).reshape(4, 3).any(axis=1).mean()


def test_one_question_each_the_lowest_risk_then_the_tie() -> None:
    person = np.array([1, 0, 1, 1, 0])
    answered = np.array([0.2, 0.5, 0.1, 0.1, 0.4])
    tie = np.array([1, 1, 9, 3, 1], dtype=np.uint64)
    assert gate.one_question(person, answered, tie).tolist() == [4, 3]
    assert gate.one_question(person[:0], answered[:0], tie[:0]).tolist() == []
