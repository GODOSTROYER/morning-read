"""No JTH row or column name was ever committed outside the adapter, its tests and docs/."""

from __future__ import annotations

import csv
import io
import subprocess
from pathlib import Path

from tests.morning_read.m1.test_check_license import check_license, git

REPO = Path(__file__).resolve().parents[3]
FIXTURE = "tests/morning_read/m9/fixtures/jth_invented_40.csv"
DATA_TYPES = (".csv", ".tsv", ".json", ".jsonl", ".parquet", ".xlsx", ".zip", ".gz", ".sqlite")
SIGNATURE = "|".join(check_license.JTH_COLUMNS)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


def ever_named(repo: Path) -> set[str]:
    """Every path that, in any commit, gained or lost a line with a JTH column name."""
    return set(
        _git(
            repo, "log", "--all", "-m", "--no-renames", "--text", "-i", "-G", SIGNATURE,
            "--format=", "--name-only",
        ).splitlines()
    ) - {""}  # fmt: skip


def problems(repo: Path) -> list[str]:
    return sorted(
        path
        for path in ever_named(repo)
        if not check_license.MAY_NAME_JTH.match(path)
        or (path.endswith(DATA_TYPES) and path != FIXTURE)
    )


def test_history_holds_no_jth_columns_or_rows() -> None:
    assert problems(REPO) == []


def test_every_committed_version_of_the_fixture_is_invented() -> None:
    commits = _git(REPO, "log", "--all", "--format=%H", "--", FIXTURE).split()
    versions = [_git(REPO, "show", f"{commit}:{FIXTURE}") for commit in commits]
    for text in [*versions, (REPO / FIXTURE).read_text("utf-8")]:
        rows = list(csv.DictReader(io.StringIO(text)))
        assert len(rows) == 40
        assert all(r["candidate_id"].startswith("invented-") for r in rows)
        assert all(r["job_id"].startswith("invented-") for r in rows)


def test_the_scan_finds_planted_rows_that_were_deleted_later(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    planted = ["data/outcomes.csv", "tests/jth_real.csv"]
    for name in planted:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"id,{check_license.JTH_COLUMNS[0].upper()}\n1,x\n")
    git(tmp_path, "add", *planted)
    git(tmp_path, "commit", "-qm", "planted")
    git(tmp_path, "rm", "-q", *planted)
    git(tmp_path, "commit", "-qm", "gone")
    assert problems(tmp_path) == planted
