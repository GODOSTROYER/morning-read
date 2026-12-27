"""Each first planted change does what its row in EVAL_PLAN 5.7 says, and nothing else."""

from __future__ import annotations

import ast
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from evals.faults import FIRST, HOOKS, Context, Planted, registry
from morning_read import engine, replay
from morning_read.checks import DEPENDS, FAIL, PASS, UNKNOWN
from morning_read.schemas import MergedField
from morning_read.world import Scene

from ._engine_world import (
    BASE,
    ROOT,
    build_corpus,
    field,
    made_up_labels,
    model,
    opening,
    panel,
    person_events,
    place,
    small_scene,
    years,
)

CHANGES = {change.id: change for change in registry() if not change.after_freeze}
MODEL = model()


def make(name: str, scene: Scene | None = None, seed: int = 1, **given: Any) -> engine.Transforms:
    return CHANGES[name].transforms(Context(scene or small_scene(), BASE, seed), **given)


def run(transforms: engine.Transforms = engine.PLAIN, lam: float = 0.4) -> engine.Run:
    return engine.run(small_scene(), BASE, MODEL, lam, seed=1, transforms=transforms)


def bad_table() -> np.ndarray:
    return made_up_labels(small_scene()) == 1


def test_the_first_nine_are_those_of_the_plan() -> None:
    """Names, kinds and hooks are read from the two tables."""
    plan = (ROOT / "docs" / "EVAL_PLAN.md").read_text("utf-8")
    part = plan[plan.index("### 5.7") : plan.index("**The freeze.**")]
    kind, wanted = "", {}
    for line in part.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if cells[0].startswith("Harm"):
            kind = "harmful" if cells[0] == "Harmful" else "harmless"
        elif cells[0].startswith("`"):
            wanted[cells[0].strip("`")] = (kind, cells[2].strip("`"))
    assert {c.id: (c.kind, c.hooks[0]) for c in CHANGES.values()} == wanted
    assert len(wanted) == 9
    # One needs a second hook, because a field cannot say "no tolerance".
    assert [c.id for c in CHANGES.values() if len(c.hooks) > 1] == ["invented-ceiling"]


def test_every_run_id_differs() -> None:
    made = [make(c.id, **({"bad": bad_table()} if c.uses_code_labels else {})) for c in CHANGES.values()]  # fmt: skip
    ids = {run(transforms).run_id("code") for transforms in [engine.PLAIN, *made]}
    assert len(ids) == len(CHANGES) + 1


# --- invented-ceiling ---


def test_only_an_open_ended_minimum_gets_a_ceiling() -> None:
    hook = make("invented-ceiling").fields
    assert hook is not None

    def after(value: Any) -> Any:
        fields = {"experience_years": field("sha256:" + "0" * 64, "experience_years", value)}
        return hook(fields)["experience_years"].row()["value"]

    assert after(years(7)) == years(7, 8)
    for same in (years(7, 9), years(None, 3)):
        assert after(same) == same
    both = {"alternatives": [*years(8)["alternatives"], *years(5, 9, "with a degree")["alternatives"]], "scope": "overall"}  # fmt: skip
    assert [a["max"] for a in after(both)["alternatives"]] == [9, 9]
    silent = {"experience_years": field("sha256:" + "0" * 64, "experience_years", None, "not_stated")}  # fmt: skip
    assert hook(silent) == silent and hook({}) == {}


def test_the_invented_ceiling_has_no_tolerance_and_a_real_one_keeps_its_own() -> None:
    asked = [years(5), years(5, 6), years(None, 6), years(5, None, "with a degree"), None]
    asked.append({"alternatives": years(5)["alternatives"], "scope": "skill"})
    have = [4.9, 5.0, 6.0, 6.1, 8.0, 8.1]
    corpus = build_corpus(
        [(opening(n, f"C{n}", "Engineer"), {"experience_years": a}) for n, a in enumerate(asked)]
    )
    people = {f"p{n:04d}": person_events(f"p{n:04d}", {"years_experience": y}) for n, y in enumerate(have, 1)}  # fmt: skip
    scene = Scene(corpus, panel(people))

    def codes(transforms: engine.Transforms) -> Any:
        return engine.run_slates(scene, BASE, MODEL, transforms).codes

    before, after = codes(engine.PLAIN), codes(make("invented-ceiling", scene))
    assert after["experience"][:, 0].tolist() == [FAIL, PASS, PASS, FAIL, FAIL, FAIL]
    assert before["experience"][:, 0].tolist() == [FAIL, PASS, PASS, PASS, PASS, PASS]
    assert after["experience"][:, 3].tolist() == [FAIL, UNKNOWN, UNKNOWN, FAIL, FAIL, FAIL]
    for column in (1, 2, 4, 5):  # stated ranges, a silent posting, a minimum for one skill
        assert np.array_equal(before["experience"][:, column], after["experience"][:, column])
    for name in set(before) - {"experience"}:
        assert np.array_equal(before[name], after[name])


def test_the_risk_score_sees_the_ceiling_itself() -> None:
    corpus = build_corpus([(opening(1, "C", "Engineer"), {"experience_years": years(5), "location": place()})])  # fmt: skip
    scene = Scene(corpus, panel({"p0001": person_events("p0001", {"years_experience": 6.0})}))
    slates = engine.run_slates(scene, BASE, MODEL, make("invented-ceiling", scene))
    assert slates.feature("exp_over_years")[0, 0, 0] == 0  # six years is within "5 to 6"


# --- the other field and check changes ---


def test_only_stated_hybrid_becomes_remote() -> None:
    hook = make("hybrid-as-remote").fields
    assert hook is not None
    for fields in small_scene().corpus.fields:
        after = hook(fields)
        for name, before in fields.items():
            if name == "work_mode" and before.value == "hybrid":
                assert after[name] == before.model_copy(update={"value": "remote"})
            else:
                assert after[name] is before
    unsure = {"work_mode": field("sha256:" + "0" * 64, "work_mode", "hybrid", "ambiguous")}
    assert hook(unsure) == unsure


ALL_CODES = np.array([[PASS, FAIL, UNKNOWN, DEPENDS]], dtype=np.int8)


@pytest.mark.parametrize(
    ("name", "check", "expected"),
    [
        ("unknown-is-anywhere", "location", [PASS, FAIL, PASS, DEPENDS]),
        ("pay-floor-ignored", "pay", [PASS, PASS, PASS, PASS]),
    ],
)
def test_a_check_change_touches_one_check(name: str, check: str, expected: list[int]) -> None:
    hook = make(name).checks
    assert hook is not None
    names = list(small_scene().check_codes(BASE))
    seen = engine.ChecksSeen({n: ALL_CODES.copy() for n in names}, ("p0001",), tuple("abcd"))
    after = hook(seen)
    assert after[check].tolist() == [expected]
    assert all(np.array_equal(after[n], ALL_CODES) for n in names if n != check)


# --- risk changes ---


def seen(risk: list[float], ages: list[float], person: list[int] | None = None) -> engine.RiskSeen:
    n = len(risk)
    people = np.array(person or [0] * n, dtype=np.int64)
    names = tuple(f"p{i:04d}" for i in range(1, 4))
    return engine.RiskSeen(
        1, np.array(risk), people, np.arange(n), names, tuple(f"o{i}" for i in range(n)),
        np.ones(n, dtype=np.bool_), np.array(ages, dtype=np.float64),
    )  # fmt: skip


def after(name: str, given: engine.RiskSeen, seed: int = 1) -> list[float]:
    hook = make(name, seed=seed).risk
    assert hook is not None
    return np.asarray(hook(given)).tolist()


def test_newest_wins_is_the_age_percentile_of_the_pool() -> None:
    assert after("newest-wins", seen([0.9, 0.1, 0.5, 0.2, 0.3], [0, 90, 7, 7, 30])) == [
        0, 1, 0.25, 0.25, 0.75,
    ]  # fmt: skip
    one = seen([0.4, 0.4], [3, 0])
    one.pool[1] = False  # the newer one is not live this morning
    assert after("newest-wins", one)[0] == 0


RISKS = st.lists(st.floats(0, 1), min_size=1, max_size=20)


@settings(max_examples=60, deadline=None)
@given(RISKS, st.integers(0, 5))
def test_jitter_is_small_and_seeded(risk: list[float], seed: int) -> None:
    given = seen(risk, [1.0] * len(risk))
    moved = np.array(after("risk-jitter", given, seed))
    assert (np.abs(moved - risk) <= 0.005 + 1e-12).all()
    assert after("risk-jitter", given, seed) == moved.tolist()
    assert after("risk-jitter", given, seed + 1) != moved.tolist()


def test_jitter_depends_on_the_pair_and_not_on_its_company() -> None:
    both, alone = seen([0.5, 0.5], [1, 1]), seen([0.5], [1])
    assert after("risk-jitter", both)[0] == after("risk-jitter", alone)[0]
    assert len(set(after("risk-jitter", both))) == 2


def test_near_ties_go_to_the_newer_job() -> None:
    # The first two are within 0.01 and swap. The third is 0.02 away and the fourth another person.
    given = seen([0.300, 0.305, 0.325, 0.301], [40, 2, 0, 0], [0, 0, 0, 1])
    assert after("near-tie-newer", given) == pytest.approx([0.305, 0.300, 0.325, 0.301], abs=1e-9)
    equal = after("near-tie-newer", seen([0.3, 0.3], [40, 2]))
    assert equal[1] < equal[0] < 0.3 + 1e-9
    assert after("near-tie-newer", seen([0.3, 0.3, 0.305], [5, 5, 5])) == [0.3, 0.3, 0.305]


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.floats(0, 0.1), st.integers(0, 5)), min_size=1, max_size=20))
def test_near_ties_move_no_risk_by_more_than_the_tie(jobs: list[tuple[float, int]]) -> None:
    risk, ages = [r for r, _ in jobs], [float(a) for _, a in jobs]
    new = after("near-tie-newer", seen(risk, ages))
    assert np.abs(np.array(new) - risk).max() <= 0.01 + 1e-9
    assert np.sort(new) == pytest.approx(np.sort(risk), abs=1e-9)


def test_the_oracle_drops_what_labels_call_bad_and_nothing_else() -> None:
    bad = bad_table()
    plain, oracle = run(), run(make("oracle-drop-bad", bad=bad))
    who, morning, slot = np.nonzero(oracle.sent)
    assert not bad[who, oracle.slates.openings[who, morning, slot]].any()
    who, morning, slot = np.nonzero(plain.sent)
    assert bad[who, plain.slates.openings[who, morning, slot]].any()
    hook = make("oracle-drop-bad", bad=~np.ones_like(bad)).risk
    given = seen([0.2, 0.7], [1, 1])
    assert hook is not None and hook(given).tolist() == [0.2, 0.7]


def test_the_oracle_can_never_be_a_policy() -> None:
    with pytest.raises(ValueError, match="needs code labels"):
        make("oracle-drop-bad")
    assert [c.id for c in CHANGES.values() if c.uses_code_labels] == ["oracle-drop-bad"]
    shipped = [path.read_text("utf-8") for path in (ROOT / "policies").iterdir()]
    assert not any("oracle" in text for text in shipped)


# --- the gate, and all of them ---


def test_gate_off_replaces_any_threshold_last() -> None:
    off = make("gate-off")
    for lam in (0.0, 0.4, None):
        result = engine.run(small_scene(), BASE, MODEL, lam, seed=1, transforms=off)
        assert result.lam == 1.0
        assert np.array_equal(result.sent, result.slates.openings >= 0)
    assert np.array_equal(run(off).slates.openings, run().slates.openings)
    labels = made_up_labels(small_scene())
    ids = small_scene().panel.person_ids
    found = replay.recalibrated(run().slates, run(off).slates, labels, calibrate=ids[:10], evaluate=ids[10:], seed=1, draws=50)  # fmt: skip
    assert found.new_lambda == 1.0


@pytest.mark.parametrize("change", CHANGES.values(), ids=list(CHANGES))
def test_a_change_leaves_the_stored_world_alone(change: Planted) -> None:
    """The reference checker reads the stored fields, so no change may touch them."""
    scene = small_scene()
    corpus_hash, panel_hash = scene.corpus.input_hash, scene.panel.input_hash
    before = {n: codes.copy() for n, codes in scene.check_codes(BASE).items()}
    given = {"bad": bad_table()} if change.uses_code_labels else {}
    run(make(change.id, **given))
    # Hashed again: the property itself is kept after its first use.
    assert replace(scene.corpus).input_hash == corpus_hash
    assert replace(scene.panel).input_hash == panel_hash
    assert all(np.array_equal(before[n], codes) for n, codes in scene.check_codes(BASE).items())


def test_no_change_reads_the_clock_or_unseeded_noise() -> None:
    for change in CHANGES.values():
        nodes = list(ast.walk(ast.parse(change.path.read_text("utf-8"))))
        names = {n.id for n in nodes if isinstance(n, ast.Name)}
        names |= {n.attr for n in nodes if isinstance(n, ast.Attribute)}
        assert not names & {"random", "time", "now", "today", "datetime", "urandom"}
        assert change.path.parent == FIRST and set(change.hooks) <= set(HOOKS)


@pytest.mark.parametrize("name", ["invented-ceiling", "hybrid-as-remote"])
def test_a_changed_field_is_still_a_valid_record(name: str) -> None:
    hook = make(name).fields
    assert hook is not None
    changed = 0
    for fields in small_scene().corpus.fields:
        for key, value in hook(fields).items():
            assert MergedField.model_validate(value.row()) == value
            changed += value is not fields[key]
    assert changed
