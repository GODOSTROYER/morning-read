"""A figure that docs/EVAL_PLAN.md quotes from the simulation is the one the committed file holds.

The owner allowed one correction of fact in section 5.3 on 25 December 2026: beside the earlier
review's "roughly a third", the plan gives the figure of the committed simulation and says that
the earlier simulation is not in the repository. The figure may not be typed by hand and may
not go stale, so this test reads it from `reports/sim.json`. `sentence()` prints the wording.
"""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal

from ._common import ROOT

PLAN = (ROOT / "docs" / "EVAL_PLAN.md").read_text(encoding="utf-8")
SECTION = PLAN[
    PLAN.index("### 5.3 One comparison sets the verdict") : PLAN.index("### 5.4 The rule")
]


def _percent(share: float) -> str:
    return str((Decimal(str(share)) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) + "%"


def _harmless_blocks() -> list[float]:
    report = json.loads((ROOT / "reports" / "sim.json").read_text(encoding="utf-8"))
    details = report["assumptions"]["case_details"]
    volumes = report["assumptions"]["settings"]["harmless_changed"]
    return [details[f"harmless@{volume}"]["worse_of_two_block"] for volume in volumes]


def sentence() -> str:
    """The wording for section 5.3, built from the committed simulation."""
    shares = _harmless_blocks()
    return (
        "That simulation is not in the repository. The committed one, `reports/sim.json`, "
        f"blocks a harmless change under that draft in {_percent(min(shares))} to "
        f"{_percent(max(shares))} of runs, over its {len(shares)} harmless cases "
        "(`worse_of_two_block`)."
    )


def test_the_plan_quotes_the_committed_simulation_beside_the_earlier_figure() -> None:
    assert "roughly a third" in SECTION
    assert sentence() in " ".join(SECTION.split())


def test_the_harmless_cases_are_the_ones_the_simulation_ran() -> None:
    shares = _harmless_blocks()
    assert len(shares) >= 2
    assert all(0.0 <= share <= 1.0 for share in shares)


if __name__ == "__main__":
    print(sentence())
