"""The shipped policy files (docs/ARCHITECTURE.md section 6)."""

from __future__ import annotations

from itertools import product

import pytest

from morning_read import hashing, model_client
from morning_read.policies import (
    differences,
    load_policies,
    policy_hash,
    settings_changed,
    with_controls,
)
from morning_read.schemas import Policy

from ._engine_world import BASE, POLICIES, ROOT, STRETCH


def test_each_shipped_policy_differs_from_base_in_one_setting() -> None:
    assert {"base", "stretch-1y"} <= set(POLICIES)
    for name, policy in POLICIES.items():
        changes = settings_changed(BASE, policy)
        assert len(changes) == (0 if name == "base" else 1), (name, changes)
        assert policy.parent == (None if name == "base" else "base")
    assert differences(BASE, STRETCH) == {"checks.experience.short_tolerance_years": (0.0, 1.0)}


def test_the_opt_in_rule_is_the_one_setting_made_of_two_keys() -> None:
    years = "checks.experience.short_tolerance_years"
    who = "checks.experience.short_tolerance_who"
    opt_in = POLICIES["stretch-1y-opt-in"]
    assert differences(STRETCH, opt_in) == {who: ("all", "opted_in")}
    assert differences(BASE, opt_in) == {years: (0.0, 1.0), who: ("all", "opted_in")}
    assert settings_changed(BASE, opt_in) == ("experience shortfall (years and who)",)
    # Every other policy differs from base in exactly one key.
    others = POLICIES.keys() - {"base", "stretch-1y-opt-in"}
    assert all(len(differences(BASE, POLICIES[name])) == 1 for name in others)


def test_no_other_pair_of_keys_counts_as_one_setting() -> None:
    row = POLICIES["stretch-1y-opt-in"].row()
    row["checks"]["pay"]["on_unknown"] = "hold"
    assert len(settings_changed(BASE, Policy.model_validate(row))) == 2
    row = STRETCH.row()
    row["checks"]["experience"]["over_tolerance_years"] = 3.0
    assert len(settings_changed(BASE, Policy.model_validate(row))) == 2
    row = BASE.row()
    row["checks"]["experience"]["short_tolerance_who"] = "opted_in"
    with pytest.raises(ValueError, match="allows no years"):
        settings_changed(BASE, Policy.model_validate(row))


def test_the_hash_is_that_of_the_canonical_json() -> None:
    assert policy_hash(BASE) == model_client.hash_text(model_client.canonical_json(BASE.row()))
    assert policy_hash(BASE) != policy_hash(STRETCH)
    value = {"b": [1, 2.5, None], "a": "é"}
    assert hashing.canonical_json(value) == model_client.canonical_json(value)


def test_a_file_is_named_after_its_policy(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "other.yaml").write_text((ROOT / "policies" / "base.yaml").read_text())
    with pytest.raises(ValueError, match="holds a policy called base"):
        load_policies(tmp_path)


def test_the_five_controls_give_120_combinations() -> None:
    combinations = list(
        product(("flag", "hold"), (0, 1), (0.05, 0.10, 0.15, 0.20, 0.30), (1, 2, 3), (1, 14))
    )
    made = [
        with_controls(BASE, unknown=u, experience_tolerance=e, risk_level=r, daily_limit=d,
                      repeat_days=w)  # type: ignore[arg-type]
        for u, e, r, d, w in combinations
    ]  # fmt: skip
    assert len({policy_hash(policy) for policy in made}) == 120
    assert differences(BASE, with_controls(BASE)) == {}
    assert differences(STRETCH, with_controls(BASE, experience_tolerance=1)) == {}
    with pytest.raises(ValueError):
        with_controls(BASE, risk_level=0.12)
