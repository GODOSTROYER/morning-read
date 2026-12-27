"""Reading policy files (docs/ARCHITECTURE.md section 6) and the five controls of the demo."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, Literal

import yaml

from morning_read.hashing import hash_json
from morning_read.schemas import Policy

IDENTITY: Final = frozenset({"id", "version", "parent", "summary"})
"""Keys that say which policy it is, not what it does."""
FLAGGED: Final = ("experience", "pay", "work_mode", "employment_type")
"""Checks whose unknowns the "unknown handling" control switches. The other three always hold."""
SHORTFALL: Final = (
    "checks.experience.short_tolerance_years",
    "checks.experience.short_tolerance_who",
)
SHORTFALL_NAME: Final = "experience shortfall (years and who)"
RISK_LEVELS: Final = (0.05, 0.10, 0.15, 0.20, 0.30)


def load_policy(path: Path) -> Policy:
    policy = Policy.model_validate(yaml.safe_load(path.read_text("utf-8")))
    if policy.id != path.stem:
        raise ValueError(f"{path.name} holds a policy called {policy.id}")
    return policy


def load_policies(folder: Path) -> dict[str, Policy]:
    """Every shipped policy, by id."""
    return {policy.id: policy for policy in map(load_policy, sorted(folder.glob("*.yaml")))}


def policy_hash(policy: Policy) -> str:
    return hash_json(policy.row())


def differences(old: Policy, new: Policy) -> dict[str, tuple[Any, Any]]:
    """Every setting that differs, as `checks.pay.on_unknown` to (old, new)."""
    before, after = _flat(old.row()), _flat(new.row())
    return {key: (before[key], after[key]) for key in before if before[key] != after[key]}


def settings_changed(old: Policy, new: Policy) -> tuple[str, ...]:
    """What changed as a reader would name it: one key is one setting, with one exception.

    The experience shortfall is one rule in two keys: how many years, and for whom. Limiting it
    to some people while it allows no years does nothing, so that is refused.
    """
    keys = list(differences(old, new))
    rule = new.checks.experience
    if SHORTFALL[1] in keys and rule.short_tolerance_who != "all":
        if rule.short_tolerance_years == 0:
            raise ValueError(f"{new.id} says who may be short of the minimum, but allows no years")
        if SHORTFALL[0] in keys:
            keys = [SHORTFALL_NAME, *(key for key in keys if key not in SHORTFALL)]
    return tuple(keys)


def _flat(row: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in row.items():
        if not prefix and key in IDENTITY:
            continue
        if isinstance(value, Mapping):
            flat |= _flat(value, f"{prefix}{key}.")
        else:
            flat[prefix + key] = value
    return flat


def with_controls(
    base: Policy,
    *,
    unknown: Literal["flag", "hold"] = "flag",
    experience_tolerance: Literal[0, 1] = 0,
    risk_level: float = 0.10,
    daily_limit: Literal[1, 2, 3] = 3,
    repeat_days: Literal[1, 14] = 14,
) -> Policy:
    """`base` under one of the 120 combinations of the five controls. Exploratory, never shipped."""
    if (
        unknown not in ("flag", "hold")
        or experience_tolerance not in (0, 1)
        or risk_level not in RISK_LEVELS
        or daily_limit not in (1, 2, 3)
        or repeat_days not in (1, 14)
    ):
        raise ValueError("not one of the 120 control combinations")
    row = base.row()
    row |= {"id": "exploratory", "parent": base.id, "summary": "One of 120 combinations"}
    for name in FLAGGED:
        row["checks"][name]["on_unknown"] = unknown
    row["checks"]["experience"]["short_tolerance_years"] = float(experience_tolerance)
    row["gate"]["alpha"] = float(risk_level)
    row["slate_size"] = daily_limit
    row["exposure"]["repeat_days"] = repeat_days
    return Policy.model_validate(row)
