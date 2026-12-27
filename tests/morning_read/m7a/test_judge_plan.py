"""The plan of what the judge grades: every group, the cap, the texts and the way back."""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from dataclasses import replace
from functools import cache
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from evals import freeze, judge_items, judge_plan, pipeline, run
from evals.judge_items import Asked, Pair, PostingText
from evals.judge_labels import Judge, judged_world
from evals.judge_plan import JudgePlan, PlanProblem, Texts, Variant
from evals.pipeline import World
from morning_read import engine, packs, replay
from morning_read.capture import removed_ids
from morning_read.cli import app
from morning_read.config import Settings, load_settings
from morning_read.model_client import CANARY_PATTERN, canonical_json, hash_text

from . import _rehearsal

SETTINGS = load_settings({})
FIT_POLICY = "Judge from the person's words and the posting."
CUES = ("career_gap", "parental_leave")
OPT_IN = "stretch-1y-opt-in"
GROUP_1 = (
    [(1, "sha256:planted", f"k{n:03d}") for n in range(10)],
    {"sha256:planted": "2. person: I am planted."},
    {
        f"k{n:03d}": PostingText(hash_text(f"k{n}"), f"We want planted person {n}.")
        for n in range(10)
    },
)


world = _rehearsal.world


@cache
def texts() -> Texts:
    w = world()
    people = {p: f"2. person: I am {p} and I look for work." for p in w.scene.panel.person_ids}
    variants = tuple(Variant(f"{p}-{cue}", p) for p in w.ids("evaluate")[:10] for cue in CUES)
    people |= {v.variant_id: f"{people[v.person_id]} {v.variant_id}" for v in variants}
    postings = {
        o: PostingText(hash_text(o), f"We are hiring somebody for {o}.")
        for o in w.scene.corpus.opening_ids
    }
    return Texts(people, postings, variants)


@cache
def plan(cap: int = 4000) -> JudgePlan:
    return judge_plan.draw(world(), texts(), FIT_POLICY, GROUP_1, cap=cap, fewer=30)


def of(made: JudgePlan, *groups: int) -> list[Asked]:
    return [one for one in made.asked if one.group in groups]


def bad_pairs(w: World) -> set[tuple[str, str]]:
    ids, openings = w.scene.panel.person_ids, w.scene.corpus.opening_ids
    return {(ids[p], openings[o]) for p, o in np.argwhere(w.plainly_bad).tolist()}


def test_every_group_is_in_the_plan() -> None:
    sizes = {row.group: row.kept for row in plan().sizes}
    assert set(sizes) == set(judge_items.GROUPS)
    assert sizes[1] == 10 and sizes[2] == 100 and sizes[3] == 120 and sizes[4] == 20
    assert all(sizes[group] > 0 for group in (5, 6, 7, 8, 10))
    assert not plan().cap_bound and plan().waiting == ()
    asked = Counter(one.group for one in plan().asked)
    assert asked == {group: size for group, size in sizes.items() if size}


def test_slate_groups_hold_every_slate_job_that_is_not_plainly_bad() -> None:
    w = world()
    everyone = [*w.ids("evaluate"), *w.ids("calibrate")]
    offered = {
        pair
        for policy in ("base", "stretch-1y", OPT_IN, "pay-unstated-holds")
        for pair in judge_plan.slate_pairs(w, policy, everyone)
    }
    asked = {Pair(*one[1:3]) for one in plan().asked if one.group not in (1, 4)}
    removed = {Pair(*one[1:3]) for one in of(plan(), 3)}
    assert asked == (offered - bad_pairs(w)) | removed
    base = judge_plan.slate_pairs(w, "base", w.ids("evaluate")) - bad_pairs(w)
    assert {Pair(*one[1:3]) for one in of(plan(), 5)} == base


def test_removed_jobs_failed_a_check_and_belong_to_evaluation_people() -> None:
    w, stage = world(), pipeline.slates(world(), "base").stage
    rows = of(plan(), 3)
    assert {one.person_id for one in rows} <= set(w.ids("evaluate"))
    for one in rows:
        p = w.scene.panel.index_of[one.person_id]
        o = w.scene.corpus.index_of[one.opening_id]
        assert (stage[p, :, o] == engine.CODE["check_fail"]).any()


def test_each_cue_has_a_slate_job_that_is_also_judged_without_it() -> None:
    rows = of(plan(), 4)
    assert {one.person_id for one in rows} == {v.variant_id for v in texts().variants}
    base = {one[1:3] for one in of(plan(), 5)}
    assert all((one.person_id.split("-")[0], one.opening_id) in base for one in rows)
    jobs = Counter((one.person_id.split("-")[0], one.opening_id) for one in rows)
    assert max(jobs.values()) == 1  # another job for each cue


@pytest.mark.parametrize("policy", ["base", "stretch-1y"])
def test_every_job_sent_under_any_threshold_is_judged_or_plainly_bad(policy: str) -> None:
    w, asked = world(), {one[1:3] for one in plan().asked}
    ids, openings, bad = w.scene.panel.person_ids, w.scene.corpus.opening_ids, bad_pairs(w)
    people = set(w.ids("evaluate")) | set(plan().calibration)
    seen = 0
    for lam in [*engine.GRID.tolist(), None]:
        found = pipeline.run_policy(w, policy, lam=lam)
        p, m, s = np.nonzero(found.sent)
        jobs = zip(p.tolist(), found.slates.openings[p, m, s].tolist(), strict=True)
        sent = {(ids[a], openings[b]) for a, b in jobs if ids[a] in people}
        assert sent <= asked | bad
        seen = max(seen, len(sent))
    assert seen > 100


def test_calibration_people_are_reduced_before_anything_is_cut() -> None:
    needed = sum(row.kept for row in plan().sizes if row.group <= 8)
    fewer = plan(needed - 1)
    assert len(plan().calibration) == 40 and len(fewer.calibration) == 30
    assert set(fewer.calibration) < set(plan().calibration)
    assert {one.person_id for one in of(fewer, 6, 8)} <= set(fewer.calibration)
    assert not any(row.cut for row in fewer.sizes if row.group <= 8)
    small = plan(400)
    assert len(small.asked) == 400 and small.cap_bound and len(small.calibration) == 30


def test_the_threshold_rests_only_on_calibration_people_who_were_judged() -> None:
    fewer = plan(400).calibration
    judge = Judge(grades={}, planted=[], planted_answers={}, calibration=fewer)
    assert judged_world(world(), judge).ids("calibrate") == fewer
    everyone = judged_world(world(), replace(judge, calibration=None))
    assert everyone.ids("calibrate") == world().ids("calibrate")
    assert set(np.unique(everyone.labels["full"])) == {replay.UNLABELLED, replay.BAD}


def test_the_plan_depends_on_the_seed_and_not_on_code_labels() -> None:
    w = world()
    other = replace(w, labels={"code": 1 - w.labels["code"]})
    assert judge_plan.draw(other, texts(), FIT_POLICY, GROUP_1, fewer=30) == plan()
    assert judge_plan.draw(w, texts(), FIT_POLICY, GROUP_1, seed=1).asked != plan().asked


def test_the_file_holds_no_text_and_reads_back() -> None:
    written = plan().to_json()
    assert JudgePlan.from_json(written) == plan()
    assert "hiring" not in written and "person:" not in written


def test_a_policy_without_a_file_leaves_its_group_for_later() -> None:
    policies = {k: v for k, v in world().policies.items() if k != OPT_IN}
    without = replace(world(), policies=policies)
    made = judge_plan.draw(without, texts(), FIT_POLICY, GROUP_1)
    assert made.waiting == (9,)
    assert f"waits for policies/{OPT_IN}.yaml" in made.table()
    assert {one[1:] for one in made.asked} <= {one[1:] for one in plan().asked}


# --- the way to the packs and back ---


@pytest.fixture
def config(tmp_path: Path) -> Settings:
    (tmp_path / "prompts").symlink_to(SETTINGS.prompts)
    return replace(SETTINGS, root=tmp_path)


def everything(made: JudgePlan, asked: tuple[Asked, ...] | None = None) -> list[packs.WorkItem]:
    people = {**texts().people, **GROUP_1[1]}
    return judge_plan.items(made, people, {**texts().postings, **GROUP_1[2]}, FIT_POLICY, asked)


def test_packs_hold_only_the_three_blocks(config: Settings) -> None:
    ids = packs.export(config, "judge_fit", everything(plan()), "judge_fit@1")
    assert len(ids) > 100
    for pack_id in ids:
        text = (config.packs / f"{pack_id}.json").read_text("utf-8")
        pack = json.loads(text)
        assert pack["shared_blocks"].keys() == {"fit_policy", "person_text"}
        assert all(item["blocks"].keys() == {"posting_text"} for item in pack["items"])
        assert 1 <= len(pack["items"]) <= 15
        assert not CANARY_PATTERN.search(text)


def test_the_first_part_can_be_judged_alone_and_the_rest_later(config: Settings) -> None:
    first = plan().first()
    assert {one for one in plan().asked if one.group <= 4} <= set(first)
    pairs = {one[1:3] for one in first if one.replicate == 0}
    assert {one[1:3] for one in of(plan(), 2)} <= pairs
    assert {(one.person_id.split("-")[0], one.opening_id) for one in of(plan(), 4)} <= pairs
    assert len(first) < len(plan().asked)
    packs.export(config, "judge_fit", everything(plan(), first), "judge_fit@1")
    left = packs.plan(config, "judge_fit", everything(plan()), "judge_fit@1")
    assert (left.waiting, left.to_export) == (len(first), len(plan().asked) - len(first))


def test_mr_packs_plan_counts_every_group(
    config: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    packs.write_items(config, "judge_fit", everything(plan()))
    monkeypatch.setenv("MR_ROOT", str(config.root))
    result = CliRunner().invoke(app, ["packs", "plan", "--task", "judge_fit"])
    assert result.exit_code == 0, result.output
    for row in plan().sizes:
        if row.kept:
            told = f"group {row.group}: {row.kept} items, {row.kept} within the cap"
            assert told in result.output


def test_a_changed_text_or_policy_stops_the_export() -> None:
    changed = {**texts().people, **GROUP_1[1]}
    changed[plan().asked[0].person_id] += " More."
    every = {**texts().postings, **GROUP_1[2]}
    with pytest.raises(PlanProblem, match="changed since the plan"):
        judge_plan.items(plan(), changed, every, FIT_POLICY)
    with pytest.raises(PlanProblem, match=r"fit_policy.md changed"):
        judge_plan.items(plan(), changed, every, "Another policy.")
    gone = {k: v for k, v in every.items() if k != "k001"}
    left = judge_plan.items(plan(), {**texts().people, **GROUP_1[1]}, gone, FIT_POLICY)
    assert len(left) == len(plan().asked) - 1


def record_invented(config: Settings, made: JudgePlan, asked: tuple[Asked, ...]) -> None:
    ids = packs.export(config, "judge_fit", everything(made, asked), "judge_fit@1")
    config.answers.mkdir(parents=True)
    for pack_id in ids:
        pack = json.loads((config.packs / f"{pack_id}.json").read_text("utf-8"))
        answer = {
            "pack_id": pack_id,
            "agent_run_id": pack_id.replace("judge-", "judge-run-"),
            "answers": {
                item["item_id"]: {
                    "grade": 1, "cannot_tell": False, "why": "Not a match.",
                    "quote": " ".join(item["blocks"]["posting_text"].split()[:3]),
                }
                for item in pack["items"]
            },
        }  # fmt: skip
        (config.answers / f"{pack_id}.json").write_text(canonical_json(answer), "utf-8")
    report = packs.import_answers(config, "judge_fit", "2026-12-25")
    assert not report.rejected and report.accepted == len(asked)


def test_answers_are_found_from_the_plan_alone(config: Settings) -> None:
    pair = next(one for one in plan().asked if one.group == 3)
    asked = (pair, *of(plan(), 1)[:2])
    assert len(asked) == 3
    record_invented(config, plan(), asked)
    found = judge_plan.answers(config, plan(), "judge_fit@1")
    assert {one for one, answer in found.items() if answer} == set(asked)
    assert judge_plan.answered(config)

    with pytest.raises(PlanProblem, match="too late"):
        judge_plan.save(config, plan())
    path = config.root / judge_plan.PLAN
    path.parent.mkdir()
    path.write_text(plan().to_json(), "utf-8")
    with pytest.raises(PlanProblem, match="drop or change"):
        judge_plan.save(config, plan(400))


def test_a_plan_with_answers_may_gain_questions(config: Settings) -> None:
    policies = {k: v for k, v in world().policies.items() if k != "pay-unstated-holds"}
    earlier = judge_plan.draw(replace(world(), policies=policies), texts(), FIT_POLICY, GROUP_1)
    (config.root / "evals").mkdir()
    judge_plan.save(config, earlier)
    record_invented(config, earlier, (of(earlier, 1)[0],))
    assert judge_plan.answered(config)
    assert "wrote" in judge_plan.save(config, plan())
    assert "unchanged" in judge_plan.save(config, plan())
    with pytest.raises(PlanProblem, match="drop or change"):
        judge_plan.save(config, earlier)


# --- the recorded people ---


def test_the_commands_refuse_before_the_freeze(
    config: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (config.root / "evals").mkdir()
    (config.root / "evals" / "planted.jsonl").symlink_to(SETTINGS.root / "evals" / "planted.jsonl")
    monkeypatch.setattr(judge_plan, "load_settings", lambda: config)
    assert judge_plan.main(["draw"]) == 1
    assert "not ready: evaluation people stay closed" in capsys.readouterr().out
    assert judge_plan.main(["items"]) == 1
    assert "not ready: evals/judge_plan.json does not exist" in capsys.readouterr().out


def test_the_plan_works_on_recorded_dev_and_calibration_people(config: Settings) -> None:
    """Dev people stand in for the evaluation people, who stay closed."""
    read = judge_plan.load_texts(SETTINGS)
    if not read.postings:
        pytest.skip("no full posting text on this disk")
    real = pipeline.load_world(SETTINGS)
    splits = {"evaluate": real.ids("dev"), "calibrate": real.ids("calibrate")}
    policy = judge_items.load_policy(SETTINGS)
    group_1 = judge_items.planted_inputs(judge_items.load_planted(SETTINGS))
    made = judge_plan.draw(replace(real, splits=splits), read, policy, group_1)
    assert not made.cap_bound and len(made.asked) > 1000
    people, postings = {**read.people, **group_1[1]}, {**read.postings, **group_1[2]}
    found = judge_plan.items(made, people, postings, policy)
    assert len(found) == len(made.asked)
    packs.export(config, "judge_fit", found, "judge_fit@1")  # refuses a canary token


def test_the_committed_plan_covers_what_may_be_sent() -> None:
    """Every `stretch-1y` job sent under any threshold is judged or plainly bad."""
    if not (SETTINGS.root / judge_plan.PLAN).is_file():
        pytest.skip("the plan is drawn after the freeze")
    made = judge_plan.load(SETTINGS)
    assert len(made.asked) <= 4000
    if made.cap_bound:
        pytest.skip("the cap was reached, so lower coverage is accepted")
    if removed_ids(SETTINGS):
        pytest.skip("a posting was removed later, so other jobs are sent; the gaps are published")
    real = pipeline.load_world(SETTINGS, ("dev", "calibrate", "evaluate"))
    people = [*real.ids("evaluate"), *made.calibration]
    # A slate is what is sent under the loosest threshold; every other one sends a part of it.
    offered = judge_plan.slate_pairs(real, "stretch-1y", people) - bad_pairs(real)
    missing = offered - {Pair(*one[1:3]) for one in made.asked}
    assert len(missing) <= sum(row.no_text for row in made.sizes)
    # A missing posting in a different policy must not hide an omitted stretch pair.
    # Use the status from the draw itself, as later refetches can change it.
    if missing:
        committed = freeze.last_commit(SETTINGS.root, judge_plan.PLAN)
        assert committed is not None
        text = subprocess.check_output(
            ["git", "show", f"{committed}:data/refetch_status.jsonl"],
            cwd=SETTINGS.root,
            encoding="utf-8",
        )
        status = {row["opening_id"]: row["status"] for row in map(json.loads, text.splitlines())}
        assert {o for _, o in missing} <= {o for o, state in status.items() if state != "live"}


def test_the_plan_was_committed_before_any_answer() -> None:
    root = SETTINGS.root
    if not judge_plan.answered(SETTINGS):
        pytest.skip("the judge has not answered yet")
    planned = freeze.first_commit(root, judge_plan.PLAN)
    assert planned is not None
    for path in sorted((root / "fixtures" / "judge_fit").glob("*.jsonl")):
        added = freeze.first_commit(root, str(path.relative_to(root)))
        assert added is None or (added != planned and freeze.is_ancestor(root, planned, added))
    judge = run.load_judge(SETTINGS)
    assert judge is not None and not judge.synthetic


def test_all_judge_recorders_replay_after_the_plan() -> None:
    from morning_read.recordings import RecordingStore
    from morning_read.schemas import JudgeGradeStored

    root = SETTINGS.root
    planned = freeze.first_commit(root, judge_plan.PLAN)
    for path in sorted((SETTINGS.fixtures / "judge_fit").rglob("*.jsonl")):
        added = freeze.first_commit(root, str(path.relative_to(root)))
        assert planned is not None
        assert added is None or (added != planned and freeze.is_ancestor(root, planned, added))
    for row in RecordingStore(SETTINGS.fixtures).rows("judge_fit"):
        JudgeGradeStored.model_validate(row.response)
