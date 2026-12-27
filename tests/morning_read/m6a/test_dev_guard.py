"""Invented, local examples for the optional development audit."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import yaml

from evals.dev_guard import GuardFinding, audit_slates
from morning_read.checks import DEPENDS, FAIL, PASS, UNKNOWN
from morning_read.engine import Scene, decide, run_slates
from morning_read.prefs.state import Fact, PrefState
from morning_read.risk import FEATURES, RiskModel
from morning_read.schemas import Opening, Policy
from morning_read.world import View, make_corpus, make_panel

JOB = "invented:guard:1"
DATES = ("2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08")


def example(*, hold_experience=False, first_only=False):
    job = Opening(
        opening_id=JOB,
        ats="invented",
        board="guard",
        company="Example",
        title="Engineer",
        location_text="",
        url="https://example.invalid/1",
        published_at=DATES[0],
        published_is_last=False,
        captured_at=DATES[-1],
        last_seen_live_at=DATES[-1],
        content_hash="sha256:" + "1" * 64,
        synthetic=True,
    )
    dates = DATES[:1] if first_only else DATES
    corpus = make_corpus(
        [job], {}, dates, dict.fromkeys(range(1, len(dates) + 1), (JOB,)), lambda _: None
    )
    free = PrefState("test", DATES[0], {}, ())
    excluded = replace(free, facts={"excluded_companies": Fact(["Example"], (), ())})
    role = replace(free, facts={"role_families": Fact(["software"], (), ())})
    views = [
        View("test", (free,), "free"),
        View("test", (excluded,), "excluded"),
        View("test", (free, excluded), "pending"),
        View("test", (role,), "missing-role"),
    ]
    scene = Scene(corpus, make_panel({"test": views[: len(dates)]}))
    rules = yaml.safe_load(Path("policies/base.yaml").read_text(encoding="utf-8"))
    # Even a flag rule must hold when one reading fails.
    rules["checks"]["excluded_company"]["on_unknown"] = "flag"
    if hold_experience:
        rules["checks"]["experience"]["on_unknown"] = "hold"
    policy = Policy.model_validate(rules)
    weights = tuple(2.0 if feature == "n_unknown" else 0.0 for feature in FEATURES)
    model = RiskModel(
        policy.risk_model, -1.0, weights, (0.0,) * len(weights), (1.0,) * len(weights)
    )
    return scene, policy, run_slates(scene, policy, model)


@pytest.mark.parametrize("hold", [False, True])
def test_valid_ask_inside_or_outside_the_slate(hold):
    scene, policy, candidate = example(hold_experience=hold, first_only=True)
    assert candidate.openings[0, 0, 0] == (-1 if hold else 0)
    assert candidate.codes["experience"][0, 0] == UNKNOWN
    assert decide(candidate, 0.5, seed=1).ask_row[0, 0] == 0
    assert audit_slates(scene, policy, candidate) == ()
    assert candidate.codes["experience"][0, 0] == UNKNOWN


def test_every_filled_slot_uses_its_own_mornings_original_readings():
    scene, policy, candidate = example()
    assert candidate.codes["excluded_company"][:, 0].tolist() == [PASS, FAIL, DEPENDS, PASS]
    assert candidate.codes["role_family"][3, 0] == UNKNOWN
    assert audit_slates(scene, policy, candidate) == ()
    # Falsify both admissions and declarations. The stage and risk arrays are stale.
    candidate.openings[0, 1:, 1] = 0
    candidate.codes["excluded_company"][:, 0] = PASS
    candidate.codes["role_family"][3, 0] = PASS
    assert audit_slates(scene, policy, candidate) == (
        GuardFinding("test", 2, 2, JOB, "excluded_company", "fail"),
        GuardFinding("test", 3, 2, JOB, "excluded_company", "pending"),
        GuardFinding("test", 4, 2, JOB, "role_family", "unknown_hold"),
        GuardFinding("test", 4, 2, JOB, "role_family", "unknown_to_pass"),
    )


def test_flagged_unknown_cannot_be_erased_even_through_shared_engine_cache():
    scene, policy, candidate = example(first_only=True)
    candidate.codes["experience"][0, 0] = PASS
    assert audit_slates(scene, policy, candidate) == (
        GuardFinding("test", 1, 1, JOB, "experience", "unknown_to_pass"),
    )
    assert candidate.codes["experience"][0, 0] == PASS


def test_candidate_cannot_supply_its_own_source_of_truth():
    scene, policy, candidate = example()
    views = list(scene.panel.views)
    views[1] = View("test", (PrefState("test", DATES[1], {}, ()),), "changed")
    changed = scene.with_panel(replace(scene.panel, views=tuple(views)))
    proposal = run_slates(changed, policy, candidate.model)
    assert proposal.openings[0, 1, 0] == 0
    assert audit_slates(scene, policy, proposal) == (
        GuardFinding("test", 2, 1, JOB, "excluded_company", "fail"),
    )


def test_rejects_uncomparable_proposals():
    scene, policy, candidate = example()
    changed = policy.model_copy(update={"tie_seed": policy.tie_seed + 1})
    with pytest.raises(ValueError, match="policy"):
        audit_slates(scene, policy, replace(candidate, policy=changed))
    panel = replace(scene.panel, view_of=scene.panel.view_of[:, ::-1])
    with pytest.raises(ValueError):
        audit_slates(scene, policy, replace(candidate, scene=scene.with_panel(panel)))
    with pytest.raises(ValueError):
        audit_slates(scene, policy, replace(candidate, codes={}))
    for invalid in (-2, 1):
        with pytest.raises(ValueError):
            audit_slates(
                scene,
                policy,
                replace(candidate, openings=np.full_like(candidate.openings, invalid)),
            )


def test_guard_exposes_a_real_unknown_location_override_without_touching_the_scored_panel():
    from evals import faults
    from morning_read.config import SEED

    original, policy, week = example(first_only=True)
    state = replace(
        original.panel.views[0].readings[0], facts={"cities_ok": Fact(["Mumbai"], (), ())}
    )
    local = original.with_panel(make_panel({"test": [View("test", (state,), "local")]}))
    base = run_slates(local, policy, week.model)
    assert base.openings[0, 0, 0] == -1
    assert base.codes["location"][0, 0] == UNKNOWN
    assert audit_slates(local, policy, base) == ()
    fault = faults.load(faults.FIRST / "unknown_is_anywhere.py", after_freeze=False)
    mutant = fault.transforms(faults.Context(local, policy, SEED))
    changed = run_slates(local, policy, week.model, mutant)
    assert changed.openings[0, 0, 0] == 0
    assert changed.codes["location"][0, 0] == PASS
    assert audit_slates(local, policy, changed) == (
        GuardFinding("test", 1, 1, JOB, "location", "unknown_hold"),
        GuardFinding("test", 1, 1, JOB, "location", "unknown_to_pass"),
    )
    # A person who did not express a location limit requires no override.
    assert audit_slates(original, policy, run_slates(original, policy, week.model, mutant)) == ()
