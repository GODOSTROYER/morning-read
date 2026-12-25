"""`make m6b` fails while any of its tests skips.

Each of these tests needs a file that arrives late: the freeze, the nine later changes, the wide
panel, the self-test. Until then it skips and names the file. A skip is not a pass, so a run of
this folder alone ends with exit code 1. In `make check`, which runs every folder, a skip here is
only shown.
"""

from __future__ import annotations

from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
skipped: list[str] = []


def _alone(config: pytest.Config) -> bool:
    given = [Path(str(arg).split("::")[0]) for arg in config.args]
    paths = [(config.invocation_params.dir / path).resolve() for path in given]
    return bool(paths) and all(path.is_relative_to(HERE) for path in paths)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.skipped and "/m6b/" in f"/{report.nodeid}":
        skipped.append(report.nodeid)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if skipped and exitstatus == 0 and _alone(session.config):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    if skipped and _alone(config):
        terminalreporter.write_line(
            f"M6b is not done: {len(skipped)} tests wait for a file that does not exist yet."
        )
