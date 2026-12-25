"""Rows of the report that other committed reports already hold.

Nothing is computed again here: the self-test, the simulation, and the scores of the readers each
have their own file under `reports/`. A file that does not exist yet gives rows marked `not_run`.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from typing import Any, Final

from evals.metrics import Rows, count, row, share
from evals.panel_use import NO_POLICY, PANEL_USE
from morning_read.config import Settings
from morning_read.model_client import read_jsonl
from morning_read.schemas import MetricRow, PanelUse, SelfTest, Simulation, SimulationCase

NOT_YET: Final = "not yet run"
CAUGHT_TARGET, STATISTICS_TARGET = 9, 3
FALSE_BLOCK_LIMIT, FALSE_SHIP_LIMIT = 0.07, 0.05
MARGIN_CASES: Final = {"bad_at_margin": "false_ship_bad", "good_at_margin": "false_ship_good"}


def load(settings: Settings, name: str) -> Any:
    path = settings.reports / name
    return json.loads(path.read_text("utf-8")) if path.is_file() else None


def selftest(settings: Settings) -> SelfTest | None:
    """The self-test as it stands, which the report carries whole."""
    found = load(settings, "selftest.json")
    return None if found is None else SelfTest.model_validate(found)


def rows(settings: Settings) -> Rows:
    """Everything the other reports give, in the order of EVAL_PLAN section 3."""
    return [
        *selftest_rows(load(settings, "selftest.json")),
        *simulation_rows(load(settings, "sim.json")),
        *power_rows(load(settings, "power.json")),
        *field_rows(load(settings, "fields.json")),
        *preference_rows(load(settings, "prefs.json")),
    ]


def evaluation_runs(settings: Settings) -> MetricRow:
    """The lines of `evals/panel_use.jsonl`, for `/limits` (EVAL_PLAN section 1).

    A scored run adds one line for each policy and label source, and counts its own.
    """
    uses = [PanelUse.model_validate(line) for line in read_jsonl(settings.root / PANEL_USE)]
    name, unit = "evaluation_runs", "recorded scorings"
    if not uses:
        why = "no scored run is recorded yet"
        return row(name, None, unit=unit, source="none", status="not_run", reason=why)
    found = Counter("no matching policy" if u.policy == NO_POLICY else u.policy for u in uses)
    parts = ", ".join(f"{policy} {n}" for policy, n in sorted(found.items()))
    return count(
        name, len(uses), unit=unit, source="none",
        why="every recorded scoring of the evaluation people, a report's own run included; one run "
            f"counts once for each policy and label source it scored; by policy: {parts}",
    )  # fmt: skip


def _absent(names: Mapping[str, str], source: Any = "none") -> Rows:
    return [
        row(name, None, unit=unit, source=source, status="not_run", reason=NOT_YET)
        for name, unit in names.items()
    ]


# --------------------------------------------------------------------------------------
# Numbers 1 and 2
# --------------------------------------------------------------------------------------


def selftest_rows(report: Mapping[str, Any] | None) -> Rows:
    names = [
        "harmful_caught", "harmful_caught.by_rule", "harmful_caught.by_statistics",
        "harmful_caught.before_freeze", "harmful_caught.after_freeze", "harmful_shipped",
        "statistics_alone", "harmless_blocked",
    ]  # fmt: skip
    # The self-test holds verdicts, not the averages that a check without intervals would use.
    baseline = row(
        "averages_only.harmful_caught", None, unit="planted changes", source="code",
        status="not_run", reason="reports/selftest.json does not hold the averages",
    )  # fmt: skip
    if report is None:
        blanks = _absent(dict.fromkeys((f"selftest.{n}" for n in names), "planted changes"), "code")
        return [*blanks, baseline.model_copy(update={"reason": NOT_YET})]
    test = SelfTest.model_validate(report)
    harmful = [change for change in test.changes if change.kind == "harmful"]
    caught = [change for change in harmful if change.result == "BLOCK"]
    late = [change for change in harmful if change.after_freeze and not change.breaks_rule]
    alone = sum(change.result == "BLOCK" for change in late)
    total, shipped = test.n_harmful, test.harmful_shipped

    def found(name: str, value: int, n: int, met: bool = True, target: str = "") -> MetricRow:
        why = f"a count of {n} planted changes, so no interval"
        return count(
            f"selftest.{name}", value, n=n, unit="planted changes", source="code",
            why=f"{why}; target: {target}" if target else why,
            status="ok" if met else "missed",
            baseline="averages_only.harmful_caught" if name == "harmful_caught" else None,
        )  # fmt: skip

    early = [change for change in harmful if not change.after_freeze]
    return [
        found("harmful_caught", len(caught), total, len(caught) >= CAUGHT_TARGET and shipped == 0,
              f"at least {CAUGHT_TARGET} blocked and none passed"),
        found("harmful_caught.by_rule", test.caught_by_rule, total),
        found("harmful_caught.by_statistics", test.caught_by_statistics, total),
        found("harmful_caught.before_freeze", len(caught) - sum(c.after_freeze for c in caught),
              len(early)),
        found("harmful_caught.after_freeze", sum(c.after_freeze for c in caught),
              total - len(early)),
        found("harmful_shipped", shipped, total, shipped == 0, "0"),
        found("statistics_alone", alone, len(late), alone >= STATISTICS_TARGET,
              f"at least {STATISTICS_TARGET} of the later changes that break no rule"),
        found("harmless_blocked", test.harmless_blocked, test.n_harmless,
              test.harmless_blocked == 0, "0"),
        baseline,
    ]  # fmt: skip


H2_COVERAGE: Final = {
    f"h2_interval_coverage.{case}.{estimator}": (f"h2_{case}_employers_vary", estimator)
    for case in ("harmless", "bad_at_margin")
    for estimator in ("humans_alone", "combined")
}
BESIDE: Final = {
    "false_ship_empty": "share of simulated panels",
    "threshold_above_limit": "share of simulated thresholds",
    **dict.fromkeys(H2_COVERAGE, "share of simulated datasets"),
}


def simulation_rows(report: Mapping[str, Any] | None) -> Rows:
    """Number 2. `false_block` is the highest rate of the harmless cases, `false_block.2.0` that
    of the case with 2.0 changed jobs per person-week."""
    unit = "share of simulated panels"
    if report is None:
        names = dict.fromkeys(("false_block", *MARGIN_CASES.values()), unit)
        return _absent({**names, **BESIDE}, "simulation")
    sim = Simulation.model_validate(report)
    details = sim.assumptions.get("case_details", {})
    made: Rows = []

    def add(name: str, case: SimulationCase, word: str, value: float, limit: float) -> None:
        baseline = f"worse_of_two.{name}"
        made.append(
            share(
                name, round(value * sim.panels), sim.panels, unit=unit, source="simulation",
                status="ok" if value <= limit else "missed", baseline=baseline,
                reason=f"allowed: at most {limit:.0%}; {case.changed_per_week:g} changed jobs per "
                "person-week; rests on assumed variances",
            )
        )  # fmt: skip
        other = details.get(f"{case.id}@{case.changed_per_week:.1f}", {}).get(
            f"worse_of_two_{word}"
        )
        if other is not None:
            made.append(share(baseline, round(other * sim.panels), sim.panels, unit=unit,
                              source="simulation"))  # fmt: skip
        else:
            made.append(row(baseline, None, unit=unit, source="simulation", status="not_run",
                            reason="reports/sim.json does not hold it"))  # fmt: skip

    harmless = [case for case in sim.cases if case.id == "harmless"]
    for case in harmless:
        add(f"false_block.{case.changed_per_week:.1f}", case, "block", case.block, FALSE_BLOCK_LIMIT)  # fmt: skip
    if harmless:
        worst = max(harmless, key=lambda case: case.block)
        add("false_block", worst, "block", worst.block, FALSE_BLOCK_LIMIT)
    for case in sim.cases:
        if case.id in MARGIN_CASES:
            add(MARGIN_CASES[case.id], case, "ship", case.ship, FALSE_SHIP_LIMIT)
    return [*made, *_beside_the_gates(sim)]


def _beside_the_gates(sim: Simulation) -> Rows:
    """Simulated rates that decide nothing, printed so that nobody assumes a better one."""
    held = sim.assumptions
    promise = held.get("threshold_promise", {})
    empty: Mapping[str, Any] = held.get("empty_mornings_false_ship", {})
    found: Rows = []

    def add(name: str, hits: float | None, n: int | None, unit: str, why: str) -> None:
        if hits is None or not n:
            found.append(row(name, None, unit=unit, source="simulation", status="not_run",
                             reason="reports/sim.json does not hold it"))  # fmt: skip
            return
        made = share(name, round(hits), n, unit=unit, source="simulation", reason=why)
        below = name in H2_COVERAGE and made.high is not None and made.high < 0.95
        found.append(made.model_copy(update={"status": "missed"}) if below else made)

    ship, panels = empty.get("ship"), empty.get("panels", 0)
    names = list(BESIDE)
    add(names[0], None if ship is None else ship * panels, panels, BESIDE[names[0]],
        "the third condition for SHIP, mornings with nothing, has no limit on this rate")  # fmt: skip
    add(names[1], promise.get("above_alpha"), promise.get("thresholds"), BESIDE[names[1]],
        "the published threshold comes from one draw of the calibration people; this share of "
        "such thresholds has a true rate of bad mornings above the stated risk")  # fmt: skip
    for name, (check, estimator) in H2_COVERAGE.items():
        one = held.get("human_label_coverage", {}).get(check)
        one = one if isinstance(one, dict) else {}
        datasets = one.get("datasets")
        add(name, one[estimator] * datasets if datasets else None, datasets, BESIDE[name],
            "target 95%: how often the interval for H2 holds the truth when employers vary "
            "as well as people")  # fmt: skip
    return found


def power_rows(report: Mapping[str, Any] | None) -> Rows:
    unit = "share of panels"
    if report is None:
        return _absent({"power": unit}, "simulation")
    power = Simulation.model_validate(report)
    return [
        share(f"power.{case.id}.{case.changed_per_week:.1f}.{word}", round(value * power.panels),
              power.panels, unit=unit, source="simulation")
        for case in power.cases
        for word, value in (
            ("block", case.block), ("ship", case.ship), ("not_enough", case.not_enough),
        )
    ]  # fmt: skip


# --------------------------------------------------------------------------------------
# Components
# --------------------------------------------------------------------------------------


def field_rows(report: Mapping[str, Any] | None) -> Rows:
    if report is None:
        return _absent(dict.fromkeys(
            ("open_ended_minimums", "experience_reading", "field_accuracy", "reader_agreement"),
            "share",
        ))  # fmt: skip
    told = report["sentences"]
    held = told["held_out"]
    unit = "share of invented sentences"
    not_held = "bugs found in these sentences were fixed since, so this is not held out"
    rows_ = [
        _sentences("open_ended_minimums", told["open_ended"]["max_null"], 40, 40, not_held,
                   "first_number.open_ended_minimums"),
        _sentences("open_ended_minimums.held_out", held["open_ended"]["max_null"], 40, 40,
                   "the first run, before any fix", None),
        share("first_number.open_ended_minimums", told["open_ended"]["baseline_exact"], 40,
              source="none", unit=unit, reason="read exactly right: the number, and no ceiling"),
        _sentences("experience_reading", told["other"]["hits"], 160, told["other"]["target"],
                   not_held, "first_number.experience_reading"),
        _sentences("experience_reading.held_out", held["other"]["hits"], 160,
                   held["other"]["target"], "the first run, before any fix", None),
        share("first_number.experience_reading", told["other"]["baseline"]["hits"], 160,
              source="none", unit=unit),
    ]  # fmt: skip
    kinds = (
        ("field_accuracy", "accuracy", "rules_only.field_accuracy",
         "agreement with a reference that a model read too, so not proof of being right"),
        ("rules_only.field_accuracy", "accuracy_rules_only", None, None),
        ("reader_agreement", "reference_reads_agree", None,
         "two independent reference reads, before they were settled"),
    )  # fmt: skip
    for name, key, baseline, reason in kinds:
        for field_name, found in sorted(report[key].items()):
            rows_.append(
                share(f"{name}.{field_name}", found["hits"], found["n"], source="none",
                      unit="share of postings", reason=reason,
                      baseline=f"{baseline}.{field_name}" if baseline else None)
            )  # fmt: skip
    hand = report["checked_by_a_person"]
    rows_.append(
        count("reference_fields_checked", hand["checked"], n=hand["planned"], source="none",
              unit="reference fields", why=hand["line"])
    )  # fmt: skip
    return rows_


def _sentences(
    name: str, hits: int, n: int, target: int, note: str, baseline: str | None
) -> MetricRow:
    return share(
        name, hits, n, source="none", unit="share of invented sentences", baseline=baseline,
        status="ok" if hits >= target else "missed",
        reason=f"target: at least {target} of {n}; {note}",
    )  # fmt: skip


def preference_rows(report: Mapping[str, Any] | None) -> Rows:
    """The rows of `reports/prefs.json`, as they are."""
    if report is None:
        return _absent({"recorded_prefs.every_field": "share", "recorded_messages.all.action": "share"})  # fmt: skip
    return [MetricRow.model_validate(found) for found in report["metrics"]]
