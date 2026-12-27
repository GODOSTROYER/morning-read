"""One policy over five mornings on invented people and openings (ARCHITECTURE section 7)."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from morning_read import checks, engine, gate, risk
from morning_read.engine import Transforms
from morning_read.exposure import CODE, STAGES, allocate
from morning_read.hashing import number
from morning_read.prefs.state import current_state, record
from morning_read.schemas import Policy
from morning_read.world import Scene, make_panel, panel_from_events

from ._engine_world import (
    BASE,
    CAPTURE,
    CITIES,
    DAYS,
    STRETCH,
    build_corpus,
    changed,
    event,
    made_up_labels,
    model,
    opening,
    panel,
    person_events,
    place,
    random_people,
    random_rows,
    small_corpus,
    small_scene,
    years,
)

MODEL = model()
CAPPED = changed(BASE, exposure__panel_cap_per_opening=2)
HOLDS = changed(BASE, checks__pay__on_unknown="hold")
SHORT_WINDOW = changed(BASE, exposure__repeat_days=1, slate_size=2)
POLICIES = [BASE, STRETCH, CAPPED, HOLDS, SHORT_WINDOW]


def decisions(run: engine.Run) -> dict[tuple[str, int, str], tuple[Any, ...]]:
    """Every opening of every morning, by name, so that runs with other row orders compare."""
    scene, stage = run.slates.scene, run.stage
    out: dict[tuple[str, int, str], tuple[Any, ...]] = {}
    for p, person_id in enumerate(scene.panel.person_ids):
        for m in range(len(scene.corpus.dates)):
            for o, opening_id in enumerate(scene.corpus.opening_ids):
                out[person_id, m, opening_id] = (STAGES[stage[p, m, o]],)
            for slot in range(3):
                o = int(run.slates.openings[p, m, slot])
                if o >= 0:
                    out[person_id, m, scene.corpus.opening_ids[o]] += (
                        slot, float(run.slates.risks[p, m, slot]), bool(run.sent[p, m, slot]),
                        int(run.shown[p, m, slot]),
                    )  # fmt: skip
    return out


@settings(max_examples=25, deadline=None)
@given(st.integers(0, 10_000), st.sampled_from(POLICIES), st.floats(0, 1))
def test_every_limit_holds_in_generated_weeks(seed: int, policy: Policy, lam: float) -> None:
    corpus = build_corpus(random_rows(seed, 40, companies=8))
    people = random_people(seed, 10)
    scene = Scene(corpus, panel_from_events(people, DAYS))
    run = engine.run(scene, policy, MODEL, lam, seed=1)
    slates = run.slates
    for m in range(5):
        slated = slates.openings[:, m][slates.openings[:, m] >= 0]
        cap = policy.exposure.panel_cap_per_opening
        if cap is not None and len(slated):
            assert np.bincount(slated).max() <= cap
        assert corpus.live[m][slated].all()
    for p, person_id in enumerate(scene.panel.person_ids):
        state = current_state(people[person_id], person_id, CAPTURE)
        seen: dict[int, int] = {}
        for m in range(5):
            row = [o for o in slates.openings[p, m].tolist() if o >= 0]
            assert len(row) <= policy.slate_size
            assert len({corpus.company_of[o] for o in row}) == len(row)
            for o in row:
                if o in seen:
                    assert corpus.days[m] - corpus.days[seen[o]] > policy.exposure.repeat_days
                seen[o] = m
                # The table the engine used agrees with one check at a time, and nothing with a
                # fail, a held unknown or an open change took a place.
                single = checks.evaluate(policy, corpus.postings[o], state, CITIES.resolve)
                for name, result in single.items():
                    assert result.result != "fail"
                    if getattr(policy.checks, name).on_unknown == "hold":
                        assert result.result == "pass"
        assert (run.ask_row[p] >= 0).sum() <= 5
    # unknown is never sent as if it had passed: what is stored says unknown
    assert (slates.stage[:, :, :] <= CODE["gate_hold"]).all()


@settings(max_examples=20, deadline=None)
@given(st.integers(0, 10_000), st.sampled_from(POLICIES), st.floats(0, 1), st.floats(0, 1))
def test_a_stricter_threshold_never_adds_a_send(
    seed: int, policy: Policy, a: float, b: float
) -> None:
    scene = Scene(small_corpus(), panel_from_events(random_people(seed, 6), DAYS))
    slates = engine.run_slates(scene, policy, MODEL)
    strict, loose = (engine.decide(slates, t, seed=1) for t in sorted((a, b)))
    assert not (strict.sent & ~loose.sent).any()
    none = engine.decide(slates, None, seed=1)
    assert not none.sent.any() and (none.ask_row < 0).all()


@settings(max_examples=15, deadline=None)
@given(
    st.integers(0, 10_000),
    st.sampled_from([BASE, STRETCH, CAPPED]),
    st.randoms(use_true_random=False),
)
def test_the_order_of_people_and_openings_changes_no_decision(
    seed: int, policy: Policy, draw: Any
) -> None:
    people, rows = random_people(seed, 9), random_rows(seed, 30)
    first = engine.run(Scene(build_corpus(rows), panel(people)), policy, MODEL, 0.4, seed=1)
    names = list(people)
    draw.shuffle(names)
    draw.shuffle(rows)
    moved = Scene(build_corpus(rows), panel({name: people[name] for name in names}))
    assert decisions(engine.run(moved, policy, MODEL, 0.4, seed=1)) == decisions(first)


def test_without_a_cap_a_person_is_decided_the_same_alone() -> None:
    people = random_people(3, 8)
    whole = decisions(engine.run(Scene(small_corpus(), panel(people)), BASE, MODEL, 0.4, seed=1))
    for name, events in people.items():
        alone = engine.run(Scene(small_corpus(), panel({name: events})), BASE, MODEL, 0.4, seed=1)
        assert decisions(alone) == {k: v for k, v in whole.items() if k[0] == name}


def test_every_opening_ends_in_one_stage_and_the_week_keeps_the_furthest() -> None:
    run = engine.run(small_scene(), BASE, MODEL, 0.35, seed=1)
    corpus = run.slates.scene.corpus
    assert ((run.stage == CODE["not_live"]) == ~corpus.live[None]).all()
    assert {STAGES[code] for code in np.unique(run.stage)} >= {
        "check_fail", "repeat", "gate_hold", "sent", "below_slate", "unknown_hold", "company_limit"
    }  # fmt: skip
    assert ((run.week_stage == CODE["sent"]) == (run.first_sent >= 0)).all()
    assert (run.stage == CODE["sent"]).sum() == run.sent.sum() > 0
    good = made_up_labels(run.slates.scene) == 0
    lost = np.bincount(run.week_stage[good & (run.first_sent < 0)], minlength=len(STAGES))
    assert lost.sum() == (good & (run.first_sent < 0)).sum() and lost[CODE["sent"]] == 0


# --- One person, small worlds ------------------------------------------------------------------

ME = {
    "years_experience": 3.0, "skills": ["python", "sql"], "home_city": "Pune",
    "work_modes_ok": ["remote", "hybrid"], "role_families": ["software"],
}  # fmt: skip
JOB: dict[str, Any] = {
    "location": place("Pune"), "work_mode": "hybrid", "experience_years": years(2),
    "role_family": "software", "skills": ["python", "sql"],
}  # fmt: skip


def week(
    rows: list[Any], events: Any, policy: Policy = BASE, lam: float | None = 1.0, **kw: Any
) -> engine.Run:
    scene = Scene(build_corpus(rows), panel({"p0001": events}))
    return engine.run(scene, policy, MODEL, lam, seed=1, **kw)


def stages(run: engine.Run, number: int) -> list[str]:
    return [STAGES[code] for code in run.stage[0, :, number].tolist()]


def test_a_held_place_is_not_filled_again_and_counts_as_a_repeat() -> None:
    rows = [(opening(n, f"C{n}", "Engineer"), JOB) for n in range(4)]
    run = week(rows, person_events("p0001", ME), lam=0.0)
    assert run.sent.sum() == 0
    assert [stages(run, n)[0] for n in range(4)].count("gate_hold") == 3
    assert [stages(run, n)[1] for n in range(4)].count("repeat") == 3
    assert (run.slates.openings[0, 1] >= 0).sum() == 1


def test_a_change_of_preferences_brings_a_slated_job_back() -> None:
    rows = [(opening(0, "C", "Engineer"), JOB)]
    events = (*person_events("p0001", ME), event("p0001", 50, "pay_floor_lpa", 1.0, at=DAYS[2]))
    assert stages(week(rows, events), 0) == ["sent", "repeat", "sent", "repeat", "repeat"]


def test_flagged_unknowns_are_sent_and_held_ones_set_aside() -> None:
    no_mode = (opening(0, "C", "Engineer"), JOB | {"work_mode": None})
    no_place = (opening(1, "D", "Engineer"), JOB | {"location": None})
    run = week([no_mode, no_place], person_events("p0001", ME))
    assert stages(run, 0)[0] == "sent" and set(stages(run, 1)) == {"unknown_hold"}
    asked = run.slates.mornings[0].opening[run.ask_row[0, 0]]
    assert asked == 1  # the one unknown that an answer would settle
    assert (run.ask_row[0, 1:] == -1).all()  # not asked again within 7 days


def test_a_question_needs_exactly_one_unknown_and_a_risk_that_then_passes() -> None:
    rows = [
        (opening(0, "C", "Engineer"), JOB | {"location": None, "work_mode": None}),
        (opening(1, "D", "Engineer"), JOB | {"location": None, "skills": ["excel"]}),
    ]
    assert (week(rows[:1], person_events("p0001", ME)).ask_row == -1).all()
    low = week(rows[1:], person_events("p0001", ME), lam=0.05)
    assert (low.ask_row == -1).all()
    gated = [(opening(2, "E", "Engineer"), JOB | {"work_mode": None})]
    slates = week(gated, person_events("p0001", ME)).slates
    rows_1 = slates.mornings[0]
    between = float(rows_1.risk[0] + rows_1.if_answered[0]) / 2
    assert rows_1.if_answered[0] < between < rows_1.risk[0]
    assert stages(engine.decide(slates, between, seed=1), 0)[0] == "gate_ask"


def test_an_answer_that_changes_a_preference_brings_the_asked_job_back_next_morning() -> None:
    rows = [(opening(0, "C", "Engineer"), JOB | {"pay": None})]
    before = person_events("p0001", ME | {"pay_floor_lpa": 10.0})
    first = week(rows, before).slates.mornings[0]
    between = float(first.risk[0] + first.if_answered[0]) / 2
    silent = week(rows, before, lam=between)
    assert stages(silent, 0) == ["gate_ask", *["repeat"] * 4]
    check = checks.CHECKS[silent.slates.mornings[0].lone[silent.ask_row[0, 0]]]
    assert check == "pay"

    # "Pay does not matter": the preferences differ, so the job is new again and now goes out.
    answer = event("p0001", 1, "pay_floor_lpa", None, op="remove", at=DAYS[1])
    events, outcome = record(before, [answer], "p0001", DAYS[1])
    assert outcome == "apply"
    assert stages(week(rows, events, lam=between), 0) == ["gate_ask", "sent", *["repeat"] * 3]


def test_an_answer_that_leaves_the_preferences_as_they_were_does_not() -> None:
    rows = [(opening(0, "C", "Engineer"), JOB | {"pay": None})]
    before = person_events("p0001", ME | {"pay_floor_lpa": 10.0})
    first = week(rows, before).slates.mornings[0]
    between = float(first.risk[0] + first.if_answered[0]) / 2
    same = event("p0001", 1, "pay_floor_lpa", 10.0, at=DAYS[1])
    events, _ = record(before, [same], "p0001", DAYS[1])
    assert len(events) == len(before) + 1
    assert stages(week(rows, events, lam=between), 0) == ["gate_ask", *["repeat"] * 4]


def test_while_a_change_is_pending_only_jobs_good_both_ways_are_sent() -> None:
    towns = [("Pune", "hybrid"), ("Jaipur", "hybrid"), ("Kochi", "remote")]
    rows = [
        (opening(n, f"C{n}", "Engineer"), JOB | {"location": place(town), "work_mode": mode})
        for n, (town, mode) in enumerate(towns)
    ]
    events = (
        *person_events("p0001", ME),
        event("p0001", 50, "home_city", "Jaipur", status="pending"),
    )
    run = week(rows, events)
    assert [stages(run, n)[0] for n in range(3)] == ["unknown_hold", "unknown_hold", "sent"]
    scene = run.slates.scene
    assert engine.answer_changes_list(run, "p0001", 1)
    assert not engine.answer_changes_list(engine.decide(run.slates, None, seed=1), "p0001", 1)
    remote_only = Scene(build_corpus(rows[2:]), scene.panel)
    fits_anyway = engine.run(remote_only, BASE, MODEL, 1.0, seed=1)
    assert not engine.answer_changes_list(fits_anyway, "p0001", 1)


@settings(max_examples=20, deadline=None)
@given(st.integers(0, 10_000))
def test_nothing_sent_fails_under_any_reading(seed: int) -> None:
    people = random_people(seed, 6)
    people = {
        name: (*events, event(name, 91, "work_modes_ok", ["remote"], status="pending"))
        for name, events in people.items()
    }
    run = engine.run(Scene(small_corpus(), panel(people)), STRETCH, MODEL, 1.0, seed=1)
    corpus = run.slates.scene.corpus
    for p, o in np.argwhere(run.first_sent >= 0).tolist():
        view = run.slates.scene.panel.views[p]
        assert len(view.readings) >= 2
        for state in view.readings:
            single = checks.evaluate(STRETCH, corpus.postings[o], state, CITIES.resolve)
            assert all(result.result != "fail" for result in single.values())


# --- Transforms --------------------------------------------------------------------------------


def test_the_hooks_run_in_order_and_the_threshold_comes_last() -> None:
    calls = []

    def fields(given: Any) -> Any:
        calls.append("fields")
        return given

    def see(seen: engine.ChecksSeen) -> Any:
        calls.append("checks")
        seen.codes["pay"][:] = checks.PASS
        return seen.codes

    def risk_hook(seen: engine.RiskSeen) -> Any:
        calls.append("risk")
        assert seen.pool[seen.opening].all() and len(seen.ages) == len(seen.opening_ids)
        return np.full(len(seen.risk), 2.0)  # clipped to 1

    def lam(chosen: float | None) -> float:
        calls.append("lambda")
        assert chosen is None
        return 1.0

    all_four = Transforms("all", fields, see, risk_hook, lam)
    scene = small_scene()
    run = engine.run(scene, BASE, MODEL, None, seed=1, transforms=all_four)
    assert list(dict.fromkeys(calls)) == ["fields", "checks", "risk", "lambda"]
    assert np.nanmin(run.slates.risks) == 1.0 and run.lam == 1.0
    assert run.sent.sum() == (run.slates.openings >= 0).sum()
    plain = engine.run(scene, BASE, MODEL, 0.4, seed=1)
    assert plain.input_hash != run.input_hash and plain.run_id("code") != run.run_id("code")
    same = engine.run(small_scene(), BASE, MODEL, 0.4, seed=1)
    assert decisions(same) == decisions(plain)  # the hooks left nothing behind


def test_a_fields_hook_changes_checks_and_features() -> None:
    def ceiling(fields: Any) -> Any:
        found = fields.get("experience_years")
        if found is None or found.value is None:
            return fields
        alternatives = [
            a.model_copy(update={"max": a.min + 1}) if a.min is not None and a.max is None else a
            for a in found.value.alternatives
        ]
        value = found.value.model_copy(update={"alternatives": alternatives})
        return fields | {"experience_years": found.model_copy(update={"value": value})}

    rows = [(opening(0, "C", "Engineer"), JOB)]
    me = person_events("p0001", ME | {"years_experience": 9.0})
    assert stages(week(rows, me), 0)[0] == "sent"
    assert set(stages(week(rows, me, transforms=Transforms("c", fields=ceiling)), 0)) == {
        "check_fail"
    }


def test_hooks_for_one_pair_match_the_array_form() -> None:
    def anywhere(results: Any, person_id: str, opening_id: str) -> Any:
        unknown = results["location"] == "unknown"
        return results | ({"location": "pass"} if unknown else {})

    def anywhere_all(seen: engine.ChecksSeen) -> Any:
        location = seen.codes["location"]
        location[location == checks.UNKNOWN] = checks.PASS
        return seen.codes

    halves = engine.each_risk(lambda value, person, opening, pool: value / 2)
    scene = Scene(
        small_corpus(), panel({k: v for k, v in random_people(2, 6).items() if len(v) < 90})
    )
    one = Transforms("x", checks=engine.each_check(anywhere), risk=halves)
    two = Transforms("x", checks=anywhere_all, risk=lambda seen: seen.risk / 2)
    runs = [engine.run(scene, BASE, MODEL, 0.2, seed=1, transforms=t) for t in (one, two)]
    assert decisions(runs[0]) == decisions(runs[1])
    assert decisions(runs[0]) != decisions(engine.run(scene, BASE, MODEL, 0.2, seed=1))


def test_a_broken_hook_is_an_error() -> None:
    with pytest.raises(ValueError, match="risk hook"):
        engine.run_slates(small_scene(), BASE, MODEL, Transforms("x", risk=lambda s: s.risk[:1]))
    with pytest.raises(ValueError, match="asks for"):
        engine.run_slates(small_scene(), BASE, risk.RiskModel("risk@2", 0, (), (), ()))


# --- Features, training rows and speed ---------------------------------------------------------


def test_the_features_of_one_job() -> None:
    rows = [
        (opening(0, "C", "Backend Engineer", DAYS[0]), JOB | {"experience_years": years(3.5, 4), "pay": None}),
        (opening(1, "D", "Chef", "2020-01-01"), JOB | {"experience_years": years(None, 1), "skills": None}),
        (opening(2, "E", "Backend Engineer"), JOB | {"skills": ["python", "excel"], "work_mode": None}),
    ]  # fmt: skip
    me = person_events("p0001", ME | {"pay_floor_lpa": 5.0, "role_families": ["software", "gtm"]})
    policy = changed(STRETCH, checks__experience__over_tolerance_years=9.0)
    slates = week(rows, me, policy).slates
    at = {o: slot for slot, o in enumerate(slates.openings[0, 0].tolist())}

    def feature(name: str) -> list[float]:
        found = slates.feature(name)[0, 0]
        return [float(found[at[n]]) for n in range(3)]

    assert feature("exp_shortfall_years") == [0.5, 0, 0]
    assert feature("exp_over_years") == [0, 2, 0]
    assert feature("skill_overlap") == [1, 0.5, 0.5]
    assert feature("posting_age_days") == [0, 90, 20]
    assert feature("unknown_pay") == [1, 1, 1] and feature("unknown_work_mode") == [0, 0, 1]
    assert feature("n_unknown") == [1, 1, 2]
    assert feature("family_is_first_choice") == [1, 1, 1]
    bm25 = feature("bm25_percentile")
    assert bm25[0] == pytest.approx(5 / 6) and bm25[1] < bm25[2] < bm25[0]


def test_the_first_choice_is_the_one_named_first() -> None:
    me = person_events("p0001", ME | {"role_families": ["software", "data_ml"]})
    rows = [
        (opening(0, "C", "Engineer"), JOB),
        (opening(1, "D", "Scientist"), JOB | {"role_family": "data_ml"}),
    ]
    slates = week(rows, me).slates
    found = dict(
        zip(
            slates.openings[0, 0].tolist(),
            slates.feature("family_is_first_choice")[0, 0],
            strict=True,
        )
    )
    assert (found[0], found[1]) == (1, 0)


def test_training_rows_hold_shortfall_cases_and_serve_every_policy() -> None:
    scene = Scene(small_corpus(1, 120), panel(random_people(1, 20)))
    dev = scene.panel.person_ids[:12]
    rows = engine.training_set(scene, BASE, dev, seed=1, cap=15)
    assert set(rows.person_ids) <= set(dev)
    counts = {name: rows.person_ids.count(name) for name in dev}
    assert max(counts.values()) == 15 and len(
        set(zip(rows.person_ids, rows.opening_ids, strict=True))
    ) == len(rows.person_ids)
    short = rows.features[:, risk.FEATURES.index("exp_shortfall_years")]
    assert ((short > 0) & (short <= 1)).any() and short.max() <= 1 + 1e-9
    assert (rows.features[:, risk.FEATURES.index("exp_over_years")] > 2).any()
    other = engine.training_set(scene, STRETCH, reversed(dev), seed=1, cap=15)
    assert np.array_equal(rows.features, other.features) and rows.opening_ids == other.opening_ids
    labels = np.random.default_rng(1).random(len(short)) < 0.2 + 0.6 * short
    fitted = risk.fit(rows.features, labels)
    assert engine.run_slates(scene, BASE, fitted).risks.shape == (20, 5, 3)


def test_calibration_uses_the_slate_arrays_directly() -> None:
    scene = small_scene()
    slates = engine.run_slates(scene, BASE, MODEL)
    bad = made_up_labels(scene)
    who = np.arange(8)
    lam = gate.choose_lambda(slates.risks[who], slates.lookup(bad)[who].astype(bool), 0.30)
    index = gate.choose_index(engine.losses(slates, bad, who), 0.30)
    assert lam == (None if index is None else gate.GRID[index])


def test_withholding_at_random_only_removes_sends() -> None:
    policy = changed(BASE, explore__withhold_epsilon=0.4)
    plain = engine.run(small_scene(), BASE, MODEL, 0.6, seed=1)
    some = engine.run(small_scene(), policy, MODEL, 0.6, seed=1)
    assert (some.sent | some.withheld == plain.sent).all() and not (some.sent & some.withheld).any()
    assert 0.2 < some.withheld.sum() / plain.sent.sum() < 0.6


@pytest.mark.slow
def test_a_wide_panel_takes_seconds() -> None:
    corpus = build_corpus(random_rows(9, 700, companies=48))
    people = panel(random_people(9, 2000, prefix="w"))
    start = time.process_time()
    scene = Scene(corpus, people)
    engine.run(scene, BASE, MODEL, 0.4, seed=1)
    first = time.process_time() - start
    engine.run(scene, STRETCH, MODEL, 0.4, seed=1)
    second = time.process_time() - start - first
    print(f"2,000 people: first run {first:.1f} s, next {second:.1f} s")
    assert first < 30 and second < 15


# --- An unconfirmed change (ARCHITECTURE section 9) --------------------------------------------

SILENT = JOB | {"pay": None, "employment_type": None}


def with_floor(floor: float = 20.0) -> Any:
    known = person_events("p0001", ME | {"employment_types_ok": ["full_time"]})
    return (*known, event("p0001", 50, "pay_floor_lpa", floor, status="pending"))


def test_a_change_that_only_makes_a_check_unknown_does_not_hold_a_job() -> None:
    rows = [(opening(0, "C", "Engineer"), SILENT)]
    run = week(rows, with_floor())
    assert stages(run, 0) == ["sent", *["repeat"] * 4]
    assert run.slates.feature("n_unknown")[0, 0, 0] == 2
    assert run.slates.feature("unknown_pay")[0, 0, 0] == 1
    [row] = engine.ledger(run, "code", lambda e: None).events
    assert row.checks["pay"].result == "unknown"
    careful = changed(BASE, checks__pay__on_unknown="hold")
    assert set(stages(week(rows, with_floor(), careful), 0)) == {"unknown_hold"}


def test_a_change_that_would_rule_a_job_out_holds_it_and_is_asked_about() -> None:
    low = {"min": 10e5, "max": 12e5, "currency": "INR", "period": "year"}
    rows = [(opening(0, "C", "Engineer"), JOB | {"pay": low, "employment_type": "full_time"})]
    run = week(rows, with_floor())
    assert set(stages(run, 0)) == {"unknown_hold"}
    assert run.ask_row[0, 0] >= 0 and engine.answer_changes_list(run, "p0001", 1)


def test_each_reading_is_compared_with_the_list_of_today() -> None:
    """If the change is refused the job goes out; as things stand, at this threshold, it waits."""
    rows = [(opening(0, "C", "Engineer"), JOB | {"pay": None, "employment_type": "full_time"})]
    settled = week(rows, person_events("p0001", ME)).slates.mornings[0].risk[0]
    waiting = week(rows, with_floor()).slates.mornings[0].risk[0]
    assert settled < waiting
    held = week(rows, with_floor(), lam=float(settled + waiting) / 2)
    assert not held.sent.any()
    assert engine.answer_changes_list(held, "p0001", 1)
    assert not engine.answer_changes_list(week(rows, with_floor()), "p0001", 1)


def test_no_question_about_a_change_when_the_list_stays_the_same() -> None:
    """The waiting job would come fourth, so no answer puts it on today's list."""
    full = {"employment_type": "full_time"}
    better = [(opening(n, f"C{n}", "Engineer"), JOB | full) for n in range(3)]
    worse = JOB | full | {"location": place("Jaipur"), "skills": ["excel"]}
    move = event("p0001", 50, "cities_ok", ["Jaipur"], op="add", status="pending")
    rows = [*better, (opening(3, "C3", "Clerk"), worse)]
    run = week(rows, (*person_events("p0001", ME), move))
    assert stages(run, 3)[0] == "unknown_hold" and run.sent[0, 0].sum() == 3
    assert not engine.answer_changes_list(run, "p0001", 1) and run.ask_row[0, 0] == -1
    # On Tuesday the three are repeats, and the answer would bring the job in.
    assert engine.answer_changes_list(run, "p0001", 2) and run.ask_row[0, 1] >= 0


PENDING = st.sampled_from(
    [
        ("pay_floor_lpa", 20.0), ("work_modes_ok", ["remote"]), ("home_city", "Mumbai"),
        ("role_families", ["product"]), ("employment_types_ok", ["contract"]),
        ("excluded_companies", ["Company 1"]), ("relocation", True), ("years_experience", 2.0),
    ]
)  # fmt: skip


@settings(max_examples=30, deadline=None)
@given(st.integers(0, 10_000), PENDING, st.sampled_from([BASE, STRETCH, HOLDS]), st.floats(0.2, 1))
def test_a_job_is_held_for_a_change_exactly_when_one_reading_would_not_allow_it(
    seed: int, change: tuple[str, Any], policy: Policy, lam: float
) -> None:
    people = {
        name: (*events, event(name, 91, change[0], change[1], status="pending"))
        for name, events in random_people(seed, 5).items()
    }
    scene = Scene(small_corpus(), panel(people))
    run = engine.run(scene, policy, MODEL, lam, seed=1)
    pairs = run.slates.pairs
    where = zip(pairs.view.tolist(), pairs.opening.tolist(), strict=True)
    held = dict(zip(where, pairs.held.tolist(), strict=True))

    def allows(name: Any, result: str) -> bool:
        flagged = getattr(policy.checks, name).on_unknown == "flag"
        return result == "pass" or (result == "unknown" and flagged)

    for v, view in enumerate(scene.panel.views):
        for o, posting in enumerate(scene.corpus.postings):
            ways = [checks.evaluate(policy, posting, s, CITIES.resolve) for s in view.readings]
            allowed = all(allows(n, r.result) for way in ways for n, r in way.items())
            assert allowed == (held.get((v, o)) is False)
    for p, m in np.argwhere(run.ask_row >= 0).tolist():
        rows, asked = run.slates.mornings[m], run.ask_row[p, m]
        table = run.slates.codes[checks.CHECKS[rows.lone[asked]]]
        if table[pairs.view[rows.pair[asked]], rows.opening[asked]] == checks.DEPENDS:
            assert engine.answer_changes_list(run, scene.panel.person_ids[p], m + 1)


# --- Ties, search ranks, exposure counts and training rows -------------------------------------


def test_equal_risks_are_ordered_by_the_seeded_hash() -> None:
    flat = model(**dict.fromkeys(risk.FEATURES, 0.0))
    rows = [(opening(n, f"C{n}", "Engineer"), JOB) for n in range(12)]
    seen = set()
    for seed in (1, 2, 3):
        scene = Scene(build_corpus(rows), panel({"p0001": person_events("p0001", ME)}))
        slates = engine.run_slates(scene, changed(BASE, tie_seed=seed), flat)
        keys = [number(seed, "p0001", opening_id) for opening_id in scene.corpus.opening_ids]
        best = np.argsort(np.array(keys, dtype=np.uint64))[:3].tolist()
        assert slates.openings[0, 0].tolist() == best
        seen.add(tuple(best))
    assert len(seen) == 3


def test_an_answered_question_clears_the_flag_of_its_check() -> None:
    gated = [(opening(0, "E", "Engineer"), JOB | {"work_mode": None})]
    known = [(opening(0, "E", "Engineer"), JOB)]
    flagged = model(unknown_work_mode=2.0, n_unknown=0.0)
    me = panel({"p0001": person_events("p0001", ME)})
    asked, answered = (
        engine.run_slates(Scene(build_corpus(rows), me), BASE, flagged).mornings[0]
        for rows in (gated, known)
    )
    assert asked.if_answered[0] == answered.risk[0] < asked.risk[0]


def test_search_ranks_are_taken_within_the_pool_of_the_morning() -> None:
    scene = Scene(build_corpus(random_rows(4, 80)), panel(random_people(4, 3)))
    live = scene.corpus.live
    assert live[0].sum() < live[4].sum()
    for m in (0, 4):
        pool = np.flatnonzero(live[m])
        for view in range(len(scene.panel.views)):
            scores = scene._bm25[view, pool]
            expected = [((scores < s).sum() + (scores <= s).sum()) / 2 / len(pool) for s in scores]
            found = scene.bm25_percentile(m, np.full(len(pool), view), pool)
            assert found == pytest.approx(expected)


def test_earlier_slates_of_the_same_job_are_counted() -> None:
    rows = [(opening(0, "C", "Engineer"), JOB)]
    run = week(rows, person_events("p0001", ME), SHORT_WINDOW)
    assert stages(run, 0) == ["sent", "repeat", "sent", "repeat", "sent"]
    events = engine.ledger(run, "code", lambda e: None).events
    assert [e.slates_14d for e in events] == [0, 1, 2]


def test_training_rows_are_drawn_by_the_seed() -> None:
    scene = Scene(small_corpus(1, 120), panel(random_people(1, 20)))
    people = scene.panel.person_ids
    every = engine.training_set(scene, BASE, people, seed=1, cap=1000)
    drawn = {}
    for seed in (1, 2):
        rows = engine.training_set(scene, BASE, people, seed=seed, cap=5)
        drawn[seed] = set(zip(rows.person_ids, rows.opening_ids, strict=True))
        expected = set()
        for person_id in people:
            pairs = zip(every.person_ids, every.opening_ids, strict=True)
            mine = {number("train", seed, p, o): o for p, o in pairs if p == person_id}
            expected |= {(person_id, mine[key]) for key in sorted(mine)[:5]}
        assert drawn[seed] == expected
    assert drawn[1] != drawn[2]


# --- Which question, and when it may come back (SPEC section 4) --------------------------------

PENDING_PAY = {"min": 10e5, "max": 12e5, "currency": "INR", "period": "year"}


def test_several_jobs_waiting_for_one_change_make_one_question_a_week() -> None:
    """A new job every day waits for the same answer. The person is asked on Monday only."""
    job = JOB | {"pay": PENDING_PAY, "employment_type": "full_time"}
    rows = [(opening(n, f"C{n}", "Engineer", DAYS[n]), job) for n in range(5)]
    run = week(rows, with_floor())
    assert all(engine.answer_changes_list(run, "p0001", m) for m in range(1, 6))
    assert (run.ask_row[0] >= 0).tolist() == [True, False, False, False, False]
    asked = [run.change_question("p0001", m) for m in range(1, 6)]
    assert asked[1:] == [None] * 4
    assert asked[0] is not None and asked[0].event_id == "p0001-e050"


def test_a_second_change_is_another_question() -> None:
    job = JOB | {"pay": PENDING_PAY, "employment_type": "full_time"}
    other = JOB | {"pay": None, "location": place("Jaipur"), "employment_type": "full_time"}
    rows = [
        (opening(0, "C0", "Engineer", DAYS[0]), job), (opening(1, "C1", "Engineer", DAYS[1]), job),
        (opening(2, "C2", "Engineer", DAYS[1]), other),
        (opening(3, "C3", "Engineer", DAYS[2]), other),
    ]  # fmt: skip
    move = event("p0001", 51, "cities_ok", ["Jaipur"], op="add", status="pending")
    run = week(rows, (*with_floor(), move))
    asked = [run.change_question("p0001", m) for m in range(1, 6)]
    assert [e and e.event_id for e in asked] == ["p0001-e050", "p0001-e051", None, None, None]


def test_a_change_no_single_job_can_be_asked_about_is_still_asked_once() -> None:
    """The jobs have a second unknown, so none is an ASK, but the answer changes the list."""
    job = JOB | {"pay": PENDING_PAY, "employment_type": None}
    rows = [(opening(n, f"C{n}", "Engineer", DAYS[n]), job) for n in range(5)]
    run = week(rows, with_floor())
    assert (run.ask_row == -1).all()
    asked = [run.change_question("p0001", m) for m in range(1, 6)]
    assert [e is not None for e in asked] == [True, False, False, False, False]


def test_the_same_maybe_said_again_is_not_a_new_question() -> None:
    job = JOB | {"pay": PENDING_PAY, "employment_type": "full_time"}
    rows = [(opening(n, f"C{n}", "Engineer", DAYS[n]), job) for n in range(5)]
    known = person_events("p0001", ME | {"employment_types_ok": ["full_time"]})
    maybe = event("p0001", 1, "pay_floor_lpa", 20.0, status="pending")
    once, _ = record(known, [maybe], "p0001", DAYS[0])
    again = event("p0001", 1, "pay_floor_lpa", 20.0, status="pending", at=DAYS[2])
    twice, _ = record(once, [again], "p0001", DAYS[2])
    assert twice[-1].event_id != once[-1].event_id
    other = event("p0001", 1, "pay_floor_lpa", 25.0, status="pending")
    assert engine.change_key("p0001", twice[-1]) == engine.change_key("p0001", once[-1])
    assert engine.change_key("p0001", other) != engine.change_key("p0001", once[-1])
    # The panel sees the first saying until Tuesday and the second from Wednesday.
    views = [panel_from_events({"p0001": e}, DAYS) for e in (once, twice)]
    mixed = make_panel(
        {"p0001": [views[m >= 2].views[int(views[m >= 2].view_of[0, m])] for m in range(5)]}
    )
    run = engine.run(Scene(build_corpus(rows), mixed), BASE, MODEL, 1.0, seed=1)
    asked = [run.change_question("p0001", m) for m in range(1, 6)]
    assert [e is not None for e in asked] == [True, False, False, False, False]


def test_a_question_about_a_job_may_be_asked_again_of_another_job() -> None:
    """Two jobs with no city. The lower risk is asked about first, the other on the next day."""
    rows = [
        (opening(0, "C0", "Clerk"), JOB | {"location": None, "skills": ["python", "excel"]}),
        (opening(1, "C1", "Engineer"), JOB | {"location": None}),
    ]
    run = week(rows, person_events("p0001", ME))
    risks = {
        int(m.opening[k]): float(m.if_answered[k])
        for m in run.slates.mornings[:1]
        for k in range(2)
    }
    assert risks[1] < risks[0]
    asked = [
        int(rows_.opening[row]) if row >= 0 else None
        for rows_, row in zip(run.slates.mornings, run.ask_row[0].tolist(), strict=True)
    ]
    assert asked == [1, 0, None, None, None]
    assert all(run.change_question("p0001", m) is None for m in range(1, 6))


def test_only_a_change_that_alters_the_list_is_asked_about() -> None:
    """Two changes wait. The older one touches no job, so the newer one is the question."""
    job = JOB | {"pay": PENDING_PAY, "employment_type": None}
    rows = [(opening(n, f"C{n}", "Engineer", DAYS[n]), job) for n in range(3)]
    idle = event("p0001", 49, "cities_ok", ["Jaipur"], op="add", status="pending")
    run = week(rows, (*with_floor()[:-1], idle, with_floor()[-1]))
    assert (run.ask_row == -1).all()
    asked = [run.change_question("p0001", m) for m in range(1, 6)]
    assert [e and e.event_id for e in asked] == ["p0001-e050", None, None, None, None]


def full_morning(better: int, **exposure: Any) -> engine.Run:
    """`better` good jobs, and one that waits for its city and ranks after them."""
    rows = [(opening(n, f"C{n}", "Engineer"), JOB) for n in range(better)]
    rows.append((opening(9, "C9", "Clerk"), JOB | {"location": None, "skills": ["excel"]}))
    policy = changed(BASE, **exposure) if exposure else BASE
    return week(rows, person_events("p0001", ME), policy)


@pytest.mark.parametrize("cap", [None, 3])
def test_no_question_about_a_job_that_would_find_no_free_place(cap: int | None) -> None:
    """SPEC section 4: a "pass" would make it a SEND. Three better jobs fill the first morning.
    On the second they are repeats, and the places are free."""
    settings = {} if cap is None else {"exposure__panel_cap_per_opening": cap}
    full = full_morning(3, **settings)
    assert full.sent[0, 0].sum() == 3
    assert (full.ask_row[0] >= 0).tolist() == [False, True, False, False, False]
    free = full_morning(2, **settings)
    assert free.sent[0, 0].sum() == 2 and free.ask_row[0, 0] >= 0


def test_a_better_job_from_the_same_company_leaves_no_place_either() -> None:
    rows = [
        (opening(0, "Acme", "Engineer"), JOB),
        (opening(1, "Acme", "Clerk"), JOB | {"location": None, "skills": ["excel"]}),
    ]
    run = week(rows, person_events("p0001", ME))
    assert run.sent[0, 0].sum() == 1
    assert (run.ask_row[0] >= 0).tolist() == [False, True, False, False, False]


def test_a_checks_hook_always_gets_the_people_of_the_run() -> None:
    """Also when the engine works out what a morning would be if a change were settled."""
    job = JOB | {"pay": PENDING_PAY, "employment_type": "full_time"}
    people = {"p0001": with_floor(), "p0002": person_events("p0002", ME)}
    scene = Scene(build_corpus([(opening(0, "C", "Engineer"), job)]), panel(people))
    seen: list[tuple[Any, Any]] = []

    def plain(given: engine.ChecksSeen) -> Any:
        seen.append((given.person_ids, given.codes["pay"].shape))
        return given.codes

    def no_floor(given: engine.ChecksSeen) -> Any:
        return {**given.codes, "pay": np.zeros_like(given.codes["pay"])}

    def asked(hook: Any) -> list[bool]:
        run = engine.run(
            scene, BASE, MODEL, 1.0, seed=1, transforms=engine.Transforms("x", checks=hook)
        )
        return [run.change_question("p0001", m) is not None for m in range(1, 6)]

    assert asked(plain) == asked(None) == [True, False, False, False, False]
    assert len(seen) > 1 and set(seen) == {(("p0001", "p0002"), (2, 1))}
    assert not any(asked(no_floor))  # the floor plays no part, so its change is not asked about


def crowded_scene(seed: int) -> Scene:
    """Many jobs that suit everyone, from few companies. Four in ten do not say where."""
    draw = np.random.default_rng(seed)
    known = ["python", "excel", "sql", "go", "java"]

    def some() -> list[str]:
        return sorted(draw.choice(known, size=int(draw.integers(1, 5)), replace=False).tolist())

    rows = [
        (
            opening(n, f"C{draw.integers(8)}", str(draw.choice(["Engineer", "Clerk"]))),
            JOB | {"skills": some(), "location": None if draw.random() < 0.4 else place("Pune")},
        )
        for n in range(24)
    ]
    people = {
        f"p{n:04d}": person_events(f"p{n:04d}", ME | {"skills": some()}) for n in range(1, 13)
    }
    return Scene(build_corpus(rows), panel(people))


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("cap", [None, 2])
def test_who_is_asked_is_what_giving_out_the_places_again_says(seed: int, cap: int | None) -> None:
    """Every question, and every one not asked, against the plain way: answer the check, then hand
    out the places of the morning from the start."""
    policy = BASE if cap is None else changed(BASE, exposure__panel_cap_per_opening=cap)
    run = engine.run(crowded_scene(seed), policy, MODEL, 0.8, seed=1)
    slates, corpus = run.slates, run.slates.scene.corpus
    full = 0
    rows, place = slates.mornings[0], slates.places[0]  # nothing was asked before
    action = gate.decide(rows.risk, rows.if_answered, rows.n_unknown, place > 0, 0.8)
    best: dict[int, tuple[float, int, int]] = {}
    for row in np.flatnonzero((action == gate.ASK) & ((place > 0) | rows.held)).tolist():
        risk, held = rows.risk.copy(), rows.held.copy()
        risk[row], held[row] = rows.if_answered[row], False
        free = ~held
        given = np.zeros(len(risk), dtype=np.int64)
        given[free], _ = allocate(
            rows.person[free], rows.opening[free], corpus.company_of[rows.opening[free]],
            risk[free], rows.tie[free], policy.exposure, policy.slate_size,
        )  # fmt: skip
        if given[row] == 0:
            full += 1
            continue
        key = (float(rows.if_answered[row]), int(rows.tie[row]), row)
        who = int(rows.person[row])
        best[who] = min(best.get(who, key), key)
    assert full > 0 and best
    asked = run.ask_row[:, 0].tolist()
    assert asked == [best[p][2] if p in best else -1 for p in range(len(asked))]


@pytest.mark.parametrize("better", [True, False])
def test_no_question_about_a_job_that_went_to_a_better_match(better: bool) -> None:
    """One person per job. p0002 named no city, so the job without one can go to them."""
    skilled, not_skilled = {"skills": ["python", "sql"]}, {"skills": ["excel"]}
    named = {k: v for k, v in ME.items() if k not in ("home_city", "relocation", "cities_ok")}
    waiting = person_events("p0001", ME | (not_skilled if better else skilled))
    other = person_events("p0002", named | (skilled if better else not_skilled))
    job = JOB | {"location": None, "skills": ["python", "sql"]}
    scene = Scene(
        build_corpus([(opening(0, "C", "Engineer"), job)]),
        panel({"p0001": waiting, "p0002": other}),
    )
    policy = changed(BASE, exposure__panel_cap_per_opening=1)
    run = engine.run(scene, policy, MODEL, 1.0, seed=1)
    assert run.sent[1, 0].sum() == 1
    assert bool(run.ask_row[0, 0] >= 0) is not better
