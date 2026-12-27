"""What the committed risk model and variances must equal: a fresh fit, with one exception."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from evals import inputs
from evals.panel_use import NO_POLICY, PANEL_USE
from morning_read.config import Settings


def _at(root: Path, commit: str, path: str) -> str:
    """A file as committed. An unknown commit or file is an error, never an excuse."""
    done = subprocess.run(
        ["git", "-C", str(root), "show", f"{commit}:{path}"], capture_output=True, check=True
    )
    return done.stdout.decode("utf-8")


def _ids(text: str) -> set[str]:
    return {json.loads(line)["opening_id"] for line in text.splitlines() if line}


def scored_before_removal(root: Path) -> str | None:
    """The last commit that a scored run used while a posting removed since was still there."""
    removed = _ids((root / inputs.REMOVALS).read_text("utf-8"))
    if not removed:
        return None
    uses = [json.loads(line) for line in (root / PANEL_USE).read_text("utf-8").splitlines()]
    scored = [use["commit"] for use in uses if use["policy"] != NO_POLICY]
    before = [one for one in scored if removed - _ids(_at(root, one, inputs.REMOVALS))]
    return before[-1] if before else None


def assert_fresh(settings: Settings, name: Path, fresh: Callable[[], str]) -> None:
    """The file is what the committed files give now. Only after a removal that followed a scored
    run must it be the scored one instead."""
    stored = (settings.root / name).read_text("utf-8")
    # Replacing the model also changes an input hash. That must never turn the
    # removal into permission to publish a new fit on the reduced corpus.
    previous = scored_before_removal(settings.root)
    if inputs.removed_after_scoring(settings.root):
        assert previous is not None, "no posting was removed after a scored run"
        assert stored == _at(settings.root, previous, name.as_posix())
    else:
        assert previous is None, "other inputs changed after scoring"
        assert stored == fresh()
