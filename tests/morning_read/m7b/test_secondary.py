"""The three secondary policies: safe, one setting away from `base`, and never with a verdict."""

from __future__ import annotations

import json
from functools import cache

import numpy as np
import pytest

from evals import judge_plan, pipeline, report, results, run, secondary
from evals.judge_labels import Judge
from evals.run import Contents
from evals.scored import OLD, compared
from evals.secondary import CAPPED, JUDGEABLE, SECONDARY
from morning_read import engine, replay, stats
from morning_read.policies import settings_changed
from morning_read.schemas import JudgeGradeStored, MetricRow
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS, world

LABELS = {
    "Secondary: harm found",
    "Secondary: within the margins",
    "Secondary: not enough evidence",
}
VERDICTS = ("SHIP", "BLOCK", "NOT ENOUGH EVIDENCE", "NO CHANGE")


@cache
def full_judge(missing: float = 0.0) -> Judge:
    """Every slate job under any policy is judged, as when groups 9 and 10 fit under the cap.

    `missing` is the share of evaluation people's jobs without a grade.
    """
    w = world()
    people, openings = w.scene.panel.index_of, w.scene.corpus.index_of
    evaluated = set(w.ids("evaluate"))
    who = [*w.ids("evaluate"), *w.ids("calibrate")]
    pairs = {p for name in (OLD, "stretch-1y", *JUDGEABLE)
             for p in judge_plan.slate_pairs(w, name, who)}  # fmt: skip
    grades: dict[made.Pair, JudgeGradeStored | None] = {}
    for person_id, opening_id in sorted(pairs):
        p, o = people[person_id], openings[opening_id]
        if w.plainly_bad[p, o]:
            continue
        is_good = w.labels["code"][p, o] == replay.GOOD
        gone = person_id in evaluated and made.one_in(missing, "gone", person_id, opening_id)
        grades[person_id, opening_id] = None if gone else made.grade(3 if is_good else 1)
    return made.judge(slates=grades)


@cache
def judged() -> Contents:
    return run.build(world(), "evaluate", corpus_kind="public", judge=full_judge(), draws=DRAWS)


@cache
def code_only() -> Contents:
    return run.build(world(), "evaluate", corpus_kind="public", draws=DRAWS)


def row(contents: Contents, name: str, source: str = "code") -> MetricRow:
    [found] = [r for r in contents.metrics if (r.id, r.label_source) == (name, source)]
    return found


def test_each_differs_from_base_in_one_setting() -> None:
    policies = world().policies
    assert set(policies) == {OLD, "stretch-1y", *SECONDARY}
    for name in SECONDARY:
        assert len(settings_changed(policies[OLD], policies[name])) == 1


def test_no_secondary_policy_breaks_a_rule() -> None:
    contents = judged()
    for name in SECONDARY:
        found = row(contents, f"rule_breaks:{name}", "none")
        assert found.value == 0 and found.n and found.status == "ok"
    assert contents.gates_failed == ()


def test_no_policy_breaks_a_rule_on_recorded_people_at_any_threshold() -> None:
    """Dev and calibration people, at the threshold that sends whole slates."""
    real = pipeline.load_world(SETTINGS)
    for name in SECONDARY:
        everything = pipeline.run_policy(real, name, lam=1.0)
        assert everything.sent.any() and pipeline.breaks(real, everything) == []


def test_a_rule_break_is_harm_and_fails_the_build(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "breaks", lambda w, run, people=None: [object()])
    found = secondary.build(world(), None, world().ids("evaluate"), DRAWS)
    assert found.failed == [f"rule_breaks:{name}" for name in SECONDARY]
    assert {c.result for c in found.comparisons} == {"Secondary: harm found"}


def test_no_secondary_result_uses_a_verdict_word() -> None:
    found = [c for c in judged().comparisons if c.role == "secondary"]
    assert {(c.new, c.label_source) for c in found} == {
        *((name, "code") for name in SECONDARY),
        *((name, "full") for name in JUDGEABLE),
    }
    for one in found:
        assert one.result in LABELS and one.rule_fired is None and one.versions == []
        assert not any(word in json.dumps(one.row()) for word in VERDICTS)
    for contents in (judged(), code_only()):
        parts = secondary_parts(report.markdown(report.as_data(contents)))
        parts.append(page(contents).split("## 5.")[1].split("## Missed")[0])
        for text in parts:
            assert "Secondary: " in text and not any(word in text for word in VERDICTS)


def secondary_parts(markdown: str) -> list[str]:
    heads = tuple(f"{name} against" for name in SECONDARY)
    found = [part for part in markdown.split("\n## ") if part.startswith(heads)]
    assert len(found) >= 3
    return found


def page(contents: Contents) -> str:
    text = results.render(json.loads(json.dumps(report.as_data(contents))), None)
    assert text is not None
    return text


def test_the_primary_comparison_comes_first_and_keeps_its_verdict() -> None:
    [first] = [c for c in judged().comparisons if (c.role, c.label_source) == ("primary", "full")]
    assert first.new == "stretch-1y" and first.versions and first.result in VERDICTS
    assert judged().comparisons[0].role == "primary"


def test_the_labels_are_those_of_holm_over_all_three() -> None:
    """P-values from the bootstrap draws, then Holm by hand."""
    w, ids = world(), world().ids("evaluate")
    raw = {}
    for name in SECONDARY:
        [version] = compared(w, ids, "code", DRAWS, name).found.versions
        raw[name] = stats.secondary_p_values(w.rule, version.inputs())
    for place, which in enumerate(("harm", "within")):
        worst = 0.0
        for n, name in enumerate(sorted(SECONDARY, key=lambda n: raw[n][place])):
            worst = max(worst, min(1.0, (3 - n) * raw[name][place]))
            assert row(code_only(), f"{which}_p:{name}").value == pytest.approx(worst)
    for one in code_only().comparisons:
        if one.role == "secondary":
            harm = row(code_only(), f"harm_p:{one.new}").value
            within = row(code_only(), f"within_p:{one.new}").value
            assert harm is not None and within is not None
            said = "not enough evidence"
            if harm <= 0.05:
                said = "harm found"
            elif within <= 0.05:
                said = "within the margins"
            assert one.result == f"Secondary: {said}"


def test_the_capped_policy_is_scored_by_code_only() -> None:
    names = {r.id for r in judged().metrics if r.label_source == "full"}
    assert not any(name.endswith(f":{CAPPED}") for name in names)
    one, two = (
        [c for c in contents.comparisons if c.new == CAPPED] for contents in (judged(), code_only())
    )
    assert [c.label_source for c in one] == ["code"]
    assert (one[0].result, one[0].result_reason) == (two[0].result, two[0].result_reason)


def test_without_a_judge_the_judged_rows_say_so() -> None:
    for name in JUDGEABLE:
        found = row(code_only(), f"d_bad:{name}", "full")
        assert found.status == "not_run" and found.reason == "not yet run"
    weak = made.judge(specificity=40)
    contents = run.build(world(), "evaluate", corpus_kind="public", judge=weak, draws=DRAWS)
    assert row(contents, f"d_bad:{JUDGEABLE[0]}", "full").status == "withheld"
    invented = run.build(
        world(), "evaluate", corpus_kind="invented", judge=full_judge(), draws=DRAWS
    )
    assert "invented" in str(row(invented, f"d_bad:{JUDGEABLE[0]}", "full").reason)
    for one in (contents, invented):
        assert {c.label_source for c in one.comparisons if c.role == "secondary"} == {"code"}


def test_pairs_that_were_never_judged_give_no_evidence() -> None:
    contents = run.build(
        world(), "evaluate", corpus_kind="public", judge=full_judge(0.5), draws=DRAWS
    )
    [one] = [
        c for c in contents.comparisons if (c.new, c.label_source) == ("pay-unstated-holds", "full")
    ]
    assert one.label_coverage < 0.95
    assert one.result == "Secondary: not enough evidence" and "coverage" in str(one.result_reason)


def test_a_policy_that_changes_nothing_says_so() -> None:
    """With no threshold at all, nothing is sent under either policy."""
    contents = run.build(
        world(), "evaluate", corpus_kind="public", judge=made.judge(missing=0.9), draws=DRAWS
    )
    found = [c for c in contents.comparisons if (c.role, c.label_source) == ("secondary", "full")]
    assert len(found) == 2
    assert all(str(c.result_reason).startswith("no job changed; ") for c in found)


# --- the curve of panel caps ---


def test_the_cap_curve_by_hand() -> None:
    w, contents = world(), code_only()
    lam = pipeline.calibrate(w, OLD)
    who = set(w.scene.panel.indices(w.ids("evaluate")).tolist())
    good = w.labels["code"] == replay.GOOD

    def reached(cap: int | None) -> set[tuple[int, int]]:
        policy = secondary.capped(w.policy(OLD), cap)
        found = engine.run(w.scene, policy, w.model, lam, seed=DRAWS.seed)
        openings = found.slates.openings
        if cap is not None:
            for m in range(openings.shape[1]):
                assert np.bincount(openings[:, m][openings[:, m] >= 0]).max() <= cap
        return {
            (p, int(openings[p, m, s]))
            for p, m, s in np.argwhere(found.sent).tolist()
            if p in who and good[p, openings[p, m, s]]
        }

    free = reached(None)
    for cap in (None, 12, 6, 3):
        found = row(contents, f"exposure.good_sends_lost.cap_{cap or 'none'}")
        assert found.value == len(free) - len(reached(cap)) and found.n == len(free)
    assert row(contents, "exposure.good_sends_lost.cap_none").value == 0
    assert (row(contents, "exposure.good_sends_lost.cap_3").value or 0) > 0


def test_the_shipped_cap_is_a_point_of_the_curve() -> None:
    w = world()
    ours = secondary.capped(w.policy(OLD), 12)
    assert ours.exposure == w.policy(CAPPED).exposure and ours.checks == w.policy(CAPPED).checks
