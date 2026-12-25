"""A posting removed after a scored run: the scored risk model and variances are kept.

It is the only case in which they may differ from a fresh fit (the owner's decision on audit 2
finding 116). These copies hold invented files and a history of their own. Scored runs are only
recorded in them, never made.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from evals.panel_use import NO_POLICY, PANEL_USE, add_line
from morning_read.config import Settings, load_settings
from morning_read.schemas import PanelUse

from ._fresh import REMOVALS, assert_fresh

NAME = Path("policies") / "risk@1.json"


def git(settings: Settings, *args: str) -> str:
    who = [
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "-c",
        "commit.gpgsign=false",
    ]
    done = subprocess.run(
        ["git", "-C", str(settings.root), *who, *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def commit(settings: Settings) -> None:
    git(settings, "add", "-A")
    git(settings, "commit", "-q", "-m", "a step")


def record_run(settings: Settings, policy: str = "base") -> None:
    at = git(settings, "rev-parse", "--short=7", "HEAD")
    use = PanelUse(
        date="2027-01-10", commit=at, policy=policy, label_source="code", reason="a test"
    )
    add_line(settings.root, use)
    commit(settings)


def remove(settings: Settings, number: int) -> None:
    with (settings.root / REMOVALS).open("a", encoding="utf-8") as file:
        row = {"opening_id": f"invented:board:{number}", "removed_at": "2027-01-10"}
        file.write(json.dumps(row) + "\n")
    commit(settings)


def store(settings: Settings, text: str) -> None:
    (settings.root / NAME).write_text(text, encoding="utf-8")
    commit(settings)


def check(settings: Settings, *, kept: bool) -> None:
    """A fresh fit would give "refitted"."""
    assert_fresh(settings, NAME, lambda: "refitted", kept=kept)


@pytest.fixture
def copy(tmp_path: Path) -> Settings:
    settings = load_settings({"MR_ROOT": str(tmp_path)})
    for name in (Path(REMOVALS), PANEL_USE, NAME):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("", encoding="utf-8")
    git(settings, "init", "-q")
    store(settings, "scored")
    return settings


def test_without_a_removal_a_stale_file_fails(copy: Settings) -> None:
    record_run(copy)
    with pytest.raises(AssertionError):
        check(copy, kept=False)
    with pytest.raises(AssertionError, match="no posting was removed"):
        check(copy, kept=True)


def test_after_a_scored_run_the_scored_file_is_kept(copy: Settings) -> None:
    record_run(copy)
    remove(copy, 1)
    check(copy, kept=True)
    record_run(copy)  # the renewed report
    check(copy, kept=True)
    remove(copy, 2)
    check(copy, kept=True)


def test_a_refit_after_the_removal_fails_even_when_scored_again(copy: Settings) -> None:
    record_run(copy)
    remove(copy, 1)
    store(copy, "refitted")
    with pytest.raises(AssertionError):
        check(copy, kept=True)
    record_run(copy)
    with pytest.raises(AssertionError):
        check(copy, kept=True)


def test_a_removal_before_any_scored_run_is_no_excuse(copy: Settings) -> None:
    record_run(copy, NO_POLICY)  # readings were scored, and no matching policy
    remove(copy, 1)
    with pytest.raises(AssertionError, match="no posting was removed"):
        check(copy, kept=True)
    store(copy, "refitted")
    record_run(copy)
    check(copy, kept=False)
    with pytest.raises(AssertionError, match="no posting was removed"):
        check(copy, kept=True)


def test_a_scored_commit_missing_from_the_history_is_an_error(copy: Settings) -> None:
    use = PanelUse(
        date="2027-01-10", commit="0000000", policy="base", label_source="code", reason="lost"
    )
    add_line(copy.root, use)
    remove(copy, 1)
    with pytest.raises(subprocess.CalledProcessError):
        check(copy, kept=True)
