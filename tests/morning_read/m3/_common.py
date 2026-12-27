"""Shared helpers for the M3 tests: dataset counts and the coverage bands they imply."""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
FAST = os.environ.get("MR_FAST") == "1"
FULL_COUNT = 1000
DATASETS = 200 if FAST else FULL_COUNT


def load_rule() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(
        (ROOT / "evals" / "verdict_rule.yaml").read_text(encoding="utf-8")
    )
    return loaded


def slack(rate: float, datasets: int = DATASETS) -> float:
    """How far a band stated for 1,000 datasets widens at a smaller count.

    Three standard errors of a share at ``datasets``, less the same at 1,000. Zero in the full
    run, so the full run always uses the band exactly as MILESTONES states it.
    """
    error = math.sqrt(rate * (1 - rate))
    return 3 * error * (1 / math.sqrt(datasets) - 1 / math.sqrt(FULL_COUNT))
