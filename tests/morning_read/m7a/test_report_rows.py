"""What the report says when only code has scored: each metric is there, with a value or a reason."""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache
from typing import Any

import numpy as np
import pytest

from evals import components, metrics, pipeline, run
from evals.run import Contents
from evals.scored import NEW, OLD
from morning_read import engine, replay
from morning_read.schemas import MetricRow
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS, world


@cache
def code_only() -> Contents:
    return run.build(
        world(), "evaluate", corpus_kind="public", others=components.rows(SETTINGS), draws=DRAWS
    )


def row(contents: Contents, name: str, source: str = "code") -> MetricRow:
    [found] = [r for r in contents.metrics if (r.id, r.label_source) == (name, source)]
    return found


@cache
def base() -> engine.Run:
    w = world()
    return pipeline.run_policy(w, OLD, lam=pipeline.calibrate(w, OLD, label_source="code"))


def who() -> list[int]:
    found: list[int] = world().scene.panel.indices(world().ids("evaluate")).tolist()
    return found


def sent(p: int, m: int, passes: Any = None) -> list[int]:
    slates = base().slates
    passed = base().sent[p, m] if passes is None else passes[p, m]
    return [int(o) for o, yes in zip(slates.openings[p, m], passed, strict=True) if yes and o >= 0]


def good(p: int, o: int) -> bool:
    return bool(world().labels["code"][p, o] == replay.GOOD)


# EVAL_PLAN section 3, table by table. `code` rows must have a value here.
MEASURED = (
    *(p + n for p in ("", "send_all.", "similarity_cutoff.", "one_a_day.") for n in (
        "bad_morning_rate", "bad_share_sent", "good_sends_kept", "coverage", "empty_mornings",
        "false_silence", "false_silence.by_gate", "false_silence.by_filter")),
    *(f"risk_curve.{a}.{n}" for a in ("05", "10", "15", "20", "30") for n in (
        "bad_morning_rate", "coverage", "empty_mornings")),
    "stress.bad_morning_rate", "stress.empty_mornings", "base.threshold",
    "violations_sent", "search_only.violations_sent", "same_policy_twice", "loss_by_stage",
    *(f"{n}:{NEW}" for n in (
        "d_bad", "d_good", "d_empty3", "bad_morning_new", "bad_morning_old", "label_coverage",
        "recalibrated.d_bad", "recalibrated.d_good", "d_bad.without_one_company",
        "d_good.without_one_morning", "coverage", "bad_share_sent", "empty_mornings")),
)  # fmt: skip
UNRUN = (
    ("bad_morning_rate", "full"), (f"d_bad:{NEW}", "full"), (f"d_good:{NEW}", "full"),
    ("bad_morning_rate", "human"), ("bad_morning_rate", "combined"), (f"d_bad:{NEW}", "human"),
    ("judge.specificity", "full"), ("judge.sensitivity", "full"), ("judge.repeat_kappa", "full"),
    ("judge.borderline_errors", "full"), ("wrongly_removed", "full"),
)  # fmt: skip


def test_every_metric_of_the_plan_has_a_value_or_a_reason() -> None:
    contents = code_only()
    for name in MEASURED:
        assert row(contents, name).value is not None, name
    for name, source in UNRUN:
        found = row(contents, name, source)
        assert found.status == "not_run" and "not yet run" in str(found.reason), name
    assert row(contents, "trace_completeness", "none").value == 1
    assert row(contents, "exposure.top_10_share", "none").value
    assert row(contents, "human_labels", "none").reason == "human labels 0 of 240 planned"
    for found in contents.metrics:
        assert found.interval_method or found.reason


def test_the_full_rows_are_those_of_the_code_rows() -> None:
    contents = code_only()
    full = {r.id for r in contents.metrics if r.label_source == "full"}
    assert {name for name in MEASURED if name.startswith(("d_", "coverage", "risk_"))} <= full


def test_only_code_has_a_comparison_and_each_baseline_is_a_row() -> None:
    contents = code_only()
    assert [c.label_source for c in contents.comparisons if c.role == "primary"] == ["code"]
    names = {r.id for r in contents.metrics}
    scores = {r.id for r in components.preference_rows(components.load(SETTINGS, "prefs.json"))}
    for found in contents.metrics:  # the rows of prefs.json are copied as they are
        assert found.id in scores or found.baseline_id is None or found.baseline_id in names, (
            found.id
        )


def test_invented_postings_give_no_number_3_or_4_even_with_a_judge() -> None:
    contents = run.build(world(), "evaluate", corpus_kind="invented", judge=made.judge(), draws=DRAWS)  # fmt: skip
    for name in ("bad_morning_rate", f"d_bad:{NEW}"):
        found = row(contents, name, "full")
        assert found.status == "not_run" and "invented" in str(found.reason)
    assert [c.label_source for c in contents.comparisons if c.role == "primary"] == ["code"]


def test_one_id_and_source_is_never_there_twice() -> None:
    one = row(code_only(), "coverage")
    with pytest.raises(ValueError, match="more than one row"):
        run.contents([one, one], [], synthetic=True)


# --------------------------------------------------------------------------------------
# The numbers again, the slow way
# --------------------------------------------------------------------------------------


def mornings() -> Iterator[tuple[int, int]]:
    return ((p, m) for p in who() for m in range(5))


def test_morning_quality_by_hand() -> None:
    contents = code_only()
    days = [sent(p, m) for p, m in mornings()]
    bad = [[o for o in day if not good(p, o)] for (p, _), day in zip(mornings(), days, strict=True)]
    total = sum(map(len, days))
    assert total > 100
    assert row(contents, "bad_morning_rate").value == pytest.approx(np.mean([bool(b) for b in bad]))
    assert row(contents, "bad_share_sent").value == pytest.approx(sum(map(len, bad)) / total)
    assert row(contents, "coverage").value == pytest.approx(total / (15 * len(who())))
    assert row(contents, "empty_mornings").value == pytest.approx(np.mean([not d for d in days]))
    old = row(contents, f"bad_morning_old:{NEW}")
    assert old.value == pytest.approx(row(contents, "bad_morning_rate").value)


def test_false_silence_by_hand() -> None:
    w, corpus = world(), world().scene.corpus
    held = other = 0
    for p in who():
        before: set[int] = set()
        for m in range(5):
            day = sent(p, m)
            pool = [o for o in np.flatnonzero(corpus.live[m]).tolist() if o not in before]
            if not day and any(good(p, o) for o in pool):
                slate = [o for o in base().slates.openings[p, m].tolist() if o >= 0]
                if any(good(p, o) for o in slate):
                    held += 1
                else:
                    other += 1
            before |= set(day)
    n = 5 * len(who())
    contents = code_only()
    assert held and other and w.labels["code"].shape
    assert row(contents, "false_silence.by_gate").value == pytest.approx(held / n)
    assert row(contents, "false_silence.by_filter").value == pytest.approx(other / n)
    assert row(contents, "false_silence").value == pytest.approx((held + other) / n)


def test_the_similarity_cut_off_is_the_loosest_one_allowed() -> None:
    w = world()
    calibration = w.scene.panel.indices(w.ids("calibrate"))
    slates = base().slates
    openings, percentile = slates.openings[calibration], slates.feature("bm25_percentile")[calibration]  # fmt: skip
    bad = np.zeros(openings.shape, dtype=np.bool_)
    for i, p in enumerate(calibration.tolist()):
        for m, k in np.argwhere(openings[i] >= 0).tolist():
            bad[i, m, k] = not good(p, int(openings[i, m, k]))

    def rate(cut: float) -> float:
        return float(((openings >= 0) & (percentile > cut) & bad).any(axis=2).mean())

    gate_rate = float((base().sent[calibration] & bad).any(axis=2).mean())
    cut = metrics.similarity_cutoff(
        percentile, metrics.Sends(openings, base().sent[calibration]), bad, gate_rate
    )
    assert rate(cut) <= gate_rate
    lower = [v for v in {-1.0, *percentile[openings >= 0].tolist()} if v < cut]
    assert all(rate(v) > gate_rate for v in lower)


def test_search_only_takes_the_best_matches_and_none_twice() -> None:
    scene = world().scene
    people = np.array(who()[:6])
    found = metrics.search_only(scene, people).openings
    for i, p in enumerate(people.tolist()):
        fresh = set(range(len(scene.corpus.openings)))
        for m in range(5):
            pool = np.array(sorted(o for o in fresh if scene.corpus.live[m, o]))
            view = np.full(len(pool), scene.panel.view_of[p, m])
            score = scene.bm25_percentile(m, view, pool)
            day = found[i, m].tolist()
            rest = [s for o, s in zip(pool.tolist(), score.tolist(), strict=True) if o not in day]
            chosen = [score[pool.tolist().index(o)] for o in day]
            assert len(set(day)) == 3 and min(chosen) >= max(rest)
            fresh -= set(day)


def test_the_stress_halves_share_no_employer_and_no_morning() -> None:
    w, slates = world(), base().slates
    half = metrics.company_halves(w.scene.corpus.companies, 3)
    assert half.sum() == len(half) // 2
    first, _ = metrics.part_of(slates, slice(0, 3), half)
    last, risks = metrics.part_of(slates, slice(3, 5), ~half)
    company = w.scene.corpus.company_of
    a, b = set(company[first[first >= 0]].tolist()), set(company[last[last >= 0]].tolist())
    assert a and b and not a & b
    assert np.isnan(risks[last < 0]).all() and not np.isnan(risks[last >= 0]).any()


def test_each_good_job_never_sent_is_lost_at_one_stage() -> None:
    contents = code_only()
    stages = [r.value for r in contents.metrics if r.id.startswith("loss_by_stage.")]
    live = world().scene.corpus.live.any(axis=0)
    lost = sum(
        good(p, o) and base().first_sent[p, o] < 0 for p in who() for o in np.flatnonzero(live).tolist()
    )  # fmt: skip
    assert sum(v for v in stages if v is not None) == row(contents, "loss_by_stage").value == lost


def test_no_rule_is_broken_and_the_same_policy_changes_nothing() -> None:
    contents = code_only()
    assert contents.gates_failed == ()
    assert row(contents, "rule_breaks", "none").value == 0
    assert row(contents, f"rule_breaks:{NEW}", "none").value == 0
    assert row(contents, "same_policy_twice").value == 0


def test_a_value_that_is_not_a_number_is_shown_as_missing() -> None:
    for value, low, high in ((float("nan"), None, None), (0.1, float("nan"), 0.2), (1.0, 0.0, float("inf"))):  # fmt: skip
        between = None if low is None or high is None else (low, high)
        found = metrics.row("x", value, unit="share", source="code", interval=between, method="m")
        assert (found.status, found.value, found.low, found.high) == ("not_run", None, None, None)


# --------------------------------------------------------------------------------------
# Rows from the other files of reports/
# --------------------------------------------------------------------------------------


def simulation(**assumptions: Any) -> dict[str, Any]:
    case = {"changed_per_week": 1.2, "ship": 0.5, "not_enough": 0.4, "block": 0.1}
    return {
        "input_hash": "sha256:" + "0" * 64, "panels": 1000, "assumptions": assumptions,
        "cases": [
            {**case, "id": "harmless", "block": 0.02},
            {**case, "id": "harmless", "changed_per_week": 3.1, "block": 0.08},
            {**case, "id": "bad_at_margin", "ship": 0.01},
            {**case, "id": "good_at_margin", "ship": 0.06},
            {**case, "id": "empty_at_margin", "ship": 0.4},
        ],
    }  # fmt: skip


def by_id(rows: list[MetricRow]) -> dict[str, MetricRow]:
    assert len({r.id for r in rows}) == len(rows)
    return {r.id: r for r in rows}


def test_number_2_is_the_worst_harmless_case_and_each_margin() -> None:
    rows = by_id(components.simulation_rows(simulation()))
    assert (rows["false_block"].value, rows["false_block"].status) == (0.08, "missed")
    assert rows["false_block.1.2"].status == "ok"
    assert (rows["false_ship_bad"].status, rows["false_ship_good"].status) == ("ok", "missed")
    for name in components.BESIDE:
        assert rows[name].status == "not_run", name


def test_the_rates_without_a_limit_come_from_the_file_and_never_from_the_code() -> None:
    rows = by_id(components.simulation_rows(simulation(
        threshold_promise={"thresholds": 500, "above_alpha": 111},
        empty_mornings_false_ship={"panels": 400, "ship": 0.25},
        human_label_coverage={
            "h2_harmless_employers_vary": {"datasets": 1000, "combined": 0.8, "humans_alone": 0.96},
            "h2_bad_at_margin_employers_vary": "not reachable",
        },
    )))  # fmt: skip
    assert rows["threshold_above_limit"].value == pytest.approx(111 / 500)
    assert rows["false_ship_empty"].value == 0.25 and rows["false_ship_empty"].status == "ok"
    assert rows["h2_interval_coverage.harmless.combined"].status == "missed"
    assert rows["h2_interval_coverage.harmless.humans_alone"].status == "ok"
    assert rows["h2_interval_coverage.bad_at_margin.combined"].status == "not_run"


def test_power_has_a_row_for_each_case_and_size() -> None:
    rows = by_id(components.power_rows(simulation()))
    assert {"power.harmless.1.2.ship", "power.harmless.3.1.ship"} <= rows.keys()


def test_the_committed_simulation_and_scores_can_be_read() -> None:
    rows = by_id(components.rows(SETTINGS))
    assert rows["false_block"].value is not None
    assert any(name.startswith("field_accuracy.") for name in rows)


def selftest(results: list[tuple[str, bool, str, bool]]) -> dict[str, Any]:
    changes = [
        {"id": f"change-{n:02d}", "kind": kind, "after_freeze": late, "result": result,
         "rule_fired": ("B1" if breaks else "B2") if result == "BLOCK" else None,
         "breaks_rule": breaks, "small_effect": False}
        for n, (kind, late, result, breaks) in enumerate(results)
    ]  # fmt: skip
    harmful = [r for r in results if r[0] == "harmful"]
    return {
        "freeze": 1, "changes": changes, "n_harmful": len(harmful),
        "n_harmless": len(results) - len(harmful),
        "caught_by_rule": sum(r[2] == "BLOCK" and r[3] for r in harmful),
        "caught_by_statistics": sum(r[2] == "BLOCK" and not r[3] for r in harmful),
        "harmful_shipped": sum(r[2] == "SHIP" for r in harmful),
        "harmless_blocked": sum(r[2] == "BLOCK" for r in results if r[0] == "harmless"),
        "scored": {"input_hashes": {}, "thresholds": {}},
    }  # fmt: skip


def test_number_1_is_counted_from_the_self_test() -> None:
    results = [("harmful", n >= 6, "BLOCK", n < 6) for n in range(11)]
    results += [("harmful", True, "SHIP", False), ("harmless", True, "BLOCK", False)]
    rows = by_id(components.selftest_rows(selftest(results)))
    caught = rows["selftest.harmful_caught"]
    assert (caught.value, caught.n, caught.status) == (11, 12, "missed")  # one was let through
    assert rows["selftest.harmful_shipped"].status == "missed"
    assert rows["selftest.harmless_blocked"].value == 1
    alone = rows["selftest.statistics_alone"]
    assert (alone.value, alone.n) == (5, 6)
