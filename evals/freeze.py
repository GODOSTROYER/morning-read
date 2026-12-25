"""The freeze: the closed files of the check and their hashes (docs/EVAL_PLAN.md section 5.7).

    python -m evals.freeze --reason "M6a passed" --at 2026-12-25

appends a numbered entry to `evals/GATE_FROZEN.json`. The closed files must be committed first.
A bug fix in a closed file needs a new entry, a note in docs/BUILD_LOG.md, and nine new changes
by another agent, because the later changes must come after the newest entry.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from evals.panel_use import Uncommitted, scored_commit
from morning_read.config import load_settings
from morning_read.corpus import file_hash
from morning_read.model_client import write_file
from morning_read.schemas import Freeze

FROZEN: Final = "evals/GATE_FROZEN.json"
CLOSED: Final = (
    "evals/fit_policy.md",
    "evals/reference_checks.py",
    "evals/score.py",
    "evals/verdict_rule.yaml",
    "src/morning_read/gate.py",
    "src/morning_read/replay.py",
    "src/morning_read/stats.py",
)


class NothingToFreeze(Exception):
    """No closed file differs from the newest entry."""


def entries(root: Path) -> list[Freeze]:
    """Every entry, oldest first. Empty while the file does not exist."""
    path = root / FROZEN
    if not path.is_file():
        return []
    found = [Freeze.model_validate(row) for row in json.loads(path.read_text("utf-8"))]
    if [entry.freeze for entry in found] != list(range(1, len(found) + 1)):
        raise ValueError(f"{FROZEN}: entries must be numbered from 1 in order")
    return found


def hashes(root: Path) -> dict[str, str]:
    return {name: file_hash(root / name) for name in CLOSED}


def changed(root: Path) -> list[str]:
    """Closed files that are not as the newest entry has them. None are closed before the first
    freeze, so a caller that needs one looks at `entries` too."""
    found = entries(root)
    if not found:
        return []
    latest = found[-1].files
    now = hashes(root)
    return sorted(name for name in latest.keys() | now.keys() if latest.get(name) != now.get(name))


def add_entry(root: Path, *, at: str, reason: str) -> Freeze:
    scored_commit(root, CLOSED)  # refuses if one of them is not committed as it stands
    found = entries(root)
    if found and not changed(root):
        raise NothingToFreeze(f"every closed file is as in freeze {found[-1].freeze}")
    entry = Freeze(freeze=len(found) + 1, at=at, reason=reason, files=hashes(root))
    rows = [one.row() for one in [*found, entry]]
    write_file(root / FROZEN, json.dumps(rows, indent=2, sort_keys=True) + "\n")
    return entry


# --------------------------------------------------------------------------------------
# Order in git history
# --------------------------------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def first_commit(root: Path, path: str) -> str | None:
    """The commit that added a file."""
    found = _git(root, "log", "--diff-filter=A", "--format=%H", "--reverse", "--", path)
    return found.split("\n")[0] or None


def last_commit(root: Path, path: str) -> str | None:
    """The newest commit that touched a file. For the freeze file, it added the newest entry."""
    return _git(root, "log", "-1", "--format=%H", "--", path) or None


def commits(root: Path, path: str) -> list[str]:
    """Every commit that touched a file, newest first."""
    return _git(root, "log", "--format=%H", "--", path).split()


def is_ancestor(root: Path, older: str, newer: str) -> bool:
    done = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", older, newer], capture_output=True
    )
    if done.returncode not in (0, 1):
        raise RuntimeError(done.stderr.decode())
    return done.returncode == 0


def not_after_freeze(root: Path, paths: Sequence[str]) -> list[str]:
    """Files that did not enter history after the newest freeze entry."""
    freeze = last_commit(root, FROZEN)
    late = []
    for path in paths:
        added = first_commit(root, path)
        if (
            freeze is None
            or added is None
            or added == freeze
            or not is_ancestor(root, freeze, added)
        ):
            late.append(path)
    return late


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.freeze")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--at", required=True, help="today's date, YYYY-MM-DD")
    given = parser.parse_args(argv)
    try:
        entry = add_entry(load_settings().root, at=given.at, reason=given.reason)
    except (NothingToFreeze, Uncommitted) as problem:
        print(problem)
        return 1
    print(f"freeze {entry.freeze}: {len(entry.files)} closed files in {FROZEN}. Commit it now.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
