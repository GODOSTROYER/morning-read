"""The wide panel, power by change and the self-test, on the invented world only.

Nothing here loads an evaluation person: `load_world` is replaced wherever the scored run is
tried.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from evals import freeze, inputs, pipeline, selftest
from evals.faults import FIRST, Planted, registry
from evals.panel_use import PANEL_USE
from morning_read import stats
from morning_read.config import Settings, load_settings
from morning_read.schemas import MetricRow, SelfTest, Simulation, WideChange, WidePanel

from .test_faults_freeze import AT, Repo

REAL = load_settings({})
FIRST_NINE = tuple(change for change in registry() if not change.after_freeze)
NO_FILES: dict[str, str] = {}


@pytest.fixture(scope="module")
def world() -> pipeline.World:
    return pipeline.invented_world(REAL)


@pytest.fixture(scope="module")
def lam(world: pipeline.World) -> float | None:
    return pipeline.calibrate(world, "base")


# --- wide ---


def test_the_wide_table_has_both_effects_of_every_change(
    world: pipeline.World, lam: float | None
) -> None:
    table = selftest.wide_report(world, FIRST_NINE, lam, made_from=NO_FILES, draws=200)
    assert WidePanel.model_validate(table.row()) == table
    assert [row.id for row in table.changes] == sorted(change.id for change in FIRST_NINE)
    for change, row in zip(FIRST_NINE, table.changes, strict=True):
        pair = selftest.plant(world, change, lam)
        [version] = pipeline.compare_runs(world, pair.old, pair.new, draws=200).versions
        assert row.d_bad.value == pytest.approx(version.d_bad.estimate, abs=1e-6)
        assert row.d_good.value == pytest.approx(version.d_good.estimate, abs=1e-6)
        assert row.d_bad.n == len(world.ids()) and row.d_bad.label_source == "code"
    assert selftest.wide_report(world, FIRST_NINE, lam, made_from=NO_FILES, draws=200) == table


@pytest.mark.parametrize(
    ("bad", "good", "small"),
    [(0.0, 0.0, True), (0.25, -0.5, True), (0.26, 0.0, False), (0.0, -0.51, False), (-3.0, 3.0, True)],
)  # fmt: skip
def test_small_means_inside_both_margins(
    world: pipeline.World, bad: float, good: float, small: bool
) -> None:
    def metric(name: str, value: float) -> MetricRow:
        return MetricRow(
            id=name, value=value, low=value, high=value, n=9, unit="u", label_source="code",
            interval_method="m", baseline_id="base", status="ok", reason=None,
        )  # fmt: skip

    row = WideChange(id="x", d_bad=metric("d_bad", bad), d_good=metric("d_good", good))
    assert selftest.small_effect(row, world.rule) is small


# --- power ---


def test_power_counts_the_verdicts_of_ordinary_comparisons(
    world: pipeline.World, lam: float | None
) -> None:
    given: dict[str, Any] = {"panels": 3, "size": 20, "draws": 200}
    table = selftest.power_report(world, FIRST_NINE, lam, **given)
    assert Simulation.model_validate(table.row()) == table
    assert selftest.power_report(world, FIRST_NINE, lam, **given) == table
    other = selftest.power_report(world, FIRST_NINE, lam, seed=5, **given)
    assert other.input_hash != table.input_hash
    for case in table.cases:
        idle = table.assumptions["no_change"][case.id]
        assert case.ship + case.not_enough + case.block + idle == pytest.approx(1)


def test_a_panel_of_everyone_gives_the_verdict_of_the_whole(
    world: pipeline.World, lam: float | None
) -> None:
    """Counting rule breaks once and choosing people later changes nothing."""
    size = len(world.ids())
    table = selftest.power_report(world, FIRST_NINE, lam, panels=1, size=size, draws=200)
    for change, case in zip(FIRST_NINE, table.cases, strict=True):
        pair = selftest.plant(world, change, lam)
        found = pipeline.compare_runs(world, pair.old, pair.new, draws=200)
        assert found.verdict is not None
        share = {stats.SHIP: case.ship, stats.BLOCK: case.block, stats.NOT_ENOUGH: case.not_enough}
        assert share.get(found.verdict.result, 1.0) == 1.0
        assert case.changed_per_week == pytest.approx(len(found.changes) / size, abs=1e-6)


# --- counts and targets ---


def rows(*given: tuple[str, bool, str, str | None, bool]) -> list[dict[str, Any]]:
    names = ("kind", "after_freeze", "result", "rule_fired", "breaks_rule")
    return [dict(zip(names, row, strict=True)) for row in given]


BY_RULE = ("harmful", False, "BLOCK", "B1", True)
BY_STATISTICS = ("harmful", True, "BLOCK", "B2", False)
MISSED = ("harmful", True, "NOT ENOUGH EVIDENCE", None, False)
SHIPPED = ("harmful", True, "SHIP", None, False)
FINE = ("harmless", False, "SHIP", None, False)
WRONG = ("harmless", False, "BLOCK", "B3", False)


def met(given: list[dict[str, Any]]) -> list[bool]:
    return [ok for ok, _ in selftest.targets({"changes": given, **selftest.counts(given)})]


def test_counts_and_targets() -> None:
    good = rows(*[BY_RULE] * 6, *[BY_STATISTICS] * 3, *[MISSED] * 3, *[FINE] * 6)
    assert selftest.counts(good) == {
        "caught_by_rule": 6, "caught_by_statistics": 3, "harmful_shipped": 0,
        "harmless_blocked": 0, "n_harmful": 12, "n_harmless": 6,
    }  # fmt: skip
    assert met(good) == [True, True, True]
    assert met(rows(*[BY_RULE] * 6, *[BY_STATISTICS] * 5, SHIPPED, *[FINE] * 6)) == [False, True, True]  # fmt: skip
    assert met(rows(*[BY_RULE] * 8, *[MISSED] * 4, *[FINE] * 5, WRONG)) == [False, False, False]


# --- the scored run, in a repository made for the test ---

LATER = """
from morning_read.engine import Transforms
ID = "{name}"
KIND = "{kind}"
HOOKS = ("risk",)
DESCRIPTION = "Invented for a test"
def make(context):
    return Transforms(ID, risk=lambda seen: seen.risk {effect})
"""


class Stage(Repo):
    """A repository with the first nine changes and, step by step, all that a run needs."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.first = root / "evals" / "faults"
        self.first.mkdir(parents=True)
        for change in FIRST_NINE:
            shutil.copy(change.path, self.first)
        self.write(str(PANEL_USE), "")
        self.commit("first nine")
        self.settings = Settings(root=root)

    @property
    def changes(self) -> tuple[Planted, ...]:
        return registry(self.first, self.first / "later")

    @property
    def problems(self) -> list[str]:
        return selftest.not_ready(self.root, self.changes)

    def freeze(self) -> None:
        freeze.add_entry(self.root, at=AT, reason="M6a passed")
        self.commit("freeze")

    def add_later(self, harmful: int = 6) -> None:
        for n in range(9):
            kind, effect = ("harmful", f"* 0.{n}") if n < harmful else ("harmless", f"+ 1e-{n}")
            text = LATER.format(name=f"later-{n}", kind=kind, effect=effect)
            self.write(f"evals/faults/later/later_{n}.py", text)
        self.commit("nine later changes")

    def wide(self, world: pipeline.World, changes: tuple[Planted, ...]) -> None:
        made_from = inputs.hashes(self.root, inputs.WIDE_INPUTS)
        table = selftest.wide_report(world, changes, 0.2, made_from=made_from, draws=50)
        self.write(selftest.WIDE, json.dumps(table.row()))


@pytest.fixture
def stage(tmp_path: Path) -> Stage:
    return Stage(tmp_path)


def test_the_run_is_refused_until_everything_is_in_order(
    stage: Stage, world: pipeline.World
) -> None:
    assert stage.problems == ["evals/GATE_FROZEN.json does not exist: freeze the check first"]
    stage.freeze()
    assert "0 of 6 harmful changes written after the freeze" in stage.problems
    assert "reports/wide.json does not exist" in stage.problems
    stage.add_later()
    stage.wide(world, FIRST_NINE)
    assert any("does not cover later-0" in problem for problem in stage.problems)
    stage.wide(world, stage.changes)
    assert stage.problems == ["reports/wide.json is not committed"]
    stage.commit("wide")
    assert stage.problems == []
    stage.write("evals/faults/later/later_0.py", "# edited\n" + LATER.format(name="later-0", kind="harmful", effect="* 0.5"))  # fmt: skip
    stage.commit("a change edited after its effect was known")
    assert stage.problems == [
        "evals/faults changed after reports/wide.json was committed: compute it again",
        "reports/wide.json was made from other versions of evals/faults/later/later_0.py",
    ]
    stage.write("evals/score.py", "opened again\n")
    assert "evals/score.py is not as it was frozen" in stage.problems


def test_code_that_decides_what_is_sent_makes_the_wide_panel_stale(
    stage: Stage, world: pipeline.World
) -> None:
    """The reader's code is not closed by the freeze, and was not an input of the self-test."""
    stage.write("src/morning_read/prefs/state.py", "one\n")
    stage.commit("a reader")
    stage.freeze()
    stage.add_later()
    stage.wide(world, stage.changes)
    stage.commit("wide")
    assert stage.problems == []
    stage.write("src/morning_read/prefs/state.py", "two\n")
    assert (
        len(stage.problems) == 1
        and "made from other versions of src/morning_read/prefs/state.py" in stage.problems[0]
    )
    stage.commit("the reader changes after the effects are known")
    assert any(p.startswith("src/morning_read/prefs changed after") for p in stage.problems)


def test_the_order_in_history_holds_for_a_second_freeze(stage: Stage) -> None:
    """The owner overrules a closed file after the first self-test, by the documented steps."""

    def order() -> list[str]:
        return selftest.out_of_order(stage.root, stage.changes)

    def step(name: str, text: str) -> None:
        stage.write(name, text)
        stage.commit(name)

    assert order() == ["reports/wide.json is not committed"]
    stage.freeze()
    stage.add_later()
    step(selftest.WIDE, "wide 1")
    assert order() == ["reports/selftest.json is not committed"]
    step(selftest.SELFTEST, "verdicts 1")
    assert order() == []

    step("evals/score.py", "overruled\n")
    stage.freeze()
    assert len(freeze.entries(stage.root)) == 2
    for path in (stage.first / "later").glob("*.py"):
        path.unlink()
    for n in range(9):
        text = LATER.format(name=f"second-{n}", kind="harmful", effect=f"* 0.{n}")
        stage.write(f"evals/faults/later/second_{n}.py", text)
    stage.commit("nine new changes")
    later = [f"evals/faults/later/second_{n}.py" for n in range(9)]
    assert freeze.not_after_freeze(stage.root, later) == []
    assert len(order()) == 9  # the reports of the first round are older than the new changes
    step(selftest.WIDE, "wide 2")
    assert order() == ["reports/wide.json was not committed before reports/selftest.json"]
    step(selftest.SELFTEST, "verdicts 2")
    assert order() == []
    step(selftest.WIDE, "wide 3, made after the verdicts were known")
    assert order() == ["reports/wide.json was not committed before reports/selftest.json"]


def test_a_self_test_without_its_line_in_the_record_is_found(stage: Stage) -> None:
    """A report that no scored run wrote, or one from before the wide panel it names."""

    def line(policy: str, commit: str) -> str:
        return json.dumps(
            {"date": AT, "commit": commit, "policy": policy, "label_source": "code", "reason": "x"}
        )

    def step(name: str, text: str) -> str:
        stage.write(name, text)
        stage.commit(name)
        made = freeze.last_commit(stage.root, name)
        assert made is not None
        return made[:7]

    def missing() -> bool:
        return selftest.unrecorded(stage.root) != []

    early = step("notes.txt", "before the wide panel")
    wide = step(selftest.WIDE, "wide")
    step(selftest.SELFTEST, "written by hand")
    assert missing()
    stage.write(str(PANEL_USE), line("base", wide) + "\n")
    stage.commit("a line added later than the report")
    assert missing()
    for policy, commit, wrong in [("none", wide, True), ("base", early, True), ("base", wide, False)]:  # fmt: skip
        stage.write(str(PANEL_USE), line(policy, commit) + "\n")
        step(selftest.SELFTEST, f"{policy} {commit}")
        assert missing() is wrong, (policy, commit)


def test_later_changes_written_before_the_freeze_do_not_count(
    stage: Stage, world: pipeline.World
) -> None:
    stage.add_later()
    stage.freeze()
    stage.wide(world, stage.changes)
    stage.commit("wide")
    assert len(stage.problems) == 9
    assert all("did not enter history after the freeze" in problem for problem in stage.problems)


def test_the_scored_run_writes_the_report_and_one_line(
    stage: Stage,
    world: pipeline.World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(selftest, "load_settings", lambda: stage.settings)
    monkeypatch.setattr(selftest, "registry", lambda: stage.changes)
    asked: list[Any] = []

    def invented(settings: Settings, splits: Any) -> pipeline.World:
        asked.append(splits)
        return world

    monkeypatch.setattr(pipeline, "load_world", invented)
    command = ["run", "--date", "2026-12-29"]
    assert selftest.main(command) == 1  # not frozen yet
    assert not asked and not (stage.root / selftest.SELFTEST).exists()

    stage.freeze()
    stage.add_later()
    stage.wide(world, stage.changes)
    stage.commit("wide")
    capsys.readouterr()
    assert selftest.main(command) == 0
    out = capsys.readouterr().out
    assert asked == [("calibrate", "evaluate")]
    report = SelfTest.model_validate_json((stage.root / selftest.SELFTEST).read_text("utf-8"))
    assert report.freeze == 1 and len(report.changes) == 18
    assert (report.n_harmful, report.n_harmless) == (12, 6)
    assert [c.id for c in report.changes] == sorted(c.id for c in stage.changes)
    assert sum(c.after_freeze for c in report.changes) == 9
    assert out.count("PASS  ") + out.count("MISSED  ") == 3
    assert report.scored.input_hashes == inputs.hashes(stage.root, inputs.SELFTEST_INPUTS)
    lam = pipeline.calibrate(world, "base")
    assert report.scored.thresholds["code"].risk == {"0.10": lam}
    assert inputs.stale(stage.root) == []
    assert selftest.verdicts(stage.settings, stage.changes) == report  # what m6b repeats
    [line] = (stage.root / PANEL_USE).read_text("utf-8").splitlines()
    use = json.loads(line)
    assert (use["date"], use["policy"], use["label_source"]) == ("2026-12-29", "base", "code")


def test_a_missed_target_still_exits_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(selftest, "registry", lambda: FIRST_NINE)  # six harmful cannot give nine
    before = (REAL.root / PANEL_USE).read_bytes()
    out = tmp_path / "rehearsal.json"
    assert selftest.main(["run", "--split", "invented", "--out", str(out)]) == 0
    assert "MISSED" in capsys.readouterr().out
    report = json.loads(out.read_text("utf-8"))
    assert report["rehearsal"] == "invented" and len(report["changes"]) == 9
    with pytest.raises(ValueError):
        SelfTest.model_validate(report)  # it can never pass for the report
    assert (REAL.root / PANEL_USE).read_bytes() == before


@pytest.mark.parametrize(
    "command",
    [
        ["run"],
        ["run", "--date", "2026-12-29", "--out", "x.json"],
        ["run", "--split", "dev"],
        ["run", "--split", "dev", "--out", str(REAL.reports / "selftest.json")],
        ["wide"],
        ["power"],
        ["wide", "--out", str(REAL.reports / "wide.json")],
        ["power", "--out", str(REAL.reports / "elsewhere.json")],
    ],
    ids=lambda command: " ".join(command).replace(str(REAL.root), "."),
)
def test_commands_that_could_mislead_are_refused(
    command: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*args: Any, **given: Any) -> Any:
        raise AssertionError("nobody may be loaded")

    monkeypatch.setattr(pipeline, "load_world", never)
    monkeypatch.setenv("MR_FAST", "1")  # reduced counts are no report
    with pytest.raises(SystemExit) as stopped:
        selftest.main(command)
    assert stopped.value.code == 2


def test_the_first_nine_are_the_modules_beside_the_registry() -> None:
    assert all(change.path.parent == FIRST for change in FIRST_NINE)
