"""The simulation's own claims, and the committed `reports/sim.json`."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from evals import simulate as sim

from ._common import FAST, ROOT, load_rule

S = sim.Settings()
RULE = load_rule()
CASES = sim.cases(S, RULE)
SENT = 0.33  # near the pilot share of slots sent; any fixed value gives the same true effects


def test_the_cases_are_the_ones_the_plan_names() -> None:
    assert [(c.id, c.changed_per_week, c.d_bad, c.d_good) for c in CASES] == [
        ("harmless", 1.2, 0.0, 0.0), ("harmless", 2.0, 0.0, 0.0), ("harmless", 3.1, 0.0, 0.0),
        ("bad_at_margin", 1.2, 0.25, 0.0), ("good_at_margin", 1.2, 0.0, -0.50),
    ]  # fmt: skip
    assert (S.calibration_people, S.evaluation_people, S.alpha) == (80, 120, 0.10)
    assert S.cannot_tell == 0.05 and S.panels >= 1000 and S.draws == RULE["intervals"]["draws"]


def test_a_quarter_of_slate_jobs_is_bad_and_the_score_is_moderate() -> None:
    shares, risks = [], []
    for index in range(100 if FAST else 300):
        rng = np.random.default_rng((1, index))
        slates = sim.draw_jobs(S, sim.draw_employers(S, rng), sim.draw_people(200, rng), rng, False)
        shares.append(slates.bad.mean())
        risks.append(slates.risk.mean())
    error = np.std(shares) / math.sqrt(len(shares))
    assert abs(np.mean(shares) - 0.25) < 3 * error + 0.002
    assert abs(np.mean(risks) - np.mean(shares)) < 0.02  # calibrated on average


def test_exact_chances_match_brute_force() -> None:
    rng = np.random.default_rng(4)
    employers = sim.draw_employers(S, rng)
    slates = sim.draw_jobs(S, employers, sim.draw_people(60_000, rng), rng, swapped_in=False)
    sent, sent_good = sim.chance_sent(S, employers, 0.13)
    for k in (0, 1, 2):
        mine = slates.employer == k
        chosen = mine & (slates.risk <= 0.13)
        assert chosen.sum() / mine.sum() == pytest.approx(sent[k], abs=0.012)
        assert (chosen & ~slates.bad).sum() / mine.sum() == pytest.approx(sent_good[k], abs=0.012)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.key)
@pytest.mark.parametrize("lam", [None, 0.06, 0.25])
def test_the_true_effect_is_exact_at_every_threshold(case: sim.Case, lam: float | None) -> None:
    """Mean effect over people and employers equals the stated one within Monte Carlo error."""
    swap = sim.swap_rate(case, SENT)
    d_bad, d_good = [], []
    for index in range(150 if FAST else 1200):
        if lam is None:  # the threshold each panel chooses for itself
            panel = sim.draw_panel(S, case, swap, (7, index))
            old, new, cut = panel.old, panel.new, panel.lam
            old, new = old.part(slice(80, None)), new.part(slice(80, None))
        else:
            rng = np.random.default_rng((8, index))
            employers, people = sim.draw_employers(S, rng), sim.draw_people(120, rng)
            old, cut = sim.draw_jobs(S, employers, people, rng, swapped_in=False), lam
            new = sim.apply_change(S, case, swap, lam, employers, people, old, rng)
        sent_old, sent_new = old.risk <= cut, new.risk <= cut
        n = len(old.risk)
        d_bad.append(((sent_new & new.bad).sum() - (sent_old & old.bad).sum()) / n)
        d_good.append(((sent_new & ~new.bad).sum() - (sent_old & ~old.bad).sum()) / n)
    for found, stated in ((d_bad, case.d_bad), (d_good, case.d_good)):
        error = np.std(found) / math.sqrt(len(found))
        assert error < 0.04
        assert abs(np.mean(found) - stated) < 3.5 * error


def test_the_result_does_not_depend_on_workers() -> None:
    small = replace(S, panels=4, pilot_panels=8, label_panels=2, draws=200, harmless_changed=(1.2,))
    assert sim.simulate(small, workers=1) == sim.simulate(small, workers=3)


def test_settings_file_overrides_and_rejects_unknown_names(tmp_path: Any) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hidden_employer_sd": 0.9}))
    loaded = sim.Settings.load(path)
    assert loaded == replace(S, hidden_employer_sd=0.9)
    assert sim.input_hash(loaded) != sim.input_hash(S)
    path.write_text(json.dumps({"margin": 0.3}))
    with pytest.raises(ValueError, match="unknown"):
        sim.Settings.load(path)


# --- The committed report ---


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((ROOT / "reports" / "sim.json").read_text())
    return loaded


def test_report_was_made_by_the_current_code(report: dict[str, Any]) -> None:
    assert report["input_hash"] == sim.input_hash(S), "run `make sim` and commit reports/sim.json"
    assert set(report) == {"input_hash", "assumptions", "panels", "cases"}
    assert report["panels"] == S.panels >= 1000
    assert report["assumptions"]["model"] == sim.MODEL
    assert [(c["id"], c["changed_per_week"]) for c in report["cases"]] == [
        (c.id, c.changed_per_week) for c in CASES
    ]
    for case in report["cases"]:
        assert set(case) == {"id", "changed_per_week", "ship", "not_enough", "block"}
        details = report["assumptions"]["case_details"][f"{case['id']}@{case['changed_per_week']}"]
        assert sum(details["counts"].values()) == report["panels"]
        assert case["ship"] == details["counts"]["SHIP"] / report["panels"]
        assert case["block"] == details["counts"]["BLOCK"] / report["panels"]
        assert details["mean_changed_per_week"] == pytest.approx(case["changed_per_week"], rel=0.05)


def test_gate_false_block_at_most_7_percent(report: dict[str, Any]) -> None:
    harmless = [case["block"] for case in report["cases"] if case["id"] == "harmless"]
    assert len(harmless) == 3 and max(harmless) <= 0.07


def test_gate_false_ship_at_most_5_percent_at_each_margin(report: dict[str, Any]) -> None:
    at_margin = {case["id"]: case["ship"] for case in report["cases"] if case["id"] != "harmless"}
    assert set(at_margin) == {"bad_at_margin", "good_at_margin"}
    assert max(at_margin.values()) <= 0.05
