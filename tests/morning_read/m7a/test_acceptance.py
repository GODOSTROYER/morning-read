"""`make m7a` is the acceptance of the headline: a test that waits for a file is not a pass."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

CONFTEST = Path(__file__).with_name("conftest.py")
WAITING = "the judge has not answered yet"


@pytest.fixture
def suite(tmp_path: Path) -> Path:
    """A project folder whose m7a tests are the rule in `conftest.py` and one passing test."""
    folder = tmp_path / "tests" / "suite" / "m7a"
    folder.mkdir(parents=True)
    (folder / "conftest.py").write_text(CONFTEST.read_text("utf-8"), "utf-8")
    (folder / "test_one.py").write_text("def test_one(): pass\n", "utf-8")
    return folder


def skip(folder: Path, reason: str) -> None:
    body = f"import pytest\ndef test_two(): pytest.skip({reason!r})\n"
    (folder / "test_two.py").write_text(body, "utf-8")


def report(folder: Path, reason: str | None, status: str = "not_run", source: str = "full") -> None:
    path = folder.parents[2] / "reports" / "report.json"
    path.parent.mkdir(exist_ok=True)
    row = {"id": "d_bad", "label_source": source, "status": status, "reason": reason}
    path.write_text(json.dumps({"metrics": [row]}), "utf-8")


def run(target: Path) -> tuple[int, str]:
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(target)]
    done = subprocess.run(command, cwd=target.parent, capture_output=True, text=True)
    return done.returncode, done.stdout


def test_this_folder_alone_fails_while_a_test_waits(suite: Path) -> None:
    assert run(suite)[0] == 0
    skip(suite, WAITING)
    code, shown = run(suite)
    assert code == 1 and "M7a is not done" in shown and WAITING in shown
    assert run(suite.parent)[0] == 0, "`make check` runs several folders and only shows a skip"


@pytest.mark.parametrize(
    "reason",
    [
        "no full posting text on this disk",
        "the cap was reached, so lower coverage is accepted",
        "a posting was removed later, so other jobs are sent; the gaps are published",
    ],
)
def test_a_skip_that_waits_for_nothing_is_allowed(suite: Path, reason: str) -> None:
    source = CONFTEST.with_name("test_judge_plan.py").read_text("utf-8")
    assert f'pytest.skip("{reason}")' in source
    skip(suite, reason)
    assert run(suite)[0] == 0


def test_judging_that_the_report_gives_a_reason_for_is_not_waited_for(suite: Path) -> None:
    """MILESTONES M7: a value, or an explicit `not_run` with a reason. "Not yet" is no reason."""
    skip(suite, WAITING)
    report(suite, "the postings are invented, so nothing can be said about real ones")
    assert run(suite)[0] == 0
    for reason in ("not yet run", "not yet run; human labels 0 of 240 planned", "", None):
        report(suite, reason)
        assert run(suite)[0] == 1, reason
    report(suite, "a reason", status="ok")
    assert run(suite)[0] == 1
    report(suite, "a reason", source="code")
    assert run(suite)[0] == 1
    report(suite, "a reason")
    skip(suite, "a file of the corpus is missing")
    assert run(suite)[0] == 1, "the reason in the report covers judging only"
