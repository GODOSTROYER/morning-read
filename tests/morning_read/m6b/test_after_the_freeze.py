"""M6 part B (docs/MILESTONES.md): what was frozen, what came after it, and the self-test report."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from evals import freeze, inputs, selftest
from evals.faults import FIRST, LATER, Planted, registry
from evals.pipeline import load_rule
from morning_read.config import load_settings
from morning_read.schemas import SelfTest, Simulation

SETTINGS = load_settings({})
ROOT = SETTINGS.root


def need(*names: str) -> None:
    """Skip, and say which committed file is missing."""
    missing = [
        name
        for name in names
        if freeze.last_commit(ROOT, name) is None or not (ROOT / name).is_file()
    ]
    if missing:
        pytest.skip(f"not committed yet: {', '.join(missing)}")


def later() -> list[Planted]:
    found = [change for change in registry() if change.after_freeze]
    if not found:
        pytest.skip(f"not written yet: the nine changes in {LATER.relative_to(ROOT)}/")
    return found


def report() -> SelfTest:
    need(selftest.SELFTEST)
    return SelfTest.model_validate_json((ROOT / selftest.SELFTEST).read_text("utf-8"))


def path_of(change: Planted) -> str:
    return change.path.relative_to(ROOT).as_posix()


# --- the freeze ---


def test_closed_files_are_as_they_were_frozen() -> None:
    if not (ROOT / freeze.FROZEN).is_file():
        pytest.skip(f"does not exist yet: {freeze.FROZEN}")
    assert freeze.changed(ROOT) == []


def test_the_first_nine_were_written_before_the_freeze() -> None:
    need(freeze.FROZEN)
    first = [change for change in registry() if not change.after_freeze]
    assert Counter(change.kind for change in first) == {"harmful": 6, "harmless": 3}
    frozen = freeze.first_commit(ROOT, freeze.FROZEN)
    assert frozen is not None
    for change in first:
        # Not edited since either: a change is never touched after a result is seen.
        touched = freeze.last_commit(ROOT, path_of(change))
        assert change.path.parent == FIRST and touched is not None
        assert freeze.is_ancestor(ROOT, touched, frozen), change.id


def test_the_later_nine_were_added_after_the_freeze() -> None:
    changes = later()
    need(freeze.FROZEN)
    assert Counter(change.kind for change in changes) == {"harmful": 6, "harmless": 3}
    assert freeze.not_after_freeze(ROOT, [path_of(change) for change in changes]) == []


# --- the reports ---


def test_the_wide_panel_covers_every_change() -> None:
    later()
    need(selftest.WIDE)
    ids = [row.id for row in selftest.read_wide(ROOT).changes]
    assert ids == [change.id for change in registry()] and len(ids) == 18


def test_the_wide_panel_was_committed_before_the_self_test() -> None:
    need(selftest.WIDE, selftest.SELFTEST)
    # Also: no change was edited once its effect was known.
    assert selftest.out_of_order(ROOT, registry()) == []


def test_both_files_were_made_from_the_code_and_data_as_they_stand() -> None:
    """A fix in the engine after the self-test makes number 1 a result of another system."""
    if not any((ROOT / name).is_file() for name in (selftest.WIDE, selftest.SELFTEST)):
        pytest.skip(f"not written yet: {selftest.WIDE} and {selftest.SELFTEST}")
    assert inputs.stale(ROOT) == []


@pytest.mark.skipif(os.environ.get("MR_FAST") == "1", reason="make m6b repeats the 18 verdicts")
def test_the_verdicts_are_those_of_a_fresh_run() -> None:
    """The whole file again, compared with the committed one: a test, not a scored run."""
    need(freeze.FROZEN, selftest.WIDE)
    if inputs.removed_after_scoring(ROOT):
        # The scored system can no longer be built, and its verdicts stay (the owner's decision on
        # audit 2 finding 116). That nothing else differs is the test above.
        return
    assert selftest.verdicts(SETTINGS, registry()) == report()


@pytest.mark.skipif(os.environ.get("MR_FAST") == "1", reason="make m6b makes the table again")
def test_the_wide_panel_is_that_of_a_fresh_run() -> None:
    need(selftest.WIDE)
    if inputs.removed_after_scoring(ROOT):
        return  # as above
    assert selftest.wide(SETTINGS, registry()) == selftest.read_wide(ROOT)


def test_the_self_test_has_its_line_in_the_record() -> None:
    need(selftest.WIDE, selftest.SELFTEST)
    assert selftest.unrecorded(ROOT) == []


def test_the_self_test_reports_all_18_changes() -> None:
    found = report()
    assert found.freeze == freeze.entries(ROOT)[-1].freeze
    planted = {c.id: (c.kind, c.after_freeze) for c in registry()}
    assert {c.id: (c.kind, c.after_freeze) for c in found.changes} == planted
    assert len(found.changes) == 18
    rule = load_rule(SETTINGS)
    small = {row.id: selftest.small_effect(row, rule) for row in selftest.read_wide(ROOT).changes}
    assert {change.id: change.small_effect for change in found.changes} == small
    for change in found.changes:
        assert (change.rule_fired is not None) == (change.result == "BLOCK"), change.id


def test_the_three_counts_have_12_and_6_below_them() -> None:
    found = report()
    assert (found.n_harmful, found.n_harmless) == (12, 6)
    row = found.row()
    counted = selftest.counts(row["changes"])
    assert {name: row[name] for name in counted} == counted


def test_at_least_four_later_harmful_changes_break_no_rule() -> None:
    harmful = [c for c in report().changes if c.after_freeze and c.kind == "harmful"]
    assert len(harmful) == 6 and sum(not change.breaks_rule for change in harmful) >= 4


def test_power_by_change_covers_every_change() -> None:
    later()
    need(selftest.POWER)
    table = Simulation.model_validate_json((ROOT / selftest.POWER).read_text("utf-8"))
    assert [case.id for case in table.cases] == [change.id for change in registry()]
    assert table.panels == selftest.PANELS
    assert table.assumptions["people_per_panel"] == selftest.PANEL_SIZE


# --- the command ---


def test_the_command_exits_0_and_prints_pass_or_missed(tmp_path: Path) -> None:
    """On invented people, through the same scoring and printing as the scored run. A run that
    is sure to miss is in m6a (`test_a_missed_target_still_exits_0`)."""
    out = tmp_path / "rehearsal.json"
    done = subprocess.run(
        [sys.executable, "-m", "evals.selftest", "run", "--split", "invented", "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, env=dict(os.environ),
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    marks = [line.split()[0] for line in done.stdout.splitlines() if "target" in line]
    assert len(marks) == 3 and set(marks) <= {"PASS", "MISSED"}
    assert len(json.loads(out.read_text("utf-8"))["changes"]) == len(registry())


def test_this_folder_alone_fails_while_a_test_skips(tmp_path: Path) -> None:
    """The rule in `conftest.py`, on a copy with one skipping and one passing test."""
    folder = tmp_path / "suite" / "m6b"
    folder.mkdir(parents=True)
    conftest = Path(__file__).with_name("conftest.py").read_text("utf-8")
    (folder / "conftest.py").write_text(conftest, "utf-8")
    (folder / "test_one.py").write_text("def test_one(): pass\n", "utf-8")

    def code(target: Path) -> int:
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(target)]
        return subprocess.run(command, cwd=tmp_path, capture_output=True).returncode

    assert code(folder) == 0
    (folder / "test_two.py").write_text("import pytest\ndef test_two(): pytest.skip('no file')\n", "utf-8")  # fmt: skip
    assert code(folder) == 1
    assert code(folder.parent) == 0
