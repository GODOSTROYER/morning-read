"""Rows of the report that other committed reports already hold.

Nothing is computed again here: the self-test, the simulation, and the scores of the readers each
have their own file under `reports/`. A file that does not exist yet gives rows marked `not_run`.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from typing import Any, Final, Literal

from evals.metrics import Rows, count, row, share
from evals.panel_use import NO_POLICY, PANEL_USE
from morning_read.config import Settings
from morning_read.model_client import read_jsonl
from morning_read.schemas import MetricRow, PanelUse, SelfTest, Simulation, SimulationCase

NOT_YET: Final = "not yet run"
CAUGHT_TARGET, STATISTICS_TARGET = 9, 3
FALSE_BLOCK_LIMIT, FALSE_SHIP_LIMIT = 0.07, 0.05
MARGIN_CASES: Final = {"bad_at_margin": "false_ship_bad", "good_at_margin": "false_ship_good"}
GATES: Final = {
    "false_block": (("harmless",), "block", FALSE_BLOCK_LIMIT),
    "false_ship": (tuple(MARGIN_CASES), "ship", FALSE_SHIP_LIMIT),
}
"""The cases behind each gate of the simulation, the verdict that is wrong there, and the limit."""
RESULTS: Final[Mapping[str, Literal["ok", "missed"]]] = {"PASS": "ok", "MISSED": "missed"}
ASSUMED: Final = "assumed variances"
MEASURED: Final = "measured variances (dev and calibration people)"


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
H2_TARGET: Final = 0.95
ABOVE, ABOVE_MEASURED = "threshold_above_limit", "threshold_above_limit.measured_variances"
"""Both stand beside the promise wherever it is printed, each with the variances it rests on."""
THRESHOLDS: Final = "share of simulated thresholds"
BESIDE: Final = {
    "false_ship_empty": "share of simulated panels",
    ABOVE: THRESHOLDS,
    **dict.fromkeys(H2_COVERAGE, "share of simulated datasets"),
}


def simulation_rows(report: Mapping[str, Any] | None) -> Rows:
    """Number 2. `false_block` is the highest rate of the harmless cases, `false_block.2.0` that
    of the case with 2.0 changed jobs per person-week.

    A case that could not be built has its row with the reason, and then `false_block` has no value
    either unless another case is already over the limit: the highest rate is not known."""
    unit = "share of simulated panels"
    if report is None:
        names = dict.fromkeys(("false_block", *MARGIN_CASES.values()), unit)
        gates = dict.fromkeys((f"simulation.gates.{name}" for name in GATES), unit)
        return _absent({**names, **gates, **BESIDE}, "simulation")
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
    worst = max(harmless, key=lambda case: case.block, default=None)
    if worst and (worst.block > FALSE_BLOCK_LIMIT or not _unbuilt(sim, "harmless")):
        add("false_block", worst, "block", worst.block, FALSE_BLOCK_LIMIT)
    for case in sim.cases:
        if case.id in MARGIN_CASES:
            add(MARGIN_CASES[case.id], case, "ship", case.ship, FALSE_SHIP_LIMIT)
    names = {"harmless": "false_block.{size}", "empty_at_margin": None, **MARGIN_CASES}
    made += _unbuilt_rows(sim, "simulation", unit, ASSUMED, names)
    have = {found.id for found in made}
    for name, case_id in (
        ("false_block", "harmless"),
        *((name, case_id) for case_id, name in MARGIN_CASES.items()),
    ):
        if name not in have:
            why = _unbuilt(sim, case_id)
            made.append(row(name, None, unit=unit, source="simulation", status="not_run",
                            reason=f"not every case could be built with {ASSUMED}: {why}" if why
                            else "reports/sim.json does not hold it"))  # fmt: skip
    made += _gate_rows(sim, "simulation", unit, ASSUMED, "sim.json")
    return [*made, *_beside_the_gates(sim)]


def _unbuilt(report: Simulation, *cases: str) -> str:
    """Why cases with these ids could not be built, or nothing."""
    gone = report.assumptions.get("not_reachable", [])
    return "; ".join(case["reason"] for case in gone if case["id"] in cases)


def _unbuilt_rows(
    report: Simulation, prefix: str, unit: str, variances: str, names: Mapping[str, str | None]
) -> Rows:
    """A row for each case that could not be built. `names` gives the id that the case would have
    had, or None if another row says it already."""
    made = []
    for case in report.assumptions.get("not_reachable", []):
        size = f"{case['changed_per_week']:.1f}"
        name = names.get(case["id"], f"{prefix}.{case['id']}.{size}")
        if name is not None:
            made.append(row(name.format(size=size), None, unit=unit, source="simulation",
                            status="not_run",
                            reason=f"this case could not be built with {variances}: "
                            f"{case['reason']}"))  # fmt: skip
    return made


def _gate_rows(report: Simulation, prefix: str, unit: str, variances: str, file: str) -> Rows:
    """Whether each limit on number 2 was shown to hold. The state is the one in the file, and the
    value is the highest rate of its cases."""
    states = report.assumptions.get("gates", {})
    made: Rows = []
    for name, (cases, word, limit) in GATES.items():
        full, state = f"{prefix}.gates.{name}", states.get(name)
        rates = [getattr(case, word) for case in report.cases if case.id in cases]
        if state in ("met", "missed") and rates:
            made.append(
                share(full, round(max(rates) * report.panels), report.panels, unit=unit,
                      source="simulation", status="ok" if state == "met" else "missed",
                      reason=f"the highest rate of its cases, with {variances}; allowed: at most "
                      f"{limit:.0%}")
            )  # fmt: skip
            continue
        if state not in (None, "not reachable"):
            raise ValueError(f"reports/{file} gives the gate {name} as {state!r}")
        why = f"reports/{file} does not hold it"
        if state is not None:
            told = _unbuilt(report, *cases) or "no case of this kind was measured"
            why = f"at most {limit:.0%} could not be confirmed with {variances}: {told}"
        made.append(row(full, None, unit=unit, source="simulation", status="not_run", reason=why))
    return made


def _promise_row(name: str, report: Simulation, variances: str, file: str) -> MetricRow:
    """How often one drawn threshold does not keep the promise, which holds on average only."""
    promise = report.assumptions.get("threshold_promise", {})
    above, drawn = promise.get("above_alpha"), promise.get("thresholds")
    if above is None or not drawn:
        return row(name, None, unit=THRESHOLDS, source="simulation", status="not_run",
                   reason=f"reports/{file} does not hold it")  # fmt: skip
    return share(
        name, above, drawn, unit=THRESHOLDS, source="simulation",
        reason=f"with {variances}; the published threshold comes from one draw of the calibration "
        "people; this share of such thresholds has a true rate of bad mornings above the stated "
        "risk",
    )  # fmt: skip


def _beside_the_gates(sim: Simulation) -> Rows:
    """Simulated rates that decide nothing, printed so that nobody assumes a better one."""
    held = sim.assumptions
    empty: Mapping[str, Any] = held.get("empty_mornings_false_ship", {})
    found: Rows = []

    def add(
        name: str, hits: float | None, n: int | None, unit: str, why: str,
        status: Literal["ok", "missed"] = "ok", gone: str = "",
    ) -> None:  # fmt: skip
        if hits is None or not n:
            found.append(row(name, None, unit=unit, source="simulation", status="not_run",
                             reason=f"this case could not be built with {ASSUMED}: {gone}" if gone
                             else "reports/sim.json does not hold it"))  # fmt: skip
            return
        found.append(share(name, round(hits), n, unit=unit, source="simulation", reason=why,
                           status=status))  # fmt: skip

    ship, panels = empty.get("ship"), empty.get("panels", 0)
    names = list(BESIDE)
    add(names[0], None if ship is None else ship * panels, panels, BESIDE[names[0]],
        "the third condition for SHIP, mornings with nothing, has no limit on this rate",
        gone=_unbuilt(sim, "empty_at_margin"))  # fmt: skip
    found.append(_promise_row(ABOVE, sim, ASSUMED, "sim.json"))
    return [*found, *_h2_rows(sim, measured=False)]


def _h2_rows(sim: Simulation | None, *, measured: bool) -> Rows:
    """Publish every H2 coverage check, with the variance source that produced it."""
    variances = MEASURED if measured else ASSUMED
    file = "power.json" if measured else "sim.json"
    held = sim.assumptions.get("human_label_coverage", {}) if sim is not None else {}
    rows: Rows = []
    for base, (check, estimator) in H2_COVERAGE.items():
        name = f"{base}.measured_variances" if measured else base
        one = held.get(check)
        if not isinstance(one, dict) or not one.get("datasets") or one.get(estimator) is None:
            why = (
                f"this case could not be built with {variances}: {one}"
                if isinstance(one, str) and one
                else f"reports/{file} does not hold it"
            )
            rows.append(
                row(
                    name, None, unit=BESIDE[base], source="simulation", status="not_run", reason=why
                )
            )
            continue
        datasets = one["datasets"]
        # The stored word decides. Older files have only the share, never use its interval.
        told = one.get("result", {}).get(estimator)
        status = (
            RESULTS[told]
            if told is not None
            else ("missed" if one[estimator] < H2_TARGET else "ok")
        )
        rows.append(
            share(
                name,
                round(one[estimator] * datasets),
                datasets,
                unit=BESIDE[base],
                source="simulation",
                status=status,
                reason=f"target {H2_TARGET:.0%} with {variances}: how often the interval for H2 "
                "holds the truth when employers vary as well as people",
            )
        )
    return rows


def power_rows(report: Mapping[str, Any] | None) -> Rows:
    """The simulation again, with the variances of the dev and calibration people."""
    unit = "share of panels"
    if report is None:
        gates = (f"power.gates.{name}" for name in GATES)
        names = {**dict.fromkeys(("power", *gates), unit), ABOVE_MEASURED: THRESHOLDS}
        return [*_absent(names, "simulation"), *_h2_rows(None, measured=True)]
    power = Simulation.model_validate(report)
    built = [
        share(f"power.{case.id}.{case.changed_per_week:.1f}.{word}", round(value * power.panels),
              power.panels, unit=unit, source="simulation")
        for case in power.cases
        for word, value in (
            ("block", case.block), ("ship", case.ship), ("not_enough", case.not_enough),
        )
    ]  # fmt: skip
    return [
        *built,
        *_unbuilt_rows(power, "power", unit, MEASURED, {}),
        *_gate_rows(power, "power", unit, MEASURED, "power.json"),
        _promise_row(ABOVE_MEASURED, power, MEASURED, "power.json"),
        *_h2_rows(power, measured=True),
    ]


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
