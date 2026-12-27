"""What the report must not hide: missed targets, cases that could not be built, uncertain labels,
lost grades, and how few employers may stand behind a result."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from functools import cache
from typing import Any, Final

import numpy as np
import pytest

from evals import components, effects, judge_labels, judged, report, results, run
from evals import metrics as m
from evals.metrics import Sends
from evals.scored import NEW, Scored, bad_table, compared
from morning_read import replay, stats
from morning_read.schemas import JudgeGradeStored, MetricRow
from scripts.check_license import MAX_STRING
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS, world

GATES: Final = ("false_block", "false_ship")


def by_id(rows: Iterable[MetricRow]) -> dict[str, MetricRow]:
    rows = list(rows)
    assert len({r.id for r in rows}) == len(rows)
    return {r.id: r for r in rows}


def committed(name: str) -> Any:
    return components.load(SETTINGS, name)


# --------------------------------------------------------------------------------------
# Number 2: missed coverage targets, and cases that could not be built
# --------------------------------------------------------------------------------------


def coverage_results(found: Any) -> dict[str, str]:
    """The word that the simulation gave each of the four H2 coverage targets."""
    held = found["assumptions"]["human_label_coverage"]
    return {
        f"h2_interval_coverage.{case}.{who}": held[f"h2_{case}_employers_vary"]["result"][who]
        for case in ("harmless", "bad_at_margin")
        for who in ("humans_alone", "combined")
    }


def test_the_four_coverage_rows_say_what_the_simulation_says() -> None:
    for name in ("sim.json", "power.json"):
        found = committed(name)
        rows, said = by_id(components.simulation_rows(found)), coverage_results(found)
        assert len(said) == 4
        for row, word in said.items():
            assert rows[row].status == {"PASS": "ok", "MISSED": "missed"}[word], (name, row)


def test_both_simulations_reach_the_report_with_their_own_coverage_results() -> None:
    # Feeding each file separately through simulation_rows does not test the production wiring.
    rows = by_id([r for r in components.rows(SETTINGS) if r.id.startswith("h2_interval_coverage.")])
    for file, suffix in (("sim.json", ""), ("power.json", ".measured_variances")):
        held = committed(file)["assumptions"]["human_label_coverage"]
        for case in ("harmless", "bad_at_margin"):
            source = held[f"h2_{case}_employers_vary"]
            for who in ("humans_alone", "combined"):
                name = f"h2_interval_coverage.{case}.{who}{suffix}"
                given = rows[name]
                assert given.n == source["datasets"]
                assert given.value == pytest.approx(source[who])
                assert given.status == {"PASS": "ok", "MISSED": "missed"}[source["result"][who]]
                assert ("measured variances" if suffix else "assumed variances") in str(
                    given.reason
                )
    assert len(rows) == 8


def test_h2_coverage_is_explained_even_when_the_measured_input_is_missing() -> None:
    absent = by_id(components.power_rows(None))
    found = committed("power.json")
    del found["assumptions"]["human_label_coverage"]
    missing = by_id(components.power_rows(found))
    for name in coverage_results(committed("power.json")):
        for rows in (absent, missing):
            entry = rows[f"{name}.measured_variances"]
            assert entry.status == "not_run" and entry.value is None
            assert "power.json" in str(entry.reason)


def test_the_word_in_the_file_decides_and_not_the_interval() -> None:
    found = committed("sim.json")
    check = found["assumptions"]["human_label_coverage"]["h2_harmless_employers_vary"]
    for word, status in (("MISSED", "missed"), ("PASS", "ok")):
        check["result"]["combined"] = word
        rows = by_id(components.simulation_rows(found))
        assert rows["h2_interval_coverage.harmless.combined"].status == status
    check["result"]["combined"] = "maybe"
    with pytest.raises(KeyError):
        components.simulation_rows(found)


def without_cases(*gone: tuple[str, float]) -> dict[str, Any]:
    """The committed simulation as it would be had these cases not been built."""
    found: dict[str, Any] = committed("sim.json")
    missing = [{"id": c, "changed_per_week": n, "reason": f"{c}@{n}: made up"} for c, n in gone]
    found["cases"] = [
        c for c in found["cases"] if (c["id"], c["changed_per_week"]) not in set(gone)
    ]
    held = found["assumptions"]
    held["not_reachable"] = missing
    ids = {c for c, _ in gone}
    held["gates"] = {
        "false_block": "not reachable" if "harmless" in ids else "met",
        "false_ship": "not reachable" if ids & {"bad_at_margin", "good_at_margin"} else "met",
    }
    return found


def test_a_case_with_measured_variances_that_could_not_be_built_has_a_row() -> None:
    found = committed("power.json")
    rows = by_id(components.power_rows(found))
    assert found["assumptions"]["not_reachable"], "the test needs such a case"
    for case in found["assumptions"]["not_reachable"]:
        row = rows[f"power.{case['id']}.{case['changed_per_week']:.1f}"]
        assert (row.status, row.value) == ("not_run", None) and case["reason"] in str(row.reason)
    for name in GATES:
        row, state = rows[f"power.gates.{name}"], found["assumptions"]["gates"][name]
        assert row.status == {"met": "ok", "missed": "missed", "not reachable": "not_run"}[state]
        assert state != "not reachable" or "measured variances" in str(row.reason)


def test_a_missing_case_with_assumed_variances_is_never_silent() -> None:
    gone = (("harmless", 3.1), ("good_at_margin", 1.2), ("good_at_margin_judge_errors", 1.2))
    rows = by_id(components.simulation_rows(without_cases(*gone)))
    names = ("false_block.3.1", "false_ship_good", "simulation.good_at_margin_judge_errors.1.2")
    for name, (case, size) in zip(names, gone, strict=True):
        assert rows[name].status == "not_run", name
        assert f"{case}@{size}: made up" in str(rows[name].reason)
    # The highest harmless rate is not known while one harmless case is missing.
    assert rows["false_block"].status == "not_run" and "3.1" in str(rows["false_block"].reason)
    for name in GATES:
        assert rows[f"simulation.gates.{name}"].status == "not_run"
    assert rows["false_ship_bad"].status == "ok" and rows["false_block.1.2"].status == "ok"


def test_a_gate_that_was_met_or_missed_shows_its_worst_rate() -> None:
    found = committed("sim.json")
    rows = by_id(components.simulation_rows(found))
    worst = max(c["ship"] for c in found["cases"] if c["id"] != "harmless")
    assert rows["simulation.gates.false_ship"].value == pytest.approx(worst)
    assert rows["simulation.gates.false_block"].value == rows["false_block"].value
    assert {rows[f"simulation.gates.{name}"].status for name in GATES} == {"ok"}
    # One case over the limit misses the gate, also when another could not be built.
    found = without_cases(("harmless", 3.1))
    found["cases"][0]["block"] = 0.5
    found["assumptions"]["gates"]["false_block"] = "missed"
    rows = by_id(components.simulation_rows(found))
    assert rows["simulation.gates.false_block"].status == rows["false_block"].status == "missed"


def test_new_keys_in_the_simulation_files_change_nothing() -> None:
    for name, rows in (("sim.json", components.simulation_rows), ("power.json", components.power_rows)):  # fmt: skip
        found = committed(name)
        before = rows(found)
        held = found["assumptions"]
        held["something_new"] = {"a": 1}
        for check in held["human_label_coverage"].values():
            check["something_new"] = 7
        assert rows(found) == before


# --------------------------------------------------------------------------------------
# Number 4: uncertain labels, read against the new policy
# --------------------------------------------------------------------------------------


Answers = dict[made.Pair, JudgeGradeStored | None]
Chosen = Callable[[replay.Change], bool]


HOLDS: Final = "pay-unstated-holds"
"""A policy that takes jobs away. The primary change removes none in the invented world."""


@cache
def certain(policy: str = NEW) -> Scored:
    return scored(made.slate_answers(0.0, 0.0), policy)


def scored(answers: Any, policy: str = NEW) -> Scored:
    w = judged_world(answers)
    return compared(w, w.ids("evaluate"), "full", DRAWS, policy)


def judged_world(answers: Any) -> Any:
    return world().with_labels("full", judge_labels.full_table(world(), made.judge(slates=answers)))


def answered(changed: Iterable[replay.Change], answer: JudgeGradeStored | None) -> Answers:
    pairs = {(c.person_id, c.opening_id) for c in changed}
    return {**made.slate_answers(0.0, 0.0), **dict.fromkeys(pairs, answer)}


def judged_changes(chosen: Chosen, policy: str = NEW) -> list[replay.Change]:
    """Changed jobs that the judge decides. Evaluation grades move no threshold."""
    known = made.slate_answers(0.0, 0.0)
    return [c for c in certain(policy).found.changes
            if chosen(c) and (c.person_id, c.opening_id) in known]  # fmt: skip


def rows_of(answers: Answers, policy: str = NEW) -> tuple[Scored, dict[str, MetricRow]]:
    found = scored(answers, policy)
    return found, by_id(effects.effect_rows(judged_world(answers), found, DRAWS))


def range_by_hand(found: Scored, name: str) -> tuple[float, float]:
    """The lowest and highest effect over all ways to read the uncertain labels."""
    totals = []
    for unclear_is_bad in (True, False):
        for missing_is_worst in (True, False):
            total = 0
            for change in found.found.changes:
                bad = {
                    "good": False, "bad": True, "cannot_tell": unclear_is_bad,
                    "unlabelled": change.added == missing_is_worst,
                }[change.label]  # fmt: skip
                if bad == (name == "d_bad"):
                    total += 1 if change.added else -1
            totals.append(total / len(found.ids))
    return min(totals), max(totals)


def test_a_removed_job_that_nobody_could_judge_earns_the_new_rule_nothing() -> None:
    removed = judged_changes(lambda c: not c.added, HOLDS)
    assert len(removed) >= 5
    found, rows = rows_of(answered(removed, made.grade(None)), HOLDS)
    assert {c.label for c in found.found.changes if not c.added} >= {"cannot_tell"}
    (_, bad), (good, _) = (range_by_hand(found, name) for name in ("d_bad", "d_good"))
    assert bad > range_by_hand(found, "d_bad")[0], "the readings do not differ"
    assert rows[f"d_bad:{HOLDS}"].value == pytest.approx(bad)
    assert rows[f"d_good:{HOLDS}"].value == pytest.approx(good)
    for name in ("d_bad", "d_good"):
        low, high = range_by_hand(found, name)
        assert f"from {low:+.3f} to {high:+.3f}" in str(rows[f"{name}:{HOLDS}"].reason)
        assert "worst for the new policy" in str(rows[f"{name}:{HOLDS}"].reason)


def test_an_added_job_that_nobody_could_judge_counts_as_bad() -> None:
    found, rows = rows_of(answered(judged_changes(lambda c: c.added), made.grade(None)))
    assert rows[f"d_bad:{NEW}"].value == pytest.approx(range_by_hand(found, "d_bad")[1])
    assert rows[f"d_good:{NEW}"].value == pytest.approx(range_by_hand(found, "d_good")[0])


def test_with_few_labels_the_row_still_shows_both_extremes() -> None:
    changed = judged_changes(lambda c: True)
    found, rows = rows_of(answered(changed[: len(changed) // 2], None))
    assert found.found.label_coverage < 0.95 and found.found.verdict is not None
    assert found.found.verdict.result == "NOT ENOUGH EVIDENCE"  # as before: only the display moves
    for name, worst in (("d_bad", 1), ("d_good", 0)):
        between, row = range_by_hand(found, name), rows[f"{name}:{NEW}"]
        assert between[0] < between[1]
        assert row.value == pytest.approx(between[worst])
        assert f"from {between[0]:+.3f} to {between[1]:+.3f}" in str(row.reason)
        assert "have no label" in str(row.reason)
    # Mornings: an unlabelled job that the new policy sends is a bad one.
    who = world().scene.panel.indices(found.ids)
    sends = m.of_run(found.new).only(who)
    bad = sends.of(bad_table(judged_world(answered(changed[: len(changed) // 2], None)), "full")[who])  # fmt: skip
    assert rows[f"bad_morning_new:{NEW}"].value == pytest.approx(m.bad_morning_rate(sends, bad))


@pytest.mark.parametrize("policy", [NEW, HOLDS])
def test_the_ranges_people_and_groups_use_the_reading_that_is_shown(policy: str) -> None:
    answers = answered(judged_changes(lambda c: True, policy), made.grade(None))
    found, rows = rows_of(answers, policy)
    label = None
    if policy != NEW:
        inputs = {policy: found.found.secondary_inputs()}
        label = stats.secondary_results(world().rule, inputs)[policy]
    record = effects.comparison_record(judged_world(answers), found, rows.values(), label)
    n = len(found.ids)
    for name, worst in (("d_bad", 1), ("d_good", 0)):
        shown = rows[f"{name}:{policy}"].value
        assert shown == pytest.approx(range_by_hand(found, name)[worst])
        assert shown == pytest.approx(sum(getattr(p, name) for p in record.people) / n)
        for left_out in ("company", "morning"):
            row = rows[f"{name}.without_one_{left_out}:{policy}"]
            assert row.value == shown
        if policy == NEW:
            groups = [rows[f"by_appetite.{a}.{name}:{NEW}"] for a in effects.APPETITES]
            assert shown == pytest.approx(sum((g.value or 0) * (g.n or 0) for g in groups) / n)


def test_certain_labels_need_no_words_about_readings() -> None:
    w = world()
    found = compared(w, w.ids("evaluate"), "code", DRAWS)
    rows = by_id(effects.effect_rows(w, found, DRAWS))
    assert rows[f"d_bad:{NEW}"].reason is None


# --------------------------------------------------------------------------------------
# Number 4: how many employers are behind it
# --------------------------------------------------------------------------------------


def test_the_number_of_employers_behind_a_change_is_beside_the_verdict() -> None:
    contents = run.build(world(), "evaluate", corpus_kind="public", judge=made.judge(), draws=DRAWS)
    data = report.as_data(contents)
    page = results.render(data, committed("sim.json"))
    assert page is not None
    corpus, w = world().scene.corpus, world()
    changes = compared(w, w.ids("evaluate"), "code", DRAWS).found.changes
    company = {o: c for o, c in zip(corpus.opening_ids, corpus.company_of.tolist(), strict=True)}
    expected = len({company[c.opening_id] for c in changes})
    [row] = [r for r in contents.metrics
             if (r.id, r.label_source) == (f"employers_with_changes:{NEW}", "code")]  # fmt: skip
    assert row.value == expected and row.unit == "employers"
    assert row.n == len(changes) and "three employers or fewer" in str(row.reason)
    line = f"Employers behind the changed jobs: {expected}."
    verdict = page.split("## 4.")[1].split("**Scored by code")[1].split("\n- ")[0]
    assert line in verdict
    text = report.markdown(data).split(f"## {NEW} against base, scored by code")[1]
    assert line in text.split("\n## ")[0].split("| Row |")[0]


# --------------------------------------------------------------------------------------
# docs/RESULTS.md
# --------------------------------------------------------------------------------------


def page_of(contents: run.Contents) -> tuple[Any, str]:
    data = json.loads(json.dumps(report.as_data(contents)))
    text = results.render(data, committed("sim.json"))
    assert text is not None
    return data, text


@cache
def with_people() -> tuple[Any, str]:
    """A rehearsal in which one of three raters withdraws."""
    asked = made.sample(made.judge())
    grades = made.human(asked)
    left = [g for g in grades if g.rater != grades[0].rater]
    return page_of(
        run.build(world(), "evaluate", corpus_kind="public", judge=made.judge(), human=left,
                  others=components.rows(SETTINGS), draws=DRAWS)
    )  # fmt: skip


def test_no_line_is_longer_than_the_licence_scan_allows() -> None:
    """A long line of a page could be posting text, so the scan refuses it. Nothing is cut."""
    data, page = with_people()
    waiting = report.as_data(report.pending(SETTINGS))
    for document in (data, waiting):
        text = report.markdown(document)
        assert max(map(len, text.splitlines())) <= MAX_STRING
        for row in document["metrics"]:
            assert f"`{row['id']}`" in text
            assert (row["reason"] or "").replace("|", "/") in one_line(text)
    assert max(map(len, page.splitlines())) <= MAX_STRING == results.LONGEST_LINE


def one_line(text: str) -> str:
    return " ".join(text.split())


def test_every_result_with_grades_from_people_carries_the_three_counts() -> None:
    data, text = with_people()
    used = [r for r in data["metrics"]
            if r["label_source"] in ("human", "combined") and r["value"] is not None]  # fmt: skip
    assert len(used) == 6
    for row in used:
        assert " drawn, " in row["reason"] and " returned, " in row["reason"]
        [line] = [part for part in text.split("## Missed")[0].replace("\n  ", " ").splitlines()
                  if results.shown(row) in part and row["reason"] in part
                  and results.BY[row["label_source"]] in part]  # fmt: skip
        assert " lost" in line


def test_the_sentence_about_the_stated_risk_is_not_said_twice() -> None:
    _, text = with_people()
    part = text.split("## 3.")[1].split("## 4.")[0]
    assert part.count("draws skipped") == 0
    for line in part.splitlines():
        if line.startswith("- Mornings with a bad job: "):
            assert "tated" not in line


def test_each_headline_effect_has_both_leave_one_out_ranges() -> None:
    data, text = with_people()
    part = text.split("## 4.")[1].split("## 5.")[0]
    for source in ("full", "code"):
        for name in ("d_bad", "d_good"):
            for left_out in ("morning", "company"):
                [row] = [r for r in data["metrics"] if (r["id"], r["label_source"])
                         == (f"{name}.without_one_{left_out}:{NEW}", source)]  # fmt: skip
                line = f"with any one {left_out} left out: {row['low']:.4g} to {row['high']:.4g}"
                block = part.split(f"**{results.BY[source].capitalize()}:**")[1].split("\n**")[0]
                assert line in block, (source, name, left_out)


def test_what_could_not_be_confirmed_stands_beside_number_2() -> None:
    _, text = with_people()
    part = text.split("## 2.")[1].split("## 3.")[0]
    found = committed("power.json")["assumptions"]
    for case in found["not_reachable"]:
        assert case["reason"] in part
    assert "variances measured on this project's people" in part
    assert part.count("not run") >= len(found["not_reachable"])


# --------------------------------------------------------------------------------------
# Number 3: jobs that nobody judged
# --------------------------------------------------------------------------------------


def test_a_job_that_was_never_judged_is_certainly_bad_in_the_corrected_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    judge = made.judge(missing=0.1)
    w = world().with_labels("full", judge_labels.full_table(world(), judge))
    one = compared(w, w.ids("evaluate"), "full", DRAWS)
    sends = m.of_run(one.old).only(w.scene.panel.indices(one.ids))
    label = w.labels["full"][w.scene.panel.indices(one.ids)]
    person, _, _ = np.nonzero(sends.sent)
    sent = label[person, sends.openings[sends.sent]]
    assert (sent == replay.UNLABELLED).sum() >= 5
    plain = sends.of(w.plainly_bad[w.scene.panel.indices(one.ids)])[sends.sent]
    given: list[Any] = []
    real = stats.corrected_range

    def spy(*args: Any, **more: Any) -> Any:
        given.append(args)
        return real(*args, **more)

    monkeypatch.setattr(stats, "corrected_range", spy)
    rows = by_id(judged.judged_rows(w, one, judge, DRAWS))
    [args] = given
    assert np.array_equal(args[3], plain | (sent == replay.UNLABELLED))
    row = rows["bad_morning_rate.if_judge_errs"]
    assert row.low is not None and row.high is not None and row.value is not None
    assert "never judged" in str(row.reason)
    # A morning with such a job is bad in every draw, however often the judge errs.
    who = w.scene.panel.indices(one.ids)
    sure = Sends(
        sends.openings, sends.sent & (sends.of(w.plainly_bad[who]) | sends.of(label == -1))
    )
    assert row.low >= 0.5 * m.bad_morning_rate(sure, sure.sent) > 0


# --------------------------------------------------------------------------------------
# The share of thresholds above the stated risk, beside the promise
# --------------------------------------------------------------------------------------

BOTH: Final = {
    "threshold_above_limit": ("sim.json", "with assumed variances"),
    "threshold_above_limit.measured_variances": ("power.json", "with measured variances"),
}


def test_both_shares_beside_the_promise_come_from_their_files_and_are_labelled() -> None:
    data, page = with_people()
    held = {r["id"]: r for r in data["metrics"] if r["label_source"] == "simulation"}
    text = report.markdown(data)
    for name, (file, words) in BOTH.items():
        found, row = committed(file)["assumptions"]["threshold_promise"], held[name]
        assert row["value"] == pytest.approx(found["share_above_alpha"], abs=1e-6)
        assert [row["low"], row["high"]] == pytest.approx(
            found["share_above_alpha_interval"], abs=1e-4
        )
        assert row["n"] == found["thresholds"] and words in row["reason"]
        [line] = [part for part in page.split("## 3.")[1].splitlines()
                  if part.startswith("- Drawn thresholds") and words in part.split(":")[0]]  # fmt: skip
        assert results.shown(row) in line
        beside = text.split("**What the stated risk promises:**")[1].split("\n## ")[0]
        assert f"{words}: {row['value']:.4g}" in beside


def test_a_missing_file_leaves_a_reason_for_each_share() -> None:
    rows = by_id([*components.simulation_rows(None), *components.power_rows(None)])
    assert {rows[name].status for name in BOTH} == {"not_run"}
    found = committed("power.json")
    del found["assumptions"]["threshold_promise"]
    row = by_id(components.power_rows(found))["threshold_above_limit.measured_variances"]
    assert row.status == "not_run" and "reports/power.json" in str(row.reason)


# --------------------------------------------------------------------------------------
# The committed report
# --------------------------------------------------------------------------------------


def test_the_committed_report_holds_the_rows_of_the_other_files_as_they_are_now() -> None:
    """After a new `reports/sim.json`, `fields.json` or the like, run `make report` again."""
    held = {(r["id"], r["label_source"]): r for r in committed("report.json")["metrics"]}
    rows = [*components.rows(SETTINGS), components.evaluation_runs(SETTINGS)]
    for row in report.as_data(run.contents(rows, synthetic=False))["metrics"]:
        assert held.get((row["id"], row["label_source"])) == row, "run make report"


def test_the_committed_markdown_is_made_from_the_committed_report() -> None:
    text = (SETTINGS.reports / "report.md").read_text("utf-8")
    assert text == report.markdown(committed("report.json"))


def test_the_committed_report_shows_no_result_before_a_scored_run() -> None:
    stored = committed("report.json")
    if report.last_scored(SETTINGS) is not None:
        assert results.was_scored(stored)
        return
    assert stored["comparisons"] == [] and "opening_example" not in stored
    rows = {(r["id"], r["label_source"]): r for r in stored["metrics"]}
    names = ("bad_morning_rate", f"d_bad:{NEW}", f"d_good:{NEW}")
    wanted = [(name, source) for name in names for source in ("full", "human", "combined")]
    wanted += [(name, "code") for name in names]
    for key in wanted:
        assert rows[key]["status"] == "not_run" and rows[key]["reason"], key


def test_model_interval_stays_visible_alongside_people_with_one_methods_note() -> None:
    data, text = with_people()
    [corrected] = [r for r in data["metrics"] if r["id"] == "bad_morning_rate.if_judge_errs"]
    morning = text.split("## 3.")[1].split("## 4.")[0]
    assert results.shown(corrected) in morning
    assert "[How the judge interval was calculated](#judge-interval)" in morning
    assert text.count('id="judge-interval"') == 1
    assert text.count(corrected["reason"]) == 1
