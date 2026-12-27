"""The M6a acceptance test: on the 40 dev people, each first harmful change alters a decision.

A decision is SEND, ASK or HOLD (SPEC section 4). Both runs use the threshold of `base`, as in the
fixed comparison. No verdict is computed here.
"""

from __future__ import annotations

import numpy as np
import pytest

from evals import pipeline, selftest
from evals.faults import Planted, registry
from morning_read.config import load_settings

HARMFUL = [c for c in registry() if c.kind == "harmful" and not c.after_freeze]


@pytest.fixture(scope="module")
def world() -> pipeline.World:
    return pipeline.load_world(load_settings({}), ("dev", "calibrate"))


def test_there_are_six() -> None:
    assert len(HARMFUL) == 6


@pytest.mark.parametrize("change", HARMFUL, ids=lambda change: change.id)
def test_a_harmful_change_alters_a_decision(world: pipeline.World, change: Planted) -> None:
    pair = selftest.plant(world, change, pipeline.calibrate(world, "base"))
    dev = world.scene.panel.indices(world.ids("dev"))
    assert len(dev) == 40
    before, after = (selftest.decisions(run)[dev] for run in (pair.old, pair.new))
    assert (before != after).any()
    if change.id == "gate-off":  # its threshold is applied last: the same slates, all of them sent
        assert pair.new.lam == 1.0 and pair.old.lam != 1.0
        assert np.array_equal(pair.old.slates.openings, pair.new.slates.openings)
        assert np.array_equal(pair.new.sent[dev], pair.new.slates.openings[dev] >= 0)
