"""What the committed risk model and variances must equal: a fresh fit, with one exception."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from evals.panel_use import NO_POLICY, PANEL_USE
from morning_read.config import Settings

REMOVALS = "data/removals.jsonl"


def _at(root: Path, commit: str, path: str) -> str:
    """A file as committed. An unknown commit or file is an error, never an excuse."""
    done = subprocess.run(
        ["git", "-C", str(root), "show", f"{commit}:{path}"], capture_output=True, check=True
    )
    return done.stdout.decode("utf-8")


def _ids(text: str) -> set[str]:
    return {json.loads(line)["opening_id"] for line in text.splitlines() if line}


def scored_before_removal(root: Path) -> str:
    """The last commit that a scored run used while a posting removed since was still there."""
    removed = _ids((root / REMOVALS).read_text("utf-8"))
    uses = [json.loads(line) for line in (root / PANEL_USE).read_text("utf-8").splitlines()]
    scored = [use["commit"] for use in uses if use["policy"] != NO_POLICY]
    before = [one for one in scored if removed - _ids(_at(root, one, REMOVALS))]
    assert before, "no posting was removed after a scored run"
    return before[-1]


def assert_fresh(settings: Settings, name: Path, fresh: Callable[[], str], *, kept: bool) -> None:
    """`kept` says that a posting was removed after a scored run. Then the file must be the one
    that was scored. In every other case it must be what the committed files give now."""
    stored = (settings.root / name).read_text("utf-8")
    if kept:
        assert stored == _at(settings.root, scored_before_removal(settings.root), name.as_posix())
    else:
        assert stored == fresh()
