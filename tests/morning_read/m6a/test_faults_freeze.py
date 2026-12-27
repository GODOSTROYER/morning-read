"""The freeze tool, on a git repository made for the test."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from evals import freeze
from evals.panel_use import Uncommitted

from ._engine_world import ROOT

AT = "2026-12-28"


class Repo:
    """A small git repository with invented closed files."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q")
        for name in freeze.CLOSED:
            self.write(name, f"content of {name}\n")
        self.commit("closed files")

    def git(self, *args: str) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]  # fmt: skip
        done = subprocess.run(["git", "-C", str(self.root), *who, *args], capture_output=True, text=True, check=True)  # fmt: skip
        return done.stdout

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


def test_the_closed_files_are_those_of_the_plan() -> None:
    plan = (ROOT / "docs" / "EVAL_PLAN.md").read_text("utf-8")
    line = next(x for x in plan.splitlines() if x.startswith("**The freeze.**"))
    named = line[line.index("closed file:") : line.index("Tests compare")]
    assert {part for part in named.split("`")[1::2]} == {
        name if name.startswith("evals/") else Path(name).stem for name in freeze.CLOSED
    }
    assert all((ROOT / name).is_file() for name in freeze.CLOSED)


def test_an_entry_holds_every_hash_and_its_date(repo: Repo) -> None:
    assert freeze.entries(repo.root) == []
    entry = freeze.add_entry(repo.root, at=AT, reason="M6a passed")
    [row] = json.loads((repo.root / freeze.FROZEN).read_text("utf-8"))
    assert row == {"freeze": 1, "at": AT, "reason": "M6a passed", "files": freeze.hashes(repo.root)}
    assert freeze.entries(repo.root) == [entry] and freeze.changed(repo.root) == []


def test_a_fix_needs_a_commit_and_gives_a_new_number(repo: Repo) -> None:
    freeze.add_entry(repo.root, at=AT, reason="M6a passed")
    repo.commit("freeze")
    with pytest.raises(freeze.NothingToFreeze):
        freeze.add_entry(repo.root, at=AT, reason="again")
    repo.write("evals/score.py", "fixed\n")
    assert freeze.changed(repo.root) == ["evals/score.py"]
    with pytest.raises(Uncommitted):
        freeze.add_entry(repo.root, at=AT, reason="a fix")
    repo.commit("fix")
    freeze.add_entry(repo.root, at=AT, reason="a fix")
    first, second = freeze.entries(repo.root)
    assert (first.freeze, second.freeze) == (1, 2) and freeze.changed(repo.root) == []
    assert first.files["evals/score.py"] != second.files["evals/score.py"]


def test_only_files_added_after_the_newest_entry_are_later(repo: Repo) -> None:
    repo.write("early.py", "1")
    repo.commit("early")
    assert freeze.not_after_freeze(repo.root, ["early.py"]) == ["early.py"]  # nothing is frozen
    freeze.add_entry(repo.root, at=AT, reason="M6a passed")
    repo.write("same.py", "1")
    repo.commit("the freeze, with another file")
    repo.write("later.py", "1")
    repo.commit("later")
    repo.write("early.py", "2")
    repo.commit("an edit does not make a file later")
    repo.write("loose.py", "1")
    names = ["early.py", "same.py", "later.py", "loose.py"]
    assert freeze.not_after_freeze(repo.root, names) == ["early.py", "same.py", "loose.py"]
    repo.write("evals/score.py", "fixed\n")
    repo.commit("fix")
    freeze.add_entry(repo.root, at=AT, reason="a fix")
    repo.commit("second freeze")
    assert freeze.not_after_freeze(repo.root, ["later.py"]) == ["later.py"]  # nine new ones are due
