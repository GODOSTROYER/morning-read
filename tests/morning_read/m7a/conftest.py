"""`make m7a` fails while a test of the headline waits for something that is not there yet.

The rule of `../m6b/conftest.py`: a run of this folder alone ends with exit code 1 if a test
skipped, because a skip is not a pass. `make check`, which runs many folders, only shows it.
Two kinds of skip are allowed here. `ALLOWED` waits for nothing. `JUDGING` waits for the plan or
the judge, and is allowed once the committed report says why there is no judging: MILESTONES
accepts an explicit `not_run` with a reason, and "not yet run" is not one.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPORT = HERE.parents[2] / "reports" / "report.json"
ALLOWED = {
    "no full posting text on this disk",
    "the cap was reached, so lower coverage is accepted",
    "a posting was removed later, so other jobs are sent; the gaps are published",
}
JUDGING = {
    "the plan is drawn after the freeze",
    "the judge has not answered yet",
    "no planted pair is judged yet: judge packs of group 1 are open",
}
NOT_YET = "not yet run"  # as in evals/run.py
waiting: list[tuple[str, str]] = []


def _alone(config: pytest.Config) -> bool:
    given = [Path(str(arg).split("::")[0]) for arg in config.args]
    paths = [(config.invocation_params.dir / path).resolve() for path in given]
    return bool(paths) and all(path.is_relative_to(HERE) for path in paths)


def _judging_is_explained() -> bool:
    """Every result with a model's grades is `not_run` in the committed report, and says why."""
    if not REPORT.is_file():
        return False
    rows = json.loads(REPORT.read_text("utf-8"))["metrics"]
    judged = [row for row in rows if row["label_source"] == "full"]
    return bool(judged) and all(
        row["status"] == "not_run" and row["reason"] and not row["reason"].startswith(NOT_YET)
        for row in judged
    )


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if not report.skipped or "/m7a/" not in f"/{report.nodeid}":
        return
    said = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
    reason = said.removeprefix("Skipped: ")
    if reason in ALLOWED or (reason in JUDGING and _judging_is_explained()):
        return
    waiting.append((report.nodeid.split("/")[-1], reason))


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if waiting and exitstatus == 0 and _alone(session.config):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    if waiting and _alone(config):
        terminalreporter.write_line(f"M7a is not done: {len(waiting)} tests wait for something.")
        for name, reason in waiting:
            terminalreporter.write_line(f"  {name}: {reason}")
