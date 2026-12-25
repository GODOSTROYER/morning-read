"""The record of every scored run on the evaluation people (docs/EVAL_PLAN.md section 1).

Each run adds one line, also a repeat of the same run: the count on /limits says how often
these people were looked at, not how many different reports there are. Rebuilding a report to
compare it with the committed file is a test, not a scored run, and adds nothing.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

from morning_read.model_client import canonical_json
from morning_read.schemas import PanelUse

PANEL_USE = Path("evals") / "panel_use.jsonl"
NO_POLICY = "none"
"""For a run that scores readings and applies no matching policy."""


class Uncommitted(Exception):
    """The code or data to be scored is not what the named commit holds."""


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def scored_commit(root: Path, inputs: Sequence[str]) -> str:
    """The current commit, provided that `inputs` are exactly as committed there."""
    changed = _git(root, "status", "--porcelain", "--untracked-files=all", "--", *inputs)
    if changed:
        raise Uncommitted(f"commit these before scoring evaluation people:\n{changed}")
    return _git(root, "rev-parse", "--short=7", "HEAD")


def add_line(root: Path, use: PanelUse) -> None:
    with (root / PANEL_USE).open("a", encoding="utf-8") as file:
        file.write(canonical_json(use.row()) + "\n")
