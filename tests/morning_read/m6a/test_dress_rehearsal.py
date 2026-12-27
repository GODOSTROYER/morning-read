"""The whole path of the report on made-up labels, before any real one exists (MILESTONES M6a).

It writes to temporary folders only, and the last tests prove that nothing made up can reach
`reports/` or the database.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from evals import judge_labels, pipeline, report, run
from evals.judge_labels import Judge, SyntheticRefused
from evals.run import Contents
from evals.scored import NEW, OLD, compared
from morning_read import db, engine, replay
from morning_read.schemas import HumanGrade, MetricRow
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS, world


def build(judged: Judge | None, human: list[HumanGrade] | None = None) -> Contents:
    return run.build(
        world(), "evaluate", corpus_kind="public", judge=judged, human=human or [], draws=DRAWS
    )


@cache
def good_judge() -> Contents:
    return build(made.judge())


def row(contents: Contents, name: str, source: str = "full") -> MetricRow:
    [found] = [r for r in contents.metrics if (r.id, r.label_source) == (name, source)]
    return found


def comparison(contents: Contents, source: str) -> Any:
    return next(
        (c for c in contents.comparisons if (c.role, c.label_source) == ("primary", source)),
        None,
    )


def test_the_rehearsal_has_changes_to_look_at() -> None:
    found = comparison(good_judge(), "full")
    assert sum(len(p.changed) for p in found.people) >= 10


def test_a_good_judge_gives_both_numbers_and_both_thresholds() -> None:
    contents = good_judge()
    rate = row(contents, "bad_morning_rate")
    assert rate.value is not None and rate.reason and "tated" in rate.reason
    assert row(contents, "base.threshold").value is not None
    found = comparison(contents, "full")
    assert found.role == "primary" and found.label_coverage == 1.0
    assert [(v.cannot_tell, v.unlabelled) for v in found.versions] == [("bad", None), ("good", None)]  # fmt: skip
    for name in ("d_bad", "d_good"):
        assert getattr(found.fixed, name) == row(contents, f"{name}:{NEW}")
        assert getattr(found.recalibrated, name) == row(contents, f"recalibrated.{name}:{NEW}")
    assert contents.gates_failed == ()
    corrected = row(contents, "bad_morning_rate.if_judge_errs")
    assert corrected.value == pytest.approx(rate.value) and "draws skipped" in str(corrected.reason)


def test_cannot_tell_and_missing_grades_count_as_bad_in_number_3() -> None:
    # Few enough that a threshold still qualifies. With many, everything is held and both sides are 0.
    judged = made.judge(cannot_tell=0.05, missing=0.02)
    contents = build(judged)
    table = judge_labels.full_table(world(), judged)
    assert {replay.CANNOT_TELL, replay.UNLABELLED} <= set(np.unique(table).tolist())
    w = world().with_labels("full", table)
    lam = pipeline.calibrate(w, OLD, label_source="full")
    base = pipeline.run_policy(w, OLD, lam=lam)
    who = w.scene.panel.indices(w.ids("evaluate"))
    days = [
        [int(table[p, o]) for o in base.slates.openings[p, m][base.sent[p, m]].tolist()]
        for p in who.tolist()
        for m in range(5)
    ]
    sent = [label for day in days for label in day]
    assert lam is not None and sent
    assert replay.CANNOT_TELL in sent or replay.UNLABELLED in sent
    rate = np.mean([any(label != replay.GOOD for label in day) for day in days])
    # Taking the uncertain ones as good would give another rate, so the comparison can fail.
    assert rate > np.mean([replay.BAD in day for day in days])
    assert row(contents, "bad_morning_rate").value == pytest.approx(rate) != 0
    offered = {
        (p, o) for p in who.tolist() for o in base.slates.openings[p].ravel().tolist() if o >= 0
    }
    judged_ones = [table[pair] for pair in offered if not w.plainly_bad[pair]]
    for name, code in (("cannot_tell", replay.CANNOT_TELL), ("missing", replay.UNLABELLED)):
        found = row(contents, f"labels.slate_jobs.{name}")
        assert found.value == pytest.approx(judged_ones.count(code) / len(judged_ones)) != 0


def changed_pairs(judged: Judge) -> list[made.Pair]:
    w = world().with_labels("full", judge_labels.full_table(world(), judged))
    found = compared(w, w.ids("evaluate"), "full", DRAWS).found
    return [(c.person_id, c.opening_id) for c in found.changes if c.label == "good"]


def test_below_95_percent_coverage_there_is_no_full_verdict() -> None:
    judged = made.judge()
    # Losing a grade among evaluation people moves no threshold, so the same jobs change.
    contents = build(made.without(judged, changed_pairs(judged)[:4]))
    found = comparison(contents, "full")
    assert found.label_coverage < 0.95 and found.versions == []
    assert found.result == "NOT ENOUGH EVIDENCE" and "coverage" in found.result_reason
    assert row(contents, f"label_coverage:{NEW}").status == "missed"
    assert comparison(contents, "code").label_source == "code"


def test_missing_labels_above_95_percent_are_coded_both_ways() -> None:
    """The invented rule change moves few jobs, so here a change that moves many stands in for it.

    A verdict needs one threshold in both runs (EVAL_PLAN 5.3). The stand-in keeps the old
    threshold and scales every risk down, keeping their order: it sends what the old policy would
    send at the looser threshold of a stated risk of 0.3.
    """
    judged = made.judge()
    w = world().with_labels("full", judge_labels.full_table(world(), judged))
    ids = w.ids("evaluate")
    lam = pipeline.calibrate(w, OLD, label_source="full")
    loose = pipeline.calibrate(w, OLD, label_source="full", alpha=0.3)
    assert lam is not None and loose is not None and 0 < lam < loose
    factor = lam / loose
    lower = engine.Transforms("lower-risk", risk=lambda seen: seen.risk * factor)
    old = pipeline.run_policy(w, OLD, lam=lam)
    new = pipeline.run_policy(w, OLD, lower, lam=lam)
    assert new.lam == old.lam == lam
    moved = [c for c in pipeline.compare_runs(w, old, new, people=ids, label_source="full",
                                              verdict=False, draws=20).changes]  # fmt: skip
    assert len(moved) > 40
    # A pair with a judge grade, so that losing the grade leaves it unlabelled.
    pair = next((c.person_id, c.opening_id) for c in moved if c.label == "good")
    less = w.with_labels("full", judge_labels.full_table(world(), made.without(judged, [pair])))
    found = pipeline.compare_runs(less, old, new, people=ids, label_source="full", draws=200)
    assert 0.95 <= found.label_coverage < 1 and found.verdict is not None
    codings = {(v.cannot_tell, v.unlabelled) for v in found.verdict.versions}
    assert codings == {(c, u) for c in ("bad", "good") for u in ("worst", "best")}


@pytest.mark.parametrize(("specificity", "sensitivity"), [(50, 60), (60, 50)])
def test_a_judge_that_fails_the_planted_pairs_withholds_everything(
    specificity: int, sensitivity: int
) -> None:
    contents = build(made.judge(specificity=specificity, sensitivity=sensitivity))
    assert [c.label_source for c in contents.comparisons if c.role == "primary"] == ["code"]
    for name in ("bad_morning_rate", "coverage", f"d_bad:{NEW}", "bad_morning_rate.if_judge_errs"):
        found = row(contents, name)
        assert (found.status, found.value) == ("withheld", None)
        assert f"passed {specificity} of 60" in str(found.reason)
    assert row(contents, "bad_morning_rate", "combined").status == "withheld"
    assert row(contents, "judge.specificity").status == "missed"
    assert row(contents, "bad_morning_rate", "code").value is not None


def test_a_borderline_judge_gives_a_rate_and_no_verdict() -> None:
    contents = build(made.judge(specificity=54))
    rate = row(contents, "bad_morning_rate")
    assert rate.value is not None and "dominated by judge error" in str(rate.reason)
    assert "supported" not in str(rate.reason) and rate.status == "ok"
    assert row(contents, f"d_bad:{NEW}").status == "withheld"
    assert [c.label_source for c in contents.comparisons if c.role == "primary"] == ["code"]


def test_the_judge_rows_come_from_its_own_groups() -> None:
    contents = good_judge()
    assert row(contents, "judge.specificity").value == pytest.approx(59 / 60)
    assert row(contents, "judge.sensitivity").value == pytest.approx(56 / 60)
    assert row(contents, "judge.borderline_errors").n == 40
    kappa = row(contents, "judge.repeat_kappa")
    assert kappa.n == 20 and kappa.value is not None and kappa.value < 1
    removed = row(contents, "wrongly_removed")
    assert removed.n == len(made.removed_pairs(30)) and removed.value == pytest.approx(3 / removed.n)  # fmt: skip
    assert row(contents, "cues.judge_grade_change").value == 0


# --------------------------------------------------------------------------------------
# Weighted human labels
# --------------------------------------------------------------------------------------


@cache
def asked() -> made.Asked240:
    return made.sample(made.judge())


def test_human_grades_give_three_rows_for_each_number() -> None:
    contents = build(made.judge(), made.human(asked()))
    for name in ("bad_morning_rate", f"d_bad:{NEW}", f"d_good:{NEW}"):
        alone, both = row(contents, name, "human"), row(contents, name, "combined")
        assert alone.value is not None and both.value is not None
        assert both.interval_method == "ppi_plus_plus"
        assert row(contents, name, "full").value is not None
    slots = asked().sample.slots
    assert row(contents, "human_labels", "none").value == len(slots)
    # The estimate of people alone, by hand: weighted bad mornings over all mornings.
    mornings: dict[tuple[str, int | None], list[Any]] = {}
    for slot in slots:
        if slot.sample == "H1":
            mornings.setdefault((slot.person_id, slot.morning), []).append(slot)
    bad = sum(
        any(asked().truth[s.person_id, s.opening_id] for s in group) / group[0].inclusion_prob
        for group in mornings.values()
    )
    assert row(contents, "bad_morning_rate", "human").value == pytest.approx(bad / (80 * 5))


def test_no_human_grade_is_no_human_number() -> None:
    contents = good_judge()
    for source in ("human", "combined"):
        found = row(contents, "bad_morning_rate", source)
        assert found.status == "not_run"
        assert found.reason == "model-judged; human labels 0 of 240 planned"


def test_a_withdrawn_rater_leaves_an_estimate_with_the_three_counts() -> None:
    grades = made.human(asked())
    left = [g for g in grades if g.rater != grades[0].rater]
    contents = build(made.judge(), left)
    mornings: dict[tuple[str, int | None], list[Any]] = {}
    for slot in asked().sample.slots:
        if slot.sample == "H1":
            mornings.setdefault((slot.person_id, slot.morning), []).append(slot)
    kept = [g for g in mornings.values() if g[0].primary != grades[0].rater]
    assert 0 < len(kept) < len(mornings)
    told = f"{len(mornings)} mornings drawn, {len(kept)} returned, {len(mornings) - len(kept)} lost"
    for source in ("human", "combined"):
        found = row(contents, "bad_morning_rate", source)
        assert found.value is not None and told in str(found.reason)
        for name in ("d_bad", "d_good"):
            assert " lost" in str(row(contents, f"{name}:{NEW}", source).reason)
    # By hand: the weights of the returned mornings add up to those of all the drawn ones.
    bad = sum(
        any(asked().truth[s.person_id, s.opening_id] for s in group) / group[0].inclusion_prob
        for group in kept
    )
    weights = [sum(1 / g[0].inclusion_prob for g in some) for some in (mornings.values(), kept)]
    expected = bad * weights[0] / weights[1] / (80 * 5)
    assert row(contents, "bad_morning_rate", "human").value == pytest.approx(expected)
    assert told in report.markdown(report.as_data(contents))


def test_one_lost_grade_loses_its_whole_morning_and_is_never_good() -> None:
    grades = made.human(asked(), grade=0)
    # One good morning, so that the grades differ and have an interval.
    good = next(g for g in grades if g.sample == "H1")
    unit = (good.person_id, good.morning)
    grades = [
        g.model_copy(update={"grade": 3}) if (g.person_id, g.morning) == unit else g for g in grades
    ]
    lost = next(g for g in grades if g.sample == "H1" and g.grade == 0)
    before = row(build(made.judge(), grades), "bad_morning_rate", "human")
    after = row(build(made.judge(), [g for g in grades if g is not lost]), "bad_morning_rate", "human")  # fmt: skip
    assert "1 lost" in str(after.reason) and " 0 lost" in str(before.reason)
    # Taken as good, the lost morning would pull the rate down by its whole weight.
    assert before.value is not None and after.value is not None
    weight = 1 / lost.inclusion_prob / (80 * 5)
    assert after.value > before.value - 0.6 * weight


def test_when_every_morning_is_lost_there_is_a_reason_and_no_number() -> None:
    grades = [g for g in made.human(asked()) if g.sample == "H2"]
    contents = build(made.judge(), grades)
    found = row(contents, "bad_morning_rate", "human")
    assert found.status == "not_run" and " 0 returned" in str(found.reason)
    assert row(contents, f"d_bad:{NEW}", "human").value is not None


def test_a_grade_without_the_full_text_is_left_out_and_counted() -> None:
    grades = made.human(asked())
    first = next(n for n, g in enumerate(grades) if g.sample == "H1")
    grades[first] = grades[first].model_copy(update={"saw_full_text": False})
    found = row(build(made.judge(), grades), "bad_morning_rate", "human")
    assert "1 returned without the full posting text and left out" in str(found.reason)


def test_the_note_about_employers_stands_beside_number_4_only() -> None:
    contents = build(made.judge(), made.human(asked()))
    note = "between people but not between employers"
    assert note in str(row(contents, f"d_bad:{NEW}", "combined").reason)
    assert note not in str(row(contents, "bad_morning_rate", "combined").reason)


def test_grades_that_are_all_alike_get_no_false_interval() -> None:
    contents = build(made.judge(), made.human(asked(), grade=3))
    rate = row(contents, "bad_morning_rate", "human")
    assert rate.value == 0 and rate.high is not None and rate.high > 0
    assert rate.interval_method == "zero_upper_bound_people"


def test_a_high_rate_by_people_is_said_in_words() -> None:
    grades = made.human(asked(), grade=0)
    # One good morning, because a sample of equal grades has no interval of its own.
    first = next(n for n, g in enumerate(grades) if g.sample == "H1")
    slot = (grades[first].person_id, grades[first].morning)
    grades = [
        g.model_copy(update={"grade": 3}) if (g.person_id, g.morning) == slot else g for g in grades
    ]
    contents = build(made.judge(), grades)
    found = row(contents, "bad_morning_rate", "combined")
    assert found.status == "missed"
    assert "stated risk not supported by human labels" in str(found.reason)


def test_grades_drawn_from_other_runs_are_refused() -> None:
    grades = made.human(asked())
    grades[0] = grades[0].model_copy(update={"inclusion_prob": 0.123})
    with pytest.raises(ValueError, match="other runs"):
        build(made.judge(), grades)


# --------------------------------------------------------------------------------------
# A quantity that could not be worked out
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["d_bad", "d_empty3", "bad_morning_new"])
def test_a_missing_quantity_is_not_run_and_no_verdict_is_asked_for(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    real = pipeline.compare_runs

    def broken(*args: Any, **more: Any) -> replay.Comparison:
        if more.get("verdict", True):
            pytest.fail("a verdict was asked for although a quantity is missing")
        found = real(*args, **more)
        lost = replace(getattr(found.versions[0], name), estimate=float("nan"))
        return replace(found, versions=(replace(found.versions[0], **{name: lost}),))

    monkeypatch.setattr(pipeline, "compare_runs", broken)
    contents = build(None)
    assert contents.comparisons == ()
    found = row(contents, f"{name}:{NEW}", "code")
    assert (found.status, found.value, found.low) == ("not_run", None, None)
    assert "missing" in str(found.reason)
    assert "nan" not in report.markdown(report.as_data(contents)).lower().split()


# --------------------------------------------------------------------------------------
# Nothing made up gets out
# --------------------------------------------------------------------------------------


def test_the_report_is_written_to_a_temporary_folder_and_marked(tmp_path: Path) -> None:
    contents = build(made.judge(), made.human(asked()))
    assert contents.synthetic
    report.write(SETTINGS, contents, tmp_path)
    data = json.loads((tmp_path / "report.json").read_text("utf-8"))
    assert data["synthetic"] is True
    assert [c["role"] for c in data["comparisons"]].count("primary") == 2
    text = (tmp_path / "report.md").read_text("utf-8")
    assert "A rehearsal on made-up people and labels. No number here is a result." in text


@pytest.mark.parametrize("where", [None, "reports", "reports/deeper", "docs", "."])
def test_no_writer_puts_a_rehearsal_into_the_repository(where: str | None) -> None:
    before = sorted(SETTINGS.reports.iterdir())
    folder = None if where is None else SETTINGS.root / where
    with pytest.raises(SyntheticRefused):
        report.write(SETTINGS, good_judge(), folder)
    assert sorted(SETTINGS.reports.iterdir()) == before


def test_one_made_up_part_marks_the_whole_report() -> None:
    """The invented world alone, with no label at all, is already a rehearsal."""
    assert build(None).synthetic


def test_made_up_judge_grades_never_reach_the_database(tmp_path: Path) -> None:
    database = db.connect(tmp_path / "labels.sqlite")
    db.metadata.create_all(database)
    with pytest.raises(SyntheticRefused):
        judge_labels.store_judge(database, made.judge())
    assert db.load_labels(database, "judge") == {}


def test_the_reader_of_human_grades_refuses_made_up_ones(tmp_path: Path) -> None:
    from dataclasses import replace

    from morning_read.hashing import canonical_json
    from morning_read.labels import grades

    settings = replace(SETTINGS, root=tmp_path)
    rows = made.human(asked())
    with pytest.raises(ValueError, match="synthetic"):
        grades.store(settings, rows[0].rater, [r for r in rows if r.rater == rows[0].rater])
    path = grades.grades_path(settings)
    assert not path.exists()
    path.parent.mkdir(parents=True)
    path.write_text(canonical_json(rows[0].row()) + "\n", "utf-8")
    with pytest.raises(ValueError, match="not a person's grade"):
        grades.load(settings)
