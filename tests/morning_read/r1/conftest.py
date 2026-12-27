"""The release pages, including invented reports for all three judge-quality outcomes.

`invented` is an invented corpus, invented people and an invented report, served from this process.
`committed` is what a visitor gets: the database from committed files, served by the same command
as `make demo`. If `MR_R1_URL` is set, it is whatever answers there, such as the container in CI.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from evals import build_judge_labels, build_labels
from morning_read import build_db
from morning_read.config import Settings
from morning_read.web import evidence
from morning_read.web.app import create_app
from morning_read.web.demo import Demo
from morning_read.web.report import Report

from . import _world

ROOT = Path(__file__).resolve().parents[3]
REPORT = Path(os.environ.get("MR_REPORT") or ROOT / "reports" / "report.json")


@dataclass(frozen=True)
class Site:
    name: str
    url: str
    report: dict[str, Any] | None
    """The report behind the pages, as written. None if there is none."""
    evidence: dict[str, Any]
    """Other files of published measurements, by name."""

    def get(self, path: str) -> httpx.Response:
        return httpx.get(self.url + path, trust_env=False, timeout=30)


@contextmanager
def serve(demo: Demo, **given: Any) -> Iterator[str]:
    """The app in a thread, on a free port of this machine."""
    held = socket.socket()
    held.bind(("127.0.0.1", 0))
    app = create_app(demo, **given)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [held]}, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the app did not start"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{held.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait_for(url: str, process: subprocess.Popen[str], seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if process.poll() is not None:
            raise AssertionError(f"the app stopped:\n{process.communicate()[0]}")
        try:
            if httpx.get(url + "/healthz", trust_env=False, timeout=5).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.2)
    process.kill()
    raise AssertionError(f"nothing answered at {url}:\n{process.communicate()[0]}")


@pytest.fixture(scope="session")
def invented_demo() -> Demo:
    return _world.demo()


@pytest.fixture(scope="session")
def invented(invented_demo: Demo) -> Iterator[Site]:
    with serve(invented_demo) as url:
        yield Site("invented", url, _world.report(invented_demo), _world.EVIDENCE)


def build_demo_database(database: Path) -> None:
    """Run the steps of `make demo` and the image build on the same temporary database."""
    settings = Settings(ROOT)
    build_db.build(settings, database)
    build_labels.build(settings, database)
    build_judge_labels.build(settings, database)


@pytest.fixture(scope="session")
def committed(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Site]:
    report = json.loads(REPORT.read_text("utf-8")) if REPORT.is_file() else None
    others = evidence.load(REPORT.parent)
    if given := os.environ.get("MR_R1_URL"):
        yield Site("committed", given.rstrip("/"), report, others)
        return
    database = tmp_path_factory.mktemp("web") / "morning.sqlite"
    build_demo_database(database)
    port = free_port()
    command = [sys.executable, "-m", "morning_read.web", "--port", str(port)]
    process = subprocess.Popen(
        [*command, "--database", str(database)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    try:
        wait_for(url, process, 60)
        yield Site("committed", url, report, others)
    finally:
        process.terminate()
        process.communicate(timeout=20)


@pytest.fixture(params=["invented", "committed"])
def site(request: pytest.FixtureRequest) -> Site:
    found: Site = request.getfixturevalue(request.param)
    return found


@pytest.fixture(
    scope="session", params=["invented", "committed", "full", "judge_error", "withheld"]
)
def result_site(request: pytest.FixtureRequest) -> Iterator[Site]:
    """The release sites, plus each invented model outcome whether or not one is committed."""
    if request.param in ("invented", "committed"):
        yield request.getfixturevalue(request.param)
        return
    demo = _world.demo(with_report=False, with_messages=False)
    data = _world.judged_report(demo, request.param)
    demo.report = Report.model_validate(data)
    demo.evidence = _world.EVIDENCE
    with serve(demo) as url:
        yield Site(request.param, url, data, demo.evidence)


@pytest.fixture(scope="session")
def browser() -> Iterator[Any]:
    """Chromium from `MR_CHROMIUM`, else the one of this machine, else Playwright's own."""
    if os.environ.get("MR_FAST") == "1":
        pytest.skip("browser tests belong to `make r1`")
    from playwright.sync_api import sync_playwright

    here = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "/nowhere") / "chromium"
    given = os.environ.get("MR_CHROMIUM") or (str(here) if here.is_file() else None)
    with sync_playwright() as playwright:
        found = playwright.chromium.launch(executable_path=given)
        yield found
        found.close()


@pytest.fixture(scope="session")
def clone(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The committed tree on its own, as someone who clones it has it."""
    assert shutil.which("git")
    folder = tmp_path_factory.mktemp("clone") / "morning-read"
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(folder)], check=True)
    return folder
