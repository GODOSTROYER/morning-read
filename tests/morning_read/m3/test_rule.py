"""`evals/verdict_rule.yaml` says what docs/EVAL_PLAN.md sections 5.2 to 5.5 say."""

from __future__ import annotations

import re

from ._common import ROOT, load_rule

PLAN = (ROOT / "docs" / "EVAL_PLAN.md").read_text(encoding="utf-8").replace("\u2212", "-")
SECTION = PLAN[PLAN.index("### 5.4 The rule") : PLAN.index("### 5.5 Secondary policies")]
SECONDARY = PLAN[PLAN.index("### 5.5 Secondary") : PLAN.index("### 5.6 Margins and power")]


def _number(pattern: str, text: str = SECTION) -> float:
    found = re.search(pattern, text)
    assert found, pattern
    return float(found.group(1))


def test_block_rules_match_the_plan_or_the_one_permitted_remedy() -> None:
    block = load_rule()["block"]
    stated = _number(r"B2: the ([\d.]+)% bound of mean `d_bad` is above 0") / 100
    assert stated == _number(r"B4: .* its ([\d.]+)% bound is above 0") / 100
    assert _number(r"B3: the ([\d.]+)% bound of mean `d_good` is below 0") / 100 == 1 - stated
    level = block["B2"]["bound"]
    assert level in (stated, 0.01)  # 1% is the remedy of section 5.6
    assert block["B1"] == {"measure": "rule_breaks", "above": 0}
    assert block["B2"] == {"measure": "d_bad", "bound": level, "above": 0.0}
    assert block["B3"] == {"measure": "d_good", "bound": 1 - level, "below": 0.0}
    streak = _number(r"B4: mean `e_new - e_old` is at least ([\d.]+)")
    assert block["B4"] == {
        "measure": "d_empty3", "bound": level, "above": 0.0, "estimate_at_least": streak,
    }  # fmt: skip


def test_ship_conditions_match_the_plan() -> None:
    ship = load_rule()["ship"]
    assert ship["d_bad"] == {
        "bound": _number(r"the (\d+)% bound of `d_bad` ≤") / 100,
        "at_most": _number(r"bound of `d_bad` ≤ \*\*\+([\d.]+)\*\*"),
    }
    assert ship["d_good"] == {
        "bound": _number(r"the (\d+)% bound of `d_good` ≥") / 100,
        "at_least": _number(r"bound of `d_good` ≥ \*\*(-[\d.]+)\*\*"),
    }
    assert ship["d_empty3"] == {"estimate_below": _number(r"mean `e_new - e_old` below ([\d.]+)")}
    assert ship["bad_morning"] == {
        "estimate_at_most": _number(r"bad-morning point estimate ≤ ([\d.]+)"),
        "or_no_higher_than_old_if_old_above": _number(r"`base` is already above ([\d.]+)"),
    }
    assert (ship["d_bad"]["at_most"], ship["d_good"]["at_least"]) == (0.25, -0.50)


def test_steps_floor_and_uncertain_labels() -> None:
    rule = load_rule()
    table = re.findall(r"^\| (\d) \| .* \| \*\*([A-Z ]+)\*\*", SECTION, flags=re.M)
    by_step = {int(step): result for step, result in table}
    assert {step["step"]: step["result"] for step in rule["steps"]} == by_step
    assert [(step["step"], step["when"]) for step in rule["steps"]] == [
        (1, "no_changed_openings"),
        (2, "label_coverage_below_floor"),
        (3, "any_block_condition"),
        (4, "all_ship_conditions"),
        (5, "otherwise"),
    ]
    assert rule["comparison"] == "fixed"
    assert rule["label_coverage_floor"] == _number(r"Label coverage below (\d+)%") / 100
    uncertain = rule["label_uncertainty"]
    assert uncertain["cannot_tell"] == re.findall(r"`cannot_tell` = (bad|good)", SECTION)
    assert uncertain["unlabelled"] == ["worst", "best"]
    assert "to the worst and to the best case" in SECTION
    assert uncertain["on_disagreement"] == "NOT ENOUGH EVIDENCE"
    assert uncertain["rule_break_blocks_every_version"] is True


def test_intervals_and_secondary_rule() -> None:
    rule = load_rule()
    assert rule["intervals"]["draws"] == 10_000 and "10,000 paired draws" in PLAN
    assert rule["intervals"]["d_empty3"] == "people"
    assert "**Use the wider of A and B** for `d_bad` and `d_good`; A for `e`" in PLAN
    for effect in ("d_bad", "d_good"):
        assert rule["intervals"][effect] == "wider_of_people_and_people_by_company"
    secondary = rule["secondary"]
    assert "**harm** = three times the smallest one-sided p" in SECONDARY
    assert secondary["harm"]["multiplier"] == 3
    assert secondary["level"] == _number(r"Apply Holm at ([\d.]+)", SECONDARY)
    assert "Harm wins over within" in SECONDARY and secondary["precedence"] == ["harm", "within"]
    for label in secondary["labels"].values():
        assert f'"{label}"' in PLAN
        assert "SHIP" not in label and "BLOCK" not in label
