"""The pipeline on committed data: dev people, and calibration people where a line says so.

Evaluation people are never loaded here. Results are recomputed, not compared with stored
numbers, except for the risk model file, which must equal a fresh fit.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from evals import build_labels, pipeline, score, variances
from evals.pipeline import World
from morning_read import build_db, db, engine, replay, stats
from morning_read.config import load_settings
from morning_read.policies import load_policies

SETTINGS = load_settings({})
SHIPPED = sorted(load_policies(SETTINGS.policies))


@pytest.fixture(scope="module")
def world() -> World:
    return pipeline.load_world(SETTINGS)


@pytest.fixture(scope="module")
def lam(world: World) -> float | None:
    return pipeline.calibrate(world, "base")


def test_only_dev_and_calibration_people_are_loaded(world: World) -> None:
    assert {split: len(ids) for split, ids in world.splits.items()} == {"dev": 40, "calibrate": 80}
    assert len(world.scene.panel.person_ids) == 120
    assert world.labels["code"].shape == (120, len(world.scene.corpus.openings))
    assert set(np.unique(world.labels["code"])) == {replay.GOOD, replay.BAD}
    assert (world.labels["code"][world.plainly_bad] == replay.BAD).all()


def test_evaluation_people_stay_closed_until_the_freeze(tmp_path: Path) -> None:
    unfrozen = load_settings({"MR_ROOT": str(tmp_path)})
    with pytest.raises(pipeline.NotFrozen):
        pipeline.load_world(unfrozen, ("evaluate",))


def test_base_against_base_is_exactly_zero(world: World, lam: float | None) -> None:
    for people in ("dev", "calibrate"):
        found = pipeline.compare_policies(world, "base", "base", people=people, lam=lam)
        assert found.changes == () and found.rule_breaks == 0
        assert found.verdict is not None and found.verdict.result == "NO CHANGE"
        for version in found.versions:
            for effect in (version.d_bad, version.d_good, version.d_empty3):
                assert effect.estimate == 0 and not effect.draws.any()


@pytest.mark.parametrize("policy", SHIPPED)
def test_no_shipped_policy_breaks_a_rule(world: World, lam: float | None, policy: str) -> None:
    # At the loosest threshold every slate job is sent, so no threshold can add a rule break.
    for threshold in (lam, 1.0):
        run = pipeline.run_policy(world, policy, lam=threshold)
        assert run.sent.any()
        assert pipeline.breaks(world, run) == []


def test_a_planted_break_is_counted(world: World) -> None:
    def anything_goes(seen: engine.ChecksSeen) -> dict[engine.CheckName, engine.Codes]:
        return {name: np.zeros_like(codes) for name, codes in seen.codes.items()}

    fault = engine.Transforms("anything-goes", checks=anything_goes)
    found = pipeline.compare_policies(
        world, "base", "base", transforms=fault, people="dev", lam=1.0, draws=200
    )
    assert found.rule_breaks > 0
    assert found.verdict is not None
    assert (found.verdict.result, found.verdict.rule_fired) == ("BLOCK", "B1")


@pytest.mark.parametrize("policy", SHIPPED)
def test_losses_by_stage_sum_to_the_total(world: World, lam: float | None, policy: str) -> None:
    run = pipeline.run_policy(world, policy, lam=lam)
    good = world.labels["code"] == replay.GOOD
    who = world.scene.panel.indices(world.ids("dev"))
    in_pool = world.scene.corpus.live.any(axis=0)
    total = int((good[who] & in_pool & (run.first_sent[who] < 0)).sum())
    lost = replay.losses_by_stage(run, good, world.ids("dev"))
    assert sum(lost.values()) == total > 0


def test_the_threshold_obeys_its_rule(world: World, lam: float | None) -> None:
    """Recomputed job by job from the sends, not from the loss table that chose it."""

    def bound(threshold: float) -> float:
        run = pipeline.run_policy(world, "base", lam=threshold)
        who = world.scene.panel.indices(world.ids("calibrate"))
        bad = run.slates.lookup(world.labels["code"] == replay.BAD, False)
        share = (run.sent & bad)[who].any(axis=2).mean(axis=1)
        return float((share.sum() + 1) / (len(who) + 1))

    assert lam is not None
    step = float(engine.GRID[1] - engine.GRID[0])
    assert bound(lam) <= 0.10 + 1e-9 < bound(lam + step)
    strict = pipeline.calibrate(world, "base", alpha=0.05)
    assert strict is None or strict <= lam


def test_the_threshold_ignores_labels_of_other_people(world: World, lam: float | None) -> None:
    table = world.labels["code"].copy()
    table[world.scene.panel.indices(world.ids("dev"))] = replay.BAD
    other = world.with_labels("full", table)
    assert pipeline.calibrate(other, "base", label_source="full") == lam
    assert set(world.labels) == {"code"}


def test_the_risk_model_needs_dev_people_only(world: World) -> None:
    fresh = pipeline.fresh_risk_model(SETTINGS)
    assert fresh == pipeline.fit_risk(world)  # calibration people beside them change nothing
    changed = world.labels["code"].copy()
    calibrating = world.scene.panel.indices(world.ids("calibrate"))
    changed[calibrating] = 1 - changed[calibrating]
    assert pipeline.fit_risk(world.with_labels("code", changed)) == fresh


@pytest.mark.skipif(
    not (SETTINGS.root / pipeline.RISK_MODEL).is_file(), reason="risk model not committed yet"
)
def test_the_committed_risk_model_is_a_fresh_fit() -> None:
    stored = (SETTINGS.root / pipeline.RISK_MODEL).read_text("utf-8")
    assert stored == pipeline.fresh_risk_model(SETTINGS).to_json()


@pytest.mark.skipif(
    not (SETTINGS.root / pipeline.VARIANCES).is_file(), reason="variances not committed yet"
)
def test_the_committed_variances_are_measured_again(world: World) -> None:
    stored = (SETTINGS.root / pipeline.VARIANCES).read_text("utf-8")
    assert stored == variances.to_json(variances.measure(world))


def test_the_committed_label_rates_are_counted_again(capsys: pytest.CaptureFixture[str]) -> None:
    assert score.main(["dev"]) == 0
    stored = (SETTINGS.root / "reports" / "label_rates_dev.json").read_text("utf-8")
    assert capsys.readouterr().out == stored


def test_labels_reach_the_database(world: World, tmp_path: Path) -> None:
    path = build_db.build(SETTINGS, tmp_path / "dev.sqlite", ("dev",)).path
    pairs = 40 * len(world.scene.corpus.openings)
    assert build_labels.build(SETTINGS, path) == pairs
    assert build_labels.build(SETTINGS, path) == pairs  # replaced, not added
    database = db.connect(path)
    stored = replay.label_table(world.scene, db.load_labels(database, "code"))
    database.dispose()
    dev = world.scene.panel.indices(world.ids("dev"))
    assert np.array_equal(stored[dev], world.labels["code"][dev])


def test_evaluation_people_get_no_labels_before_the_freeze(tmp_path: Path) -> None:
    """The database holds them, so the label step has to leave them out."""
    path = build_db.build(SETTINGS, tmp_path / "all.sqlite").path
    unfrozen = tmp_path / "GATE_FROZEN.json"
    written = build_labels.build(SETTINGS, path, frozen=unfrozen)
    database = db.connect(path)
    openings = len(db.load_corpus(database, SETTINGS.data).openings)
    labelled = {person_id for person_id, _ in db.load_labels(database, "code")}
    allowed = set(db.load_people(database, "dev", "calibrate"))
    database.dispose()
    assert labelled == allowed and written == 120 * openings


def test_labels_need_a_database_first(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="mr build-db"):
        build_labels.build(SETTINGS, tmp_path / "none.sqlite")


def test_the_wide_panel(world: World, lam: float | None) -> None:
    wide = pipeline.load_wide(SETTINGS, world)
    assert len(wide.scene.panel.person_ids) == 2000 and not wide.splits
    assert wide.scene.corpus is world.scene.corpus and wide.model is world.model
    same = pipeline.compare_policies(wide, "base", "base", lam=lam, draws=200)
    assert same.verdict is not None and same.verdict.result == "NO CHANGE"
    off = engine.Transforms("gate-off", lambda_override=lambda _: 1.0)
    found = pipeline.compare_policies(wide, "base", "base", transforms=off, lam=lam, draws=200)
    assert found.rule_breaks == 0 and found.versions[0].d_bad.estimate > 0
    with pytest.raises(ValueError, match="calibrate"):
        pipeline.compare_policies(wide, "base", "base")


def test_both_ways_of_choosing_the_threshold(world: World) -> None:
    found = pipeline.recalibrate_policies(world, "base", "base", people="dev", draws=100)
    assert found.old_lambda == found.new_lambda == pipeline.calibrate(world, "base")
    assert not found.d_bad.draws.any() and not found.d_good.draws.any()


def test_rule_file_is_the_one_stats_reads(world: World) -> None:
    assert stats.required_versions(world.rule, "code", 1.0) == [(None, None)]
