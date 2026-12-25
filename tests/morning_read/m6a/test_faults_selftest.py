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

from evals import freeze, pipeline, selftest
from evals.faults import FIRST, Planted, registry
from evals.panel_use import PANEL_USE
from morning_read import stats
from morning_read.config import Settings, load_settings
from morning_read.schemas import MetricRow, SelfTest, Simulation, WideChange, WidePanel

from .test_faults_freeze import AT, Repo

REAL = load_settings({})
FIRST_NINE = tuple(change for change in registry() if not change.after_freeze)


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
    table = selftest.wide_report(world, FIRST_NINE, lam, draws=200)
    assert WidePanel.model_validate(table.row()) == table
    assert [row.id for row in table.changes] == sorted(change.id for change in FIRST_NINE)
    for change, row in zip(FIRST_NINE, table.changes, strict=True):
        pair = selftest.plant(world, change, lam)
        [version] = pipeline.compare_runs(world, pair.old, pair.new, draws=200).versions
        assert row.d_bad.value == pytest.approx(version.d_bad.estimate, abs=1e-6)
        assert row.d_good.value == pytest.approx(version.d_good.estimate, abs=1e-6)
        assert row.d_bad.n == len(world.ids()) and row.d_bad.label_source == "code"
    assert selftest.wide_report(world, FIRST_NINE, lam, draws=200) == table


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
        table = selftest.wide_report(world, changes, 0.2, draws=50)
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
        "evals/faults changed after reports/wide.json was committed: compute it again"
    ]
    stage.write("evals/score.py", "opened again\n")
    assert "evals/score.py is not as it was frozen" in stage.problems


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
    ],
    ids=" ".join,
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
