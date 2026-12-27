"""The check tested on planted changes (docs/EVAL_PLAN.md sections 3.1 and 5.7).

    python -m evals.selftest check PATH            # one module, on the invented world only
    python -m evals.selftest wide                  # reports/wide.json, on 2,000 generated people
    python -m evals.selftest power                 # reports/power_by_change.json, 400 panels
    python -m evals.selftest run --date 2026-12-25 # reports/selftest.json, on evaluation people

Every change is planted in `base` and compared with `base` at its threshold. `run` needs the
freeze, all 18 changes, and a committed `reports/wide.json` that covers them. It prints PASS or
MISSED for each target and exits 0 either way. `run --split dev` and `run --split invented` are
rehearsals: they need `--out`, write no report and add no line to `evals/panel_use.jsonl`.

`check` runs the change twice in its own process and once in each of two new ones. A change that
alters the shared world, or what its hooks are given, is refused wherever it is planted.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import pickle
import re
import subprocess
import sys
import traceback
import weakref
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final

import numpy as np
import numpy.typing as npt

from evals import faults, freeze, inputs, pipeline
from evals.faults import FIRST, BadModule, Context, Planted, load, registry
from evals.panel_use import PANEL_USE, Uncommitted, add_line, scored_commit
from morning_read import engine, replay, stats
from morning_read.config import SEED, Settings, load_settings
from morning_read.corpus import file_hash
from morning_read.hashing import hash_json
from morning_read.model_client import write_file
from morning_read.schemas import (
    MetricRow,
    PanelUse,
    Scored,
    SelfTest,
    Simulation,
    SimulationCase,
    Thresholds,
    WideChange,
    WidePanel,
)

BASE: Final = "base"
N_HARMFUL: Final = 12
N_HARMLESS: Final = 6
BLOCKED_TARGET: Final = 9
STATISTICS_TARGET: Final = 3
PANELS: Final = 400
PANEL_SIZE: Final = 120
FAST_PANELS: Final = 8
FAST_DRAWS: Final = 500
DIGITS: Final = 6

WIDE: Final = inputs.WIDE
POWER: Final = "reports/power_by_change.json"
SELFTEST: Final = inputs.SELFTEST
INPUTS: Final = inputs.WIDE_INPUTS
"""What the wide panel is made from. The self-test adds the freeze and the wide panel itself."""


KEPT: Final = (
    "A posting was removed after scoring. The self-test and its tables stay as scored: making them "
    "again would choose a threshold after results were seen."
)


class NotReady(Exception):
    """The self-test may not run yet."""


# --------------------------------------------------------------------------------------
# One change against base
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Pair:
    """`base` and one planted change at the same threshold, for everyone in a world."""

    change: Planted
    old: engine.Run
    new: engine.Run


def plant(world: pipeline.World, change: Planted, lam: float | None, *, seed: int = SEED) -> Pair:
    """All changes of a run share `world`, so a change that alters it, or what its hooks are
    given, is refused before its result can be used (self-test S3).

    `base` runs first, so that the tables it fills are already in the picture of the world that
    is compared afterwards.
    """
    old = pipeline.run_policy(world, BASE, lam=lam, seed=seed)
    # A change planted earlier on this world may have altered something that neither picture
    # below covers. If `base` now decides otherwise, no later result can be used.
    stages = _stages(old)
    if _BASE_STAGES.setdefault(world, {}).setdefault((lam, seed), stages) != stages:
        raise BadModule(
            f"{BASE} decides otherwise than at its first run on this world, before {change.id}: "
            "a change planted earlier altered something shared"
        )
    # Filled now, so that a change that only reads one of them is not taken for one that alters
    # the world: the candidate scene below shares the corpus and the panel.
    for shared in (world.scene.corpus, world.scene.panel):
        _fill_caches(shared)
    before = _fingerprint(world)
    held = faults.shared_state()
    # A change can bring new pairs into play. Its tie table is filled lazily, so
    # give it private writable copies and a private cache for new entries.
    memo = {
        key: tuple(a.copy() for a in value)
        if isinstance(key, tuple) and key[0] == "ties"
        else value
        for key, value in world.scene._memo.items()
    }
    candidate = replace(world, scene=replace(world.scene, _memo=memo))
    altered = BadModule(f"{change.id} altered what it was given: change nothing it receives")

    def problem() -> BadModule | None:
        if _fingerprint(world) != before:
            return altered
        moved = faults.changed_state(held)
        if moved:
            return BadModule(
                f"{change.id} altered {', '.join(moved)}: change nothing that a module holds"
            )
        return None

    try:
        context = Context(candidate.scene, world.policy(BASE), seed)
        made = change.transforms(context, world.labels["code"] == replay.BAD)
        transforms = _guarded(made, altered)
        new = pipeline.run_policy(candidate, BASE, transforms, lam=lam, seed=seed)
    except (Exception, SystemExit) as error:
        found = None if error is altered else problem()
        if found is not None:
            raise found from error
        if isinstance(error, SystemExit):
            # Else `exit()` in a hook would end `wide`, `power` or `run` with code 0.
            raise BadModule(f"{change.id} stopped the program: raise no SystemExit") from error
        raise
    found = problem()
    if found is not None:
        raise found
    return Pair(change, old, new)


_BASE_STAGES: Final[
    weakref.WeakKeyDictionary[pipeline.World, dict[tuple[float | None, int], str]]
] = weakref.WeakKeyDictionary()
"""The stages of the first run of `base` on each world, by threshold and seed."""


def _fill_caches(value: object) -> None:
    for klass in type(value).__mro__:
        for name, attribute in vars(klass).items():
            if isinstance(attribute, functools.cached_property):
                getattr(value, name)


def _guarded(made: engine.Transforms, altered: BadModule) -> engine.Transforms:
    """The same hooks, with a risk hook that may not write into what it receives.

    The `checks` hook gets copies that it may edit and return (`engine.each_check` does), and a
    `fields` hook gets a new mapping for each posting; the records in it are in the world.
    """
    hook = made.risk
    if hook is None:
        return made

    def risk(seen: engine.RiskSeen) -> npt.NDArray[np.float64]:
        arrays = (seen.risk, seen.person, seen.opening, seen.pool, seen.ages)
        before = [_digest(array) for array in arrays]
        found = hook(seen)
        if [_digest(array) for array in arrays] != before:
            raise altered
        return found

    return replace(made, risk=risk)


def _digest(array: npt.NDArray[Any]) -> tuple[str, tuple[int, ...], bytes]:
    data = np.ascontiguousarray(array)
    return data.dtype.str, data.shape, hashlib.sha256(data).digest()


def _fingerprint(world: pipeline.World) -> bytes:
    """Compare the stored scene and the inputs shared across changes, including array contents.

    The snapshot stays in memory. Feed large buffers straight to the digest, avoiding a
    second copy of the wide panel. No pickle is ever loaded or written to disk.
    """
    digest = hashlib.sha256()
    shared = (world.scene, world.policy(BASE), world.labels, world.rule)
    digest.update(pickle.dumps(shared, protocol=5, buffer_callback=digest.update))
    return digest.digest()


def decisions(run: engine.Run) -> npt.NDArray[np.int8]:
    """`[people, mornings, openings]`: SEND 3, ASK 2, HOLD 1, or 0 for no decision (SPEC 4)."""
    stage = run.stage
    held = np.isin(stage, [engine.CODE["gate_hold"], engine.CODE["unknown_hold"]])
    out = held.astype(np.int8)
    for m, rows in enumerate(run.slates.mornings):
        asked = run.ask_row[:, m]
        asked = asked[asked >= 0]
        out[rows.person[asked], m, rows.opening[asked]] = 2
    out[stage == engine.CODE["sent"]] = 3
    return out


# --------------------------------------------------------------------------------------
# check: a new module, on invented people
# --------------------------------------------------------------------------------------


def check(settings: Settings, path: Path) -> int:
    """Whether a module loads, runs, and changes a decision in the invented world.

    It says nothing about good or bad, and nothing about other modules: no other module is
    imported, and a taken ID is found by file name (self-test S11).
    """
    path = path.resolve()
    done = "loads"
    try:
        change = load(path, after_freeze=path.parent != FIRST)
        if _taken(path):
            raise BadModule(f"{path.name}: ID is already taken, choose another")
        print("loads: yes")
        done = "runs"
        world = pipeline.invented_world(settings)
        lam = pipeline.calibrate(world, BASE)
        one, two = (plant(world, change, lam) for _ in range(2))
        if not np.array_equal(one.old.stage, two.old.stage):
            raise BadModule(f"{path.name}: base decides otherwise after it ran, so it altered something shared")  # fmt: skip
        if not np.array_equal(one.new.stage, two.new.stage):
            raise BadModule(f"{path.name}: two runs differ, so something in it is not seeded")
        _in_new_processes(settings, path, change.after_freeze, _stages(one.new))
        print("runs: yes")
    except BadModule as problem:
        print(f"{done}: no\n{problem}")
        return 1
    except KeyboardInterrupt:
        raise
    except BaseException as error:  # also `exit()`, which would end with code 0 (F2)
        print(f"{done}: no")
        frames = traceback.extract_tb(error.__traceback__)
        own = [frame for frame in frames if Path(frame.filename).resolve() == path]
        traceback.print_list(own[-3:], file=sys.stdout)
        print(f"{type(error).__name__}: {error}")
        return 1
    altered = not np.array_equal(decisions(one.old), decisions(one.new))
    print(f"changes at least one decision: {'yes' if altered else 'no'}")
    return 0 if altered else 1


def _taken(path: Path) -> bool:
    """Whether another planted file gives the same ID. `load` ties the ID to the file name, so
    the names are enough. The folders are read when called, never imported."""
    mine = path.stem.replace("_", "-")
    return any(
        other.stem.replace("_", "-") == mine and other.resolve() != path
        for folder in (faults.FIRST, faults.LATER)
        for other in folder.glob("*.py")
        if not other.name.startswith("_")
    )


HASH_SEEDS: Final = ("1", "2")
"""`PYTHONHASHSEED` of the two new processes in `check`: the order of a set of texts differs."""
_MARK: Final = "stages of the change: "
_ONE_RUN: Final = "import sys; from evals.selftest import _one_process; _one_process(sys.argv[1:])"
_PROJECT: Final = Path(__file__).resolve().parents[1]
_WAIT: Final = 1800


def _stages(run: engine.Run) -> str:
    dtype, shape, digest = _digest(run.stage)
    return f"{dtype} {shape} {digest.hex()}"


def _in_new_processes(settings: Settings, path: Path, later: bool, here: str) -> None:
    """Run the change again in two processes and compare the stages with `here` (self-test S9).

    Two runs in one process share the hash of every text, so they miss a choice that rests on it.
    """
    env = {**os.environ, "MR_ROOT": str(settings.root), "MR_MODEL_MODE": settings.mode}
    command = [sys.executable, "-c", _ONE_RUN, str(path), "later" if later else "first"]
    runs = [
        subprocess.Popen(
            command,
            cwd=_PROJECT,
            env={**env, "PYTHONHASHSEED": seed},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        for seed in HASH_SEEDS
    ]
    found = []
    try:
        for one in runs:
            out, _ = one.communicate(timeout=_WAIT)
            marked = [line for line in out.splitlines() if line.startswith(_MARK)]
            if one.returncode != 0 or not marked:
                raise BadModule(
                    f"{path.name}: a run in a new process failed (exit code {one.returncode})"
                )
            found.append(marked[-1].removeprefix(_MARK))
    except subprocess.TimeoutExpired:
        raise BadModule(f"{path.name}: a run in a new process took too long") from None
    finally:
        for one in runs:
            if one.poll() is None:
                one.kill()
                one.communicate()
    if set(found) != {here}:
        raise BadModule(
            f"{path.name}: runs differ from one process to the next, so a choice in it rests on "
            "something other than its input and context.seed"
        )


def _one_process(argv: Sequence[str]) -> None:
    """One planted run on the invented world, for `_in_new_processes`."""
    path, later = Path(argv[0]), argv[1] == "later"
    settings = load_settings()
    change = load(path, after_freeze=later)
    world = pipeline.invented_world(settings)
    pair = plant(world, change, pipeline.calibrate(world, BASE))
    print(f"\n{_MARK}{_stages(pair.new)}", flush=True)


# --------------------------------------------------------------------------------------
# wide: the near-true effect of each change
# --------------------------------------------------------------------------------------


def wide_report(
    world: pipeline.World,
    changes: Sequence[Planted],
    lam: float | None,
    *,
    made_from: Mapping[str, str],
    draws: int | None = None,
) -> WidePanel:
    """`made_from` is `evals.inputs.hashes` of its inputs."""
    rows = []
    for change in changes:
        pair = plant(world, change, lam)
        # No verdict here: this table is about size, not about pass or fail.
        found = pipeline.compare_runs(world, pair.old, pair.new, verdict=False, draws=draws)
        [version] = found.versions
        rows.append(
            WideChange(
                id=change.id,
                d_bad=_metric("d_bad", "bad", version.d_bad, len(found.person_ids)),
                d_good=_metric("d_good", "good", version.d_good, len(found.person_ids)),
            )
        )
    return WidePanel(
        changes=sorted(rows, key=lambda row: row.id), scored=_scored(world, lam, made_from)
    )


def _metric(name: str, word: str, effect: stats.Effect, people: int) -> MetricRow:
    low, high = effect.interval()
    return MetricRow(
        id=name,
        value=round(effect.estimate, DIGITS),
        low=round(low, DIGITS),
        high=round(high, DIGITS),
        n=people,
        unit=f"{word} jobs per person-week",
        label_source="code",
        interval_method=effect.method,
        baseline_id=BASE,
        status="ok",
        reason=None,
    )


def wide(settings: Settings, changes: Sequence[Planted], *, draws: int | None = None) -> WidePanel:
    """The table of `reports/wide.json`, made again from the code and data as they stand. The
    `wide` command writes it, and m6b compares it with the committed file (self-test S2).

    The threshold of `base` is chosen on the recorded calibration people, because the wide panel
    has none.
    """
    made_from = inputs.hashes(settings.root, INPUTS)
    recorded = pipeline.load_world(settings, ("dev", "calibrate"))
    lam = pipeline.calibrate(recorded, BASE)
    world = pipeline.load_wide(settings, recorded)
    return wide_report(world, changes, lam, made_from=made_from, draws=draws)


def small_effect(row: WideChange, rule: Mapping[str, Any]) -> bool:
    """Whether the near-true effect is inside both margins of the verdict rule."""
    if row.d_bad.value is None or row.d_good.value is None:
        raise ValueError(f"{row.id}: the wide panel has no value")
    ship = rule["ship"]
    return (
        row.d_bad.value <= ship["d_bad"]["at_most"]
        and row.d_good.value >= ship["d_good"]["at_least"]
    )


# --------------------------------------------------------------------------------------
# power: how often each verdict comes out
# --------------------------------------------------------------------------------------


def power_report(
    world: pipeline.World,
    changes: Sequence[Planted],
    lam: float | None,
    *,
    panels: int,
    size: int = PANEL_SIZE,
    draws: int | None = None,
    seed: int = SEED,
) -> Simulation:
    """The verdict on many panels drawn without replacement from one wide panel.

    `base` has no panel cap, so a person's jobs do not depend on who else is there. Each change
    therefore runs once, for everyone, and a panel is a choice of people.
    """
    if world.policy(BASE).exposure.panel_cap_per_opening is not None:
        raise ValueError("with a panel cap, each panel would need runs of its own")
    everyone = np.array(world.ids())
    pairs = [plant(world, change, lam, seed=seed) for change in changes]
    broken = [
        Counter(found.person_id for found in pipeline.breaks(world, pair.new)) for pair in pairs
    ]
    results: list[Counter[str]] = [Counter() for _ in pairs]
    moved = [0] * len(pairs)
    for panel in range(panels):
        rows = np.random.default_rng((seed, panel)).choice(len(everyone), size, replace=False)
        who = sorted(everyone[rows].tolist())
        for n, pair in enumerate(pairs):
            found = replay.compare(
                pair.old, pair.new, world.labels["code"], label_source="code", rule=world.rule,
                seed=seed + panel, rule_breaks=sum(broken[n][p] for p in who), person_ids=who,
                draws=draws,
            )  # fmt: skip
            assert found.verdict is not None
            results[n][found.verdict.result] += 1
            moved[n] += len(found.changes)
    cases = [
        SimulationCase(
            id=pair.change.id,
            changed_per_week=round(moved[n] / (panels * size), DIGITS),
            ship=results[n][stats.SHIP] / panels,
            not_enough=results[n][stats.NOT_ENOUGH] / panels,
            block=results[n][stats.BLOCK] / panels,
        )
        for n, pair in enumerate(pairs)
    ]
    draws = draws or world.rule["intervals"]["draws"]
    return Simulation(
        input_hash=hash_json(
            [
                [pairs[0].old.input_hash, pairs[0].old.policy_hash, lam, seed, size, draws],
                world.labels["code"].tolist(),
                world.rule,
                [[pair.change.id, file_hash(pair.change.path)] for pair in pairs],
            ]
        ),
        assumptions={
            "drawn_from": len(everyone),
            "people_per_panel": size,
            "bootstrap_draws": draws,
            "label_source": "code",
            "lambda": lam,
            "lambda_note": "chosen once on the calibration people and the same in every panel",
            "no_change": {
                pair.change.id: results[n][stats.NO_CHANGE] / panels for n, pair in enumerate(pairs)
            },
            "seed": seed,
        },
        panels=panels,
        cases=cases,
    )


# --------------------------------------------------------------------------------------
# run: the verdict on each change
# --------------------------------------------------------------------------------------


def score(
    world: pipeline.World,
    changes: Sequence[Planted],
    small: Mapping[str, bool | None],
    people: str,
    lam: float | None,
    *,
    draws: int | None = None,
) -> dict[str, Any]:
    """The verdicts and counts of `reports/selftest.json`, at the threshold `lam`."""
    rows: list[dict[str, Any]] = []
    for change in changes:
        pair = plant(world, change, lam)
        found = pipeline.compare_runs(world, pair.old, pair.new, people=people, draws=draws)
        assert found.verdict is not None
        rows.append(
            {
                "id": change.id,
                "kind": change.kind,
                "after_freeze": change.after_freeze,
                "result": found.verdict.result,
                "rule_fired": found.verdict.rule_fired,
                "breaks_rule": found.rule_breaks > 0,
                "small_effect": small[change.id],
            }
        )
    return {"changes": sorted(rows, key=lambda row: str(row["id"])), **counts(rows)}


def counts(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    harmful = [row for row in rows if row["kind"] == "harmful"]
    harmless = [row for row in rows if row["kind"] == "harmless"]
    blocked = [row for row in harmful if row["result"] == stats.BLOCK]
    by_rule = sum(row["rule_fired"] == "B1" for row in blocked)
    return {
        "caught_by_rule": by_rule,
        "caught_by_statistics": len(blocked) - by_rule,
        "harmful_shipped": sum(row["result"] == stats.SHIP for row in harmful),
        "harmless_blocked": sum(row["result"] == stats.BLOCK for row in harmless),
        "n_harmful": len(harmful),
        "n_harmless": len(harmless),
    }


def targets(report: Mapping[str, Any]) -> list[tuple[bool, str]]:
    """Each target of EVAL_PLAN 3.1: whether it was met, and the line to print."""
    blocked = report["caught_by_rule"] + report["caught_by_statistics"]
    later = [
        row
        for row in report["changes"]
        if row["kind"] == "harmful" and row["after_freeze"] and not row["breaks_rule"]
    ]
    alone = sum(row["result"] == stats.BLOCK for row in later)
    shipped, wrong = report["harmful_shipped"], report["harmless_blocked"]
    return [
        (
            blocked >= BLOCKED_TARGET and shipped == 0,
            f"harmful changes: {blocked} of {report['n_harmful']} BLOCK ({report['caught_by_rule']} "
            f"by a rule break, {report['caught_by_statistics']} by statistics alone), "
            f"{_of(shipped, report['n_harmful'])} SHIP; target at least {BLOCKED_TARGET} and 0",
        ),
        (
            alone >= STATISTICS_TARGET,
            f"later harmful changes that break no rule: {alone} of {len(later)} BLOCK; "
            f"target at least {STATISTICS_TARGET}",
        ),
        (
            wrong == 0,
            f"harmless changes: {_of(wrong, report['n_harmless'])} BLOCK; target 0",
        ),
    ]


def _of(count: int, n: int) -> str:
    bound = f" (upper bound {stats.zero_upper_bound(n):.0%})" if count == 0 and n else ""
    return f"{count} of {n}{bound}"


def not_ready(root: Path, changes: Sequence[Planted]) -> list[str]:
    """Every reason why the evaluation people may not be scored yet."""
    if not freeze.entries(root):
        return [f"{freeze.FROZEN} does not exist: freeze the check first"]
    if inputs.removed_after_scoring(root, removal_only=False):
        return [KEPT]
    problems = [f"{name} is not as it was frozen" for name in freeze.changed(root)]
    if freeze.last_commit(root, freeze.FROZEN) is None:
        problems.append(f"{freeze.FROZEN} is not committed")
    kinds = Counter((change.kind, change.after_freeze) for change in changes)
    for (kind, later), wanted in {
        ("harmful", False): 6, ("harmful", True): 6, ("harmless", False): 3, ("harmless", True): 3,
    }.items():  # fmt: skip
        if kinds[kind, later] != wanted:
            when = "after" if later else "before"
            problems.append(
                f"{kinds[kind, later]} of {wanted} {kind} changes written {when} the freeze"
            )
    later_files = [_relative(change.path, root) for change in changes if change.after_freeze]
    problems += [
        f"{path} did not enter history after the freeze"
        for path in freeze.not_after_freeze(root, later_files)
    ]
    return problems + _wide_problems(root, changes)


def _wide_problems(root: Path, changes: Sequence[Planted]) -> list[str]:
    path = root / WIDE
    if not path.is_file():
        return [f"{WIDE} does not exist"]
    covered = {row.id for row in read_wide(root).changes}
    missing = sorted({change.id for change in changes} - covered)
    problems = [f"{WIDE} does not cover {', '.join(missing)}"] if missing else []
    committed = freeze.last_commit(root, WIDE)
    if committed is None:
        return [*problems, f"{WIDE} is not committed"]
    for name in INPUTS:
        touched = freeze.last_commit(root, name)
        if touched is not None and not freeze.is_ancestor(root, touched, committed):
            problems.append(f"{name} changed after {WIDE} was committed: compute it again")
    changed = inputs.differing(root, read_wide(root).scored.input_hashes, INPUTS)
    if changed:
        problems.append(f"{WIDE} was made from other versions of {', '.join(changed)}")
    return problems


def out_of_order(root: Path, changes: Sequence[Planted]) -> list[str]:
    """What the git history says against a committed self-test. It looks at the newest commit of
    each file, because a second freeze brings a second round of both reports (EVAL_PLAN 5.7)."""
    wide, scored = (freeze.last_commit(root, name) for name in (WIDE, SELFTEST))
    if wide is None or scored is None:
        return [f"{WIDE if wide is None else SELFTEST} is not committed"]
    problems = []
    if wide == scored or not freeze.is_ancestor(root, wide, scored):
        problems.append(f"{WIDE} was not committed before {SELFTEST}")
    for change in changes:  # no change is edited once its effect is known
        touched = freeze.last_commit(root, _relative(change.path, root))
        if touched is None or not freeze.is_ancestor(root, touched, wide):
            problems.append(f"{change.id} was not committed before {WIDE}")
    return problems


def unrecorded(root: Path) -> list[str]:
    """What is wrong if the committed self-test has no scored run behind it (self-test S1).

    The panel-use record as committed with the report, or before it, needs a line for `base` on
    code labels. The commit named there must hold the newest wide panel, and the report commit
    must hold it in turn.
    """
    wide_at, scored_at = (freeze.last_commit(root, name) for name in (WIDE, SELFTEST))
    if wide_at is None or scored_at is None:
        return [f"{WIDE if wide_at is None else SELFTEST} is not committed"]
    for line in _committed_text(root, scored_at, PANEL_USE.as_posix()).splitlines():
        try:
            use = json.loads(line)
        except ValueError:
            continue
        if not isinstance(use, dict):
            continue
        commit = use.get("commit")
        if (
            use.get("policy") == BASE
            and use.get("label_source") == "code"
            and isinstance(commit, str)
            and re.fullmatch(r"[0-9a-f]{7,40}", commit)
            and _holds(root, wide_at, commit)
            and _holds(root, commit, scored_at)
        ):
            return []
    return [
        f"{SELFTEST} has no line for {BASE} in {PANEL_USE.as_posix()} committed with it or before "
        f"that names a commit holding the newest {WIDE}"
    ]


def _committed_text(root: Path, commit: str, name: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "show", f"{commit}:{name}"], capture_output=True, text=True
    )
    return done.stdout if done.returncode == 0 else ""


def _holds(root: Path, older: str, newer: str) -> bool:
    """Whether `newer` holds `older`. A commit that git does not know holds nothing."""
    try:
        return freeze.is_ancestor(root, older, newer)
    except RuntimeError:
        return False


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)


def read_wide(root: Path) -> WidePanel:
    return WidePanel.model_validate_json((root / WIDE).read_text("utf-8"))


def run(settings: Settings, *, date: str, reason: str) -> SelfTest:
    """The scored run on the evaluation people."""
    root, changes = settings.root, registry()
    problems = not_ready(root, changes)
    if problems:
        raise NotReady("\n".join(problems))
    commit = scored_commit(root, inputs.SELFTEST_INPUTS)
    # Made first, so that a wrong date stops the run before anyone is scored.
    use = PanelUse(date=date, commit=commit, policy=BASE, label_source="code", reason=reason)
    found = verdicts(settings, changes)
    add_line(root, use)
    return found


def verdicts(settings: Settings, changes: Sequence[Planted]) -> SelfTest:
    """The report itself. Making it again to compare it with the committed file is a test, not a
    scored run (`evals.panel_use`); whoever calls this for a new result owes a line there."""
    root = settings.root
    made_from = inputs.hashes(root, inputs.SELFTEST_INPUTS)
    world = pipeline.load_world(settings, ("calibrate", "evaluate"))
    small: dict[str, bool | None] = {
        row.id: small_effect(row, world.rule) for row in read_wide(root).changes
    }
    lam = pipeline.calibrate(world, BASE)
    found = score(world, changes, small, "evaluate", lam)
    return SelfTest.model_validate(
        {
            "freeze": freeze.entries(root)[-1].freeze,
            "scored": _scored(world, lam, made_from),
            **found,
        }
    )


def _scored(world: pipeline.World, lam: float | None, made_from: Mapping[str, str]) -> Scored:
    level = pipeline.level(world.policy(BASE).gate.alpha)
    return Scored(input_hashes=dict(made_from), thresholds={"code": Thresholds(risk={level: lam})})


def rehearse(settings: Settings, split: str) -> dict[str, Any]:
    """The same steps on dev or invented people. The result has another shape on purpose, so
    that nothing can take it for the report."""
    world = (
        pipeline.invented_world(settings)
        if split == "invented"
        else pipeline.load_world(settings, ("dev", "calibrate"))
    )
    changes = registry()
    small = dict.fromkeys((change.id for change in changes), None)
    people = "evaluate" if split == "invented" else "dev"
    return {
        "rehearsal": split,
        **score(world, changes, small, people, pipeline.calibrate(world, BASE)),
    }


# --------------------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------------------


def _json(record: Any) -> str:
    row = record if isinstance(record, dict) else record.row()
    return json.dumps(row, indent=2, sort_keys=True) + "\n"


def _show(report: Mapping[str, Any]) -> None:
    for row in report["changes"]:
        marks = [
            "written after the freeze" if row["after_freeze"] else "",
            "breaks a rule" if row["breaks_rule"] else "",
            "small effect" if row["small_effect"] else "",
        ]
        fired = f" by {row['rule_fired']}" if row["rule_fired"] else ""
        notes = "; ".join(mark for mark in marks if mark)
        print(f"{row['id']:<24} {row['kind']:<9} {row['result']}{fired}  {notes}".rstrip())
    for met, line in targets(report):
        print(f"{'PASS' if met else 'MISSED'}  {line}")


def _run(settings: Settings, given: argparse.Namespace) -> int:
    if given.split != "evaluate":
        rehearsal = _json(rehearse(settings, given.split))
        write_file(given.out, rehearsal)
        _show(json.loads(rehearsal))
        print(f"A rehearsal on {given.split} people, not a result.")
        return 0
    try:
        report = run(settings, date=given.date, reason=given.reason)
    except (NotReady, Uncommitted) as problem:
        print(f"The self-test did not run.\n{problem}")
        return 1
    write_file(settings.root / SELFTEST, _json(report))
    _show(report.row())
    print(f"Wrote {SELFTEST} and one line in {PANEL_USE}. Commit both.")
    return 0


def _on_wide(settings: Settings, given: argparse.Namespace, fast: bool) -> int:
    published = given.out is None or given.out.resolve().is_relative_to(
        (settings.root / "reports").resolve()
    )
    if published and inputs.removed_after_scoring(settings.root, removal_only=False):
        print(KEPT)
        return 1
    changes = registry()
    draws = FAST_DRAWS if fast else None
    if given.command == "wide":
        name, text = WIDE, _json(wide(settings, changes, draws=draws))
    else:
        recorded = pipeline.load_world(settings, ("dev", "calibrate"))
        lam = pipeline.calibrate(recorded, BASE)
        world = pipeline.load_wide(settings, recorded)
        panels = FAST_PANELS if fast else PANELS
        name = POWER
        text = _json(power_report(world, changes, lam, panels=panels, draws=draws))
    out = given.out or settings.root / name
    write_file(out, text)
    print(f"Wrote {out} for {len(changes)} changes.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.selftest")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check", help="try one module on invented people")
    one.add_argument("path", type=Path)
    for name in ("wide", "power"):
        table = commands.add_parser(name, help=f"write the {name} table")
        table.add_argument("--out", type=Path, help="write here instead of the report")
    scored = commands.add_parser("run", help="the verdict on every change")
    scored.add_argument("--split", choices=["evaluate", "dev", "invented"], default="evaluate")
    scored.add_argument("--out", type=Path, help="for a rehearsal: where to write")
    scored.add_argument("--date", help="today's date, for evals/panel_use.jsonl")
    scored.add_argument("--reason", default="M6b: self-test on the planted changes")
    given = parser.parse_args(argv)
    settings = load_settings()
    if given.command == "check":
        return check(settings, given.path)
    fast = os.environ.get("MR_FAST") == "1"
    if given.command != "run":
        # Reduced counts are no report, also when --out names one (self-test S10).
        if fast and (
            given.out is None or given.out.resolve().is_relative_to(settings.reports.resolve())
        ):
            parser.error("MR_FAST=1 gives reduced counts, which are no report: give --out outside reports/")  # fmt: skip
        return _on_wide(settings, given, fast)
    rehearsal = given.split != "evaluate"
    if rehearsal and (given.out is None or given.date is not None):
        parser.error("a rehearsal needs --out and takes no --date")
    if rehearsal and given.out.resolve().is_relative_to(settings.reports.resolve()):
        parser.error("a rehearsal is not a report: write it outside reports/")
    if not rehearsal and (given.date is None or given.out is not None):
        parser.error("the scored run needs --date and always writes the report")
    return _run(settings, given)


if __name__ == "__main__":
    raise SystemExit(main())
