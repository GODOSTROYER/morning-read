"""A posting removed after a scored run: the scored risk model and variances are kept.

It is the only case in which they may differ from a fresh fit (the owner's decision on audit 2
finding 116). `evals.inputs.removed_after_scoring` recognises it. These copies hold invented files
and a history of their own. Scored runs are only recorded in them, never made.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from evals import inputs, pipeline, variances
from evals.panel_use import NO_POLICY, PANEL_USE, add_line
from morning_read.config import Settings, load_settings
from morning_read.schemas import PanelUse

from ._fresh import assert_fresh

OPENINGS = "data/frozen/openings.jsonl"
FITTED = (pipeline.RISK_MODEL, pipeline.VARIANCES)


def git(settings: Settings, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    done = subprocess.run(
        ["git", "-C", str(settings.root), *who, *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def write(settings: Settings, name: str | Path, text: str) -> None:
    path = settings.root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def commit(settings: Settings) -> None:
    git(settings, "add", "-A")
    git(settings, "commit", "-q", "-m", "a step")


def store(settings: Settings, text: str) -> None:
    for name in FITTED:
        write(settings, name, text)
    commit(settings)


def record_run(settings: Settings, policy: str = "base", at: str | None = None) -> None:
    """What a scored run leaves behind: its line, and a self-test with the hashes of its inputs."""
    use = PanelUse(
        date="2027-01-10",
        commit=at or git(settings, "rev-parse", "--short=7", "HEAD"),
        policy=policy,
        label_source="code",
        reason="a test",
    )
    add_line(settings.root, use)
    if policy != NO_POLICY:
        hashes = inputs.hashes(settings.root, inputs.SELFTEST_INPUTS)
        write(settings, inputs.SELFTEST, json.dumps({"scored": {"input_hashes": hashes}}))
    commit(settings)


def remove(settings: Settings, number: int) -> None:
    """The two edits of `mr remove` that matter here."""
    path = settings.root / inputs.REMOVALS
    row = {"opening_id": f"invented:board:{number}", "removed_at": "2027-01-10"}
    write(settings, inputs.REMOVALS, path.read_text("utf-8") + json.dumps(row) + "\n")
    left = (settings.root / OPENINGS).read_text("utf-8").splitlines(keepends=True)[1:]
    write(settings, OPENINGS, "".join(left))
    commit(settings)


def check(settings: Settings, name: Path) -> None:
    """A fresh fit would give "refitted"."""
    assert_fresh(settings, name, lambda: "refitted")


@pytest.fixture
def copy(tmp_path: Path) -> Settings:
    settings = load_settings({"MR_ROOT": str(tmp_path)})
    write(settings, inputs.REMOVALS, "")
    write(settings, PANEL_USE, "")
    write(settings, OPENINGS, "one\ntwo\nthree\n")
    write(settings, "src/morning_read/engine.py", "code\n")
    git(settings, "init", "-q")
    store(settings, "scored")
    return settings


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_after_a_scored_run_the_scored_file_is_kept(copy: Settings, name: Path) -> None:
    record_run(copy)
    remove(copy, 1)
    check(copy, name)
    remove(copy, 2)
    check(copy, name)


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_without_a_removal_a_stale_file_fails(copy: Settings, name: Path) -> None:
    record_run(copy)
    with pytest.raises(AssertionError):
        check(copy, name)


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_a_removal_before_any_scored_run_needs_a_refit(copy: Settings, name: Path) -> None:
    record_run(copy, NO_POLICY)  # readings were scored, and no matching policy
    remove(copy, 1)
    with pytest.raises(AssertionError):
        check(copy, name)
    store(copy, "refitted")
    record_run(copy)
    check(copy, name)


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_a_removal_excuses_no_other_change(copy: Settings, name: Path) -> None:
    record_run(copy)
    remove(copy, 1)
    write(copy, "src/morning_read/engine.py", "changed code\n")
    with pytest.raises(AssertionError):
        check(copy, name)


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_a_kept_file_that_was_edited_fails(copy: Settings, name: Path) -> None:
    """The variances are no input of the self-test, so only the comparison with the scored
    commit sees an edit of them."""
    record_run(copy)
    remove(copy, 1)
    write(copy, name, "edited")
    with pytest.raises(AssertionError):
        check(copy, name)


def test_a_scored_commit_missing_from_the_history_is_an_error(copy: Settings) -> None:
    record_run(copy, at="0000000")
    remove(copy, 1)
    with pytest.raises(subprocess.CalledProcessError):
        check(copy, pipeline.VARIANCES)


COMMANDS = {"fit-risk": pipeline.RISK_MODEL, "variances": pipeline.VARIANCES}


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_a_refit_after_a_removal_after_scoring_fails(copy: Settings, name: Path) -> None:
    """A new fit would move a threshold after results were seen, so it is not excused even
    though it equals a fresh fit."""
    record_run(copy)
    remove(copy, 1)
    write(copy, name, "refitted")
    commit(copy)
    with pytest.raises(AssertionError):
        check(copy, name)


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_the_file_kept_is_that_of_the_last_scored_run(copy: Settings, name: Path) -> None:
    record_run(copy)
    store(copy, "scored again")
    record_run(copy)
    remove(copy, 1)
    check(copy, name)
    write(copy, name, "scored")  # the file of the first scored run
    commit(copy)
    with pytest.raises(AssertionError):
        check(copy, name)


@pytest.mark.parametrize("name", FITTED, ids=str)
def test_an_edit_committed_before_the_removal_fails(copy: Settings, name: Path) -> None:
    record_run(copy)
    write(copy, name, "edited")
    commit(copy)
    remove(copy, 1)
    with pytest.raises(AssertionError):
        check(copy, name)


class _Fitted:
    def to_json(self) -> str:
        return "refitted"


def _stub_fits(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    """Both commands on the copy, with fits that say "refitted" instead of real ones."""
    monkeypatch.setenv("MR_ROOT", str(settings.root))
    monkeypatch.setattr(pipeline, "fresh_risk_model", lambda _settings: _Fitted())
    monkeypatch.setattr(pipeline, "load_world", lambda _settings: None)
    monkeypatch.setattr(variances, "measure", lambda _world: {})
    monkeypatch.setattr(variances, "to_json", lambda _measured: "refitted")


@pytest.mark.parametrize("command", sorted(COMMANDS))
def test_the_fit_commands_keep_the_scored_files_after_a_removal(
    copy: Settings, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _stub_fits(monkeypatch, copy)
    record_run(copy)
    remove(copy, 1)
    with pytest.raises(SystemExit, match="removed after a scored run"):
        pipeline.main([command])
    for fitted in FITTED:
        with pytest.raises(SystemExit, match="removed after a scored run"):
            pipeline.main([command, "--out", str(copy.root / fitted)])
    assert (copy.root / COMMANDS[command]).read_text("utf-8") == "scored"
    check(copy, COMMANDS[command])
    out = copy.root / "scratch" / "fit.json"  # to look at, never the committed path
    pipeline.main([command, "--out", str(out)])
    assert out.read_text("utf-8") == "refitted"
    assert (copy.root / COMMANDS[command]).read_text("utf-8") == "scored"


@pytest.mark.parametrize("command", sorted(COMMANDS))
def test_before_any_scored_run_the_fit_commands_write(
    copy: Settings, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _stub_fits(monkeypatch, copy)
    record_run(copy, NO_POLICY)  # readings only
    remove(copy, 1)
    pipeline.main([command])
    assert (copy.root / COMMANDS[command]).read_text("utf-8") == "refitted"
    check(copy, COMMANDS[command])


@pytest.mark.parametrize("command", sorted(COMMANDS))
def test_an_extra_edit_never_reopens_a_scored_fit(
    copy: Settings, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _stub_fits(monkeypatch, copy)
    record_run(copy)
    remove(copy, 1)
    write(copy, "src/morning_read/engine.py", "other code")
    assert inputs.stale(copy.root)
    with pytest.raises(SystemExit, match="removed after a scored run"):
        pipeline.main([command])
    assert (copy.root / COMMANDS[command]).read_text("utf-8") == "scored"
