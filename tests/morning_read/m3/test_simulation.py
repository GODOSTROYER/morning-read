"""The simulation's own claims, and the committed `reports/sim.json`."""

from __future__ import annotations

import copy
import json
import math
import os
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from evals import simulate as sim
from morning_read import gate, stats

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
    small = replace(
        S, panels=4, pilot_panels=8, label_panels=2, label_sets=5, label_reference=2000,
        draws=200, harmless_changed=(1.2,),
    )  # fmt: skip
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


# --- Wiring: the panel uses the real rules, the right rows and both codings ---


def one_panel() -> tuple[sim.Panel, sim.Slates, sim.Slates]:
    panel = sim.draw_panel(S, CASES[2], sim.swap_rate(CASES[2], SENT), (31, 0))
    evaluation = slice(S.calibration_people, None)
    return panel, panel.old.part(evaluation), panel.new.part(evaluation)


def test_threshold_uses_calibration_people_only() -> None:
    panel, _, _ = one_panel()
    old = panel.old
    everyone_bad = old.bad.copy()
    everyone_bad[S.calibration_people :] = True
    assert sim.choose(S, replace(old, called_bad=everyone_bad)) == panel.lam
    calibration_bad = old.bad.copy()
    calibration_bad[: S.calibration_people] = True
    assert sim.choose(S, replace(old, called_bad=calibration_bad)) < panel.lam
    # cannot_tell counts as bad when the threshold is chosen.
    unsure = np.ones_like(old.unsure)
    assert sim.choose(S, replace(old, unsure=unsure)) < panel.lam


def test_panel_effects_use_both_bootstraps_and_both_codings() -> None:
    panel, old, new = one_panel()
    people = stats.resample_counts(120, 2000, 1)
    companies = stats.resample_counts(S.employers, 2000, 2)
    sent_old, sent_new = old.risk <= panel.lam, new.risk <= panel.lam
    both = sim._versions(S, RULE, old, new, sent_old, sent_new, people, companies)
    alone = sim._versions(S, RULE, old, new, sent_old, sent_new, people, None)
    assert [version.cannot_tell for version in both] == ["bad", "good"]
    for wide, narrow in zip(both, alone, strict=True):
        for name in ("d_bad", "d_good"):
            assert getattr(wide, name).method == "bootstrap_person_company"
            assert getattr(narrow, name).method == "bootstrap_person"
            assert getattr(wide, name).width() > getattr(narrow, name).width()
            assert getattr(wide, name).estimate == pytest.approx(getattr(narrow, name).estimate)
    for version, coding in zip(both, ("bad", "good"), strict=True):
        unsure_is_bad = coding == "bad"
        bad_old = np.where(old.unsure, unsure_is_bad, old.bad)
        bad_new = np.where(new.unsure, unsure_is_bad, new.bad)
        expected = ((sent_new & bad_new).sum() - (sent_old & bad_old).sum()) / 120
        assert version.d_bad.estimate == pytest.approx(expected)
        assert version.bad_morning_new == (sent_new & bad_new).any(axis=2).mean()
        assert version.bad_morning_old == (sent_old & bad_old).any(axis=2).mean()
    assert both[0].bad_morning_new > both[1].bad_morning_new


def test_panel_sees_a_longer_empty_streak() -> None:
    panel, old, _ = one_panel()
    nothing = replace(old, risk=np.ones_like(old.risk))  # the new policy sends nobody anything
    weights = (stats.resample_counts(120, 2000, 1), stats.resample_counts(S.employers, 2000, 2))
    found, _, _ = sim._judge(S, RULE, old, nothing, panel.lam, panel.lam, weights)
    assert "B4" in found.rules_fired


def test_judge_errors_reach_the_threshold_and_the_effects_but_not_the_truth() -> None:
    judged = next(case for case in sim.extra_cases(S, RULE) if case.id == "harmless_judge_errors")
    right = right_total = passed = passed_total = 0
    for index in range(20):
        panel = sim.draw_panel(S, judged, 0.1, (32, index))
        assert panel.lam == sim.choose(S, panel.old)
        for slates in (panel.old, panel.new):
            right += int((slates.called_bad & slates.bad).sum())
            right_total += int(slates.bad.sum())
            passed += int((~slates.called_bad & ~slates.bad).sum())
            passed_total += int((~slates.bad).sum())
    # Five standard errors; old and new share most jobs, so count each pair of slates once.
    for found, total, rate in ((right, right_total, 0.85), (passed, passed_total, 0.95)):
        assert abs(found / total - rate) < 5 * math.sqrt(rate * (1 - rate) / (total / 2))
    unswapped = panel.old.risk == panel.new.risk
    assert (panel.old.called_bad == panel.new.called_bad)[unswapped].all()  # one grade per pair


def test_the_lowest_judge_quality_is_the_one_the_plan_accepts() -> None:
    plan = (ROOT / "docs" / "EVAL_PLAN.md").read_text(encoding="utf-8")
    assert "Specificity ≥ 57 of 60 **and** sensitivity ≥ 51 of 60" in plan
    assert (S.judge_specificity, S.judge_sensitivity) == (57 / 60, 51 / 60)


def test_extra_cases_are_published_and_never_gates() -> None:
    extra = sim.extra_cases(S, RULE)
    assert [(c.id, c.d_bad, c.d_good, c.d_empty3, c.judged) for c in extra] == [
        ("harmless_judge_errors", 0.0, 0.0, 0.0, True),
        ("bad_at_margin_judge_errors", 0.25, 0.0, 0.0, True),
        ("good_at_margin_judge_errors", 0.0, -0.50, 0.0, True),
        ("empty_at_margin", 0.0, 0.0, 0.05, False),
    ]
    assert not {case.id for case in extra} & {case.id for case in CASES}


def test_the_empty_morning_harm_is_exact() -> None:
    """Five in 100 more people with three empty mornings in a row, within Monte Carlo error."""
    case = sim.extra_cases(S, RULE)[-1]
    swap = sim.swap_rate(case, SENT)
    found = []
    for index in range(300 if FAST else 1500):
        panel = sim.draw_panel(S, case, swap, (33, index))
        streaks = [
            stats.empty_streak((slates.risk <= panel.lam).sum(axis=2)).mean()
            for slates in (panel.old, panel.new)
        ]
        found.append(streaks[1] - streaks[0])
    error = np.std(found) / math.sqrt(len(found))
    assert error < 0.003
    assert abs(np.mean(found) - 0.05) < 3.5 * error


def test_secondary_policies_are_judged_together_and_have_no_true_effect() -> None:
    found = sim.run_secondary_panel(replace(S, draws=500), 0.2, 0)
    assert found is not None and set(found) == {"any", "alone", "adjusted"}
    assert len(found["alone"]) == len(found["adjusted"]) == 3
    assert found["any"] == any(found["adjusted"])
    # Holm can only take harm away.
    assert all(
        alone or not adjusted
        for alone, adjusted in zip(found["alone"], found["adjusted"], strict=True)
    )


def test_threshold_promise_is_measured_on_many_new_people() -> None:
    """The threshold is the panel's own; its true rate is on 20,000 people it has not seen."""
    lam, rate = sim.threshold_rate(S, 3)
    rng = np.random.default_rng((S.seed, 16, 3))
    employers = sim.draw_employers(S, rng)
    calibration = sim.draw_jobs(S, employers, sim.draw_people(80, rng), rng, False)
    assert lam == sim.choose(S, calibration) > 0
    other = np.random.default_rng(99)
    fresh = sim.draw_jobs(S, employers, sim.draw_people(20_000, other), other, False)
    again = ((fresh.risk <= lam) & (fresh.bad | fresh.unsure)).any(axis=2).mean()
    # Two independent measures, people as units: at most sqrt(0.25 / 20,000) each.
    assert abs(rate - again) < 5 * math.sqrt(2 * 0.25 / 20_000)


def test_threshold_promise_summary_by_hand() -> None:
    found = sim.promise_summary(
        S, [(0.1, 0.08), (0.2, 0.10), (0.3, 0.11), (0.4, 0.14), (-1.0, 0.0)]
    )
    assert (found["thresholds"], found["above_alpha"]) == (5, 2)
    assert found["share_above_alpha"] == pytest.approx(0.4)
    assert found["mean_rate"] == pytest.approx(0.43 / 5)
    assert found["median_excess_when_above"] == pytest.approx(0.025)
    assert found["largest_excess"] == pytest.approx(0.04)


# --- The same on every machine ---


def test_input_hash_does_not_depend_on_line_endings(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = sim.input_hash(S)
    copy = tmp_path / "verdict_rule.yaml"
    text = sim.RULE_PATH.read_bytes().replace(b"\r\n", b"\n")
    copy.write_bytes(text.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(sim, "RULE_PATH", copy)
    assert sim.input_hash(S) == before
    copy.write_bytes(text + b"# changed\n")
    assert sim.input_hash(S) != before


def test_report_is_written_with_plain_line_endings(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "linesep", "\r\n")
    path = tmp_path / "new" / "sim.json"
    sim.write_report(path, {"b": 1, "a": "≤"})
    assert path.read_bytes() == b'{\n  "a": "\\u2264",\n  "b": 1\n}\n'


@pytest.mark.parametrize(
    "wrong",
    [
        {"visible_employer_share": 0.6, "visible_person_share": 0.5},
        {"hidden_person_sd": -0.1},
        {"bad_share": 0.0},
        {"cannot_tell": float("nan")},
        {"employers": 0},
    ],
    ids=str,
)
def test_impossible_measured_settings_raise(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        replace(S, **wrong)


# --- Cases that cannot be reached, and the gates ---


def test_a_case_that_needs_more_sends_is_named_not_raised() -> None:
    with pytest.raises(sim.NotReachable, match="needs 3"):
        sim.swap_rate(CASES[2], 0.23)
    # A strict risk level sends too little for 3.1 changed jobs a week.
    weak = replace(
        S, score_strength=1.0, panels=4, pilot_panels=40, label_panels=4, label_sets=5,
        label_reference=2000, draws=200,
    )  # fmt: skip
    found = sim.simulate(weak, workers=1)
    gone = found["assumptions"]["not_reachable"]
    assert [(case["id"], case["changed_per_week"]) for case in gone] == [("harmless", 3.1)]
    assert "at most" in gone[0]["reason"]
    assert len(found["cases"]) == 4  # the other cases still ran
    assert found["assumptions"]["gates"]["false_block"] in ("missed", "not reachable")
    assert any("Not reachable" in text for text in found["assumptions"]["stated_limits"])


def fake_report(block: float, ship: float, missing: list[str]) -> dict[str, Any]:
    listed = [("harmless", 0.8, block), ("bad_at_margin", ship, 0.9), ("good_at_margin", 0.0, 0.9)]
    return {
        "assumptions": {"not_reachable": [{"id": name} for name in missing]},
        "cases": [{"id": n, "ship": s, "block": b} for n, s, b in listed if n not in missing],
    }


def test_a_gate_is_met_only_when_every_case_was_measured() -> None:
    def status(*args: Any) -> tuple[str, str]:
        found = sim.gate_status(fake_report(*args))
        return found["false_block"], found["false_ship"]

    assert status(0.07, 0.05, []) == ("met", "met")
    assert status(0.071, 0.0, []) == ("missed", "met")
    assert status(0.0, 0.051, []) == ("met", "missed")
    assert status(0.0, 0.0, ["harmless"]) == ("not reachable", "met")
    assert status(0.0, 0.0, ["good_at_margin"]) == ("met", "not reachable")
    assert status(0.0, 0.2, ["good_at_margin"]) == ("met", "missed")


def test_input_hash_covers_the_rounding_of_the_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    before = sim.input_hash(S)
    monkeypatch.setattr(gate, "_ROUNDING", 1e-6)
    assert sim.input_hash(S) != before


# --- The committed report ---


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((ROOT / "reports" / "sim.json").read_text(encoding="utf-8"))
    return loaded


MEASURED = ROOT / "evals" / "measured_variances.json"


@pytest.fixture(scope="module", params=["sim.json", "power.json"])
def made(request: pytest.FixtureRequest) -> tuple[sim.Settings, dict[str, Any]]:
    """Each committed report with the settings it was made from."""
    path = ROOT / "reports" / request.param
    if not path.exists():
        pytest.skip(f"{request.param} is not made yet")
    settings = S if request.param == "sim.json" else sim.Settings.load(MEASURED)
    return settings, json.loads(path.read_text(encoding="utf-8"))


def test_report_was_made_by_the_current_code(made: tuple[sim.Settings, dict[str, Any]]) -> None:
    settings, report = made
    found = report["assumptions"]
    assert report["input_hash"] == sim.input_hash(settings), "run `make sim`"
    assert set(report) == {"input_hash", "assumptions", "panels", "cases"}
    assert report["panels"] == settings.panels >= 1000
    assert found["model"] == sim.MODEL
    # Every case is either measured or listed as one that cannot be reached.
    listed = {f"{gone['id']}@{gone['changed_per_week']}" for gone in found["not_reachable"]}
    wanted = [case.key for case in sim.cases(settings, RULE)]
    assert [f"{c['id']}@{c['changed_per_week']}" for c in report["cases"]] == [
        key for key in wanted if key not in listed
    ]
    extra = {case.key for case in sim.extra_cases(settings, RULE)}
    assert set(found["case_details"]) == set(wanted) - listed
    assert set(found["extra_cases"]) == extra - listed


def disagreements(report: dict[str, Any], settings: sim.Settings) -> list[str]:
    """Places where a figure in a report does not follow from the counts stored beside it."""
    found, panels = report["assumptions"], report["panels"]
    wrong = []

    def same(where: str, figure: Any, computed: Any) -> None:
        if figure != computed:
            wrong.append(f"{where}: {figure} is not {computed}")

    def ends(hits: int, total: int) -> list[float]:
        return [round(bound, 4) for bound in stats.wilson(hits, total)]

    details = found["case_details"]
    for key, case in [*details.items(), *found["extra_cases"].items()]:
        counts = case["counts"]
        same(f"{key} panels", sum(counts.values()), panels)
        same(f"{key} rules", sum(case["rules_fired"].values()), counts["BLOCK"])
        shares = {"ship": "SHIP", "not_enough": "NOT ENOUGH EVIDENCE", "block": "BLOCK"}
        same(f"{key} shares", case["shares"], {k: counts[v] / panels for k, v in shares.items()})
        for word in ("ship", "block"):
            name = shares[word]
            same(f"{key} {word} interval", case[f"{word}_interval"], ends(counts[name], panels))
            for other in ("worse_of_two", "bootstrap_a_alone"):
                same(f"{key} {other}", sum(case[f"{other}_counts"].values()), panels)
                same(
                    f"{key} {other} {word}",
                    case[f"{other}_{word}"],
                    case[f"{other}_counts"][name] / panels,
                )
    for case in report["cases"]:
        shares = {name: case[name] for name in ("ship", "not_enough", "block")}
        same(
            f"{case['id']} case",
            shares,
            details[f"{case['id']}@{case['changed_per_week']}"]["shares"],
        )

    promise = found["threshold_promise"]
    same("thresholds", promise["thresholds"], settings.panels)
    share = promise["above_alpha"] / promise["thresholds"]
    same("thresholds above", promise["share_above_alpha"], share)
    same(
        "thresholds interval",
        promise["share_above_alpha_interval"],
        ends(promise["above_alpha"], promise["thresholds"]),
    )
    same("empty", found["empty_mornings_false_ship"], sim._empty_false_ship(found["extra_cases"]))

    trio = found["secondary_false_harm"]
    if trio["panels"]:
        for name, each in (("any", 1), ("adjusted", 3), ("alone", 3)):
            same(f"secondary {name}", trio[name], trio[f"{name}_count"] / (each * trio["panels"]))
        same("secondary interval", trio["any_interval"], ends(trio["any_count"], trio["panels"]))
    else:
        same("secondary keys", set(trio), {"panels", "not_reachable"})

    for name, check in found["human_label_coverage"].items():
        if check == "not reachable":
            continue
        for row in ("humans_alone", "combined"):
            covered = round(check[f"{row}_count"] / check["datasets"], 4)
            same(f"{name} {row}", check[row], covered)
            if "result" in check:
                same(
                    f"{name} result", check["result"][row], "PASS" if covered >= 0.95 else "MISSED"
                )

    same("gates", found["gates"], sim.gate_status(report))
    same(
        "stated limits",
        found["stated_limits"],
        sim.stated_limits(
            report["cases"], details, found["human_label_coverage"], found["not_reachable"],
            found["extra_cases"], trio, promise,
        ),
    )  # fmt: skip
    return wrong


def test_every_figure_follows_from_the_counts_beside_it(
    made: tuple[sim.Settings, dict[str, Any]],
) -> None:
    settings, report = made
    assert disagreements(report, settings) == []
    found = report["assumptions"]
    for key, case in [*found["case_details"].items(), *found["extra_cases"].items()]:
        stated = pytest.approx(float(key.split("@")[1]), rel=0.05)
        if key.startswith("empty_at_margin"):  # the emptied mornings change more jobs still
            assert case["mean_changed_per_week"] > float(key.split("@")[1])
        else:
            assert case["mean_changed_per_week"] == stated


@pytest.mark.parametrize(
    "path",
    [
        ("human_label_coverage", "h2_bad_at_margin_employers_vary", "combined"),
        ("extra_cases", "empty_at_margin@1.2", "shares", "ship"),
        ("extra_cases", "harmless_judge_errors@1.2", "block_interval"),
        ("case_details", "harmless@1.2", "worse_of_two_block"),
        ("threshold_promise", "share_above_alpha"),
        ("secondary_false_harm", "any"),
        ("empty_mornings_false_ship", "third_condition_alone_share"),
    ],
    ids="/".join,
)
def test_an_edited_figure_is_noticed(
    made: tuple[sim.Settings, dict[str, Any]], path: tuple[str, ...]
) -> None:
    settings, report = made
    edited = copy.deepcopy(report)
    place = edited["assumptions"]
    for key in path[:-1]:
        place = place[key]
    place[path[-1]] = 0.961
    assert disagreements(edited, settings) != []


def test_no_text_in_the_reports_is_longer_than_the_licence_scan_allows() -> None:
    """400 characters, the scan's limit for any text it does not know as ours."""

    def texts(value: Any) -> list[str]:
        if isinstance(value, dict):
            return [text for part in value.values() for text in texts(part)]
        if isinstance(value, list):
            return [text for part in value for text in texts(part)]
        return [value] if isinstance(value, str) else []

    reports = [ROOT / "reports" / name for name in ("sim.json", "power.json")]
    found = [json.loads(p.read_text(encoding="utf-8")) for p in reports if p.exists()]
    assert found and max(len(text) for text in texts([sim.MODEL, *found])) <= 400


def test_published_facts_beside_the_gates(report: dict[str, Any]) -> None:
    found = report["assumptions"]
    assert set(found["extra_cases"]) == {case.key for case in sim.extra_cases(S, RULE)}
    promise = found["threshold_promise"]
    assert promise["thresholds"] == S.panels
    assert promise["share_above_alpha"] == promise["above_alpha"] / promise["thresholds"]
    assert (
        found["empty_mornings_false_ship"]["ship"]
        == (found["extra_cases"][sim.extra_cases(S, RULE)[-1].key]["shares"]["ship"])
    )
    text = " ".join(found["stated_limits"])
    for words in (
        "also lose good jobs",
        "alone is met",
        "assume correct grades",
        "three empty mornings",
        "employers vary",
        "harm found",
    ):
        assert words in text


def test_h2_coverage_when_employers_vary_is_published(
    made: tuple[sim.Settings, dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    """A quality target: it prints PASS or MISSED and does not fail the build (EVAL_PLAN 2.4)."""
    settings, report = made
    variances = "assumed" if settings == S else "measured"
    for name in ("h2_harmless", "h2_bad_at_margin"):
        found = report["assumptions"]["human_label_coverage"][f"{name}_employers_vary"]
        assert found["datasets"] >= 0.99 * settings.label_sets
        assert found["target"] == 0.95
        for row in ("humans_alone", "combined"):
            assert found["result"][row] == ("PASS" if found[row] >= 0.95 else "MISSED")
            with capsys.disabled():
                print(f"\n{name}, employers vary, {variances} variances, {row}: "
                      f"{found[row]:.1%}, target 95%: "
                      f"{found['result'][row]}")  # fmt: skip


def test_h2_datasets_with_varying_employers_differ_in_their_employers() -> None:
    check = sim.LabelCheck("x", 0.2, 120, sim.Case("harmless", 2.0), 0.1, True)
    shares = [
        sim.draw_employers(S, np.random.default_rng((S.seed, 8, sim.label_world(check, index))))
        for index in range(12)
    ]
    assert len({employers.visible.tobytes() for employers in shares}) == 12
    fixed = replace(check, new_employers=False)
    assert len({sim.label_world(fixed, index) for index in range(12)}) == sim.LABEL_WORLDS


def test_power_report_was_made_from_the_measured_settings() -> None:
    """Once M6a has measured the variances and `make sim` has run on them."""
    power = ROOT / "reports" / "power.json"
    if not power.exists():
        pytest.skip("not made yet: needs evals/measured_variances.json, which M6a writes")
    measured = sim.Settings.load(ROOT / "evals" / "measured_variances.json")
    assert json.loads(power.read_text(encoding="utf-8"))["input_hash"] == sim.input_hash(measured)


def test_gate_false_block_at_most_7_percent(report: dict[str, Any]) -> None:
    harmless = [case["block"] for case in report["cases"] if case["id"] == "harmless"]
    assert len(harmless) == 3 and max(harmless) <= 0.07
    assert sim.gate_status(report)["false_block"] == "met"


def test_gate_false_ship_at_most_5_percent_at_each_margin(report: dict[str, Any]) -> None:
    at_margin = {case["id"]: case["ship"] for case in report["cases"] if case["id"] != "harmless"}
    assert set(at_margin) == {"bad_at_margin", "good_at_margin"}
    assert max(at_margin.values()) <= 0.05
    assert sim.gate_status(report)["false_ship"] == "met"
