"""Run the full walkthrough on the release server as well as the two M8 test servers."""

from __future__ import annotations

import os
from typing import Any

import pytest
import yaml

from tests.morning_read.r1.conftest import ROOT, Site
from tests.morning_read.r1.conftest import committed as release

from . import test_browser

__all__ = ["release"]


def test_ci_runs_the_full_demo_in_the_container_network() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/r1.yml").read_text("utf-8"))
    commands = [step["run"] for step in workflow["jobs"]["container"]["steps"] if "run" in step]
    assert any("docker run " in command and "--network none" in command for command in commands)
    # The same namespace and URL used by R1. Keep the full 50 timing samples in M8.
    assert any(
        "nsenter " in command
        and "--net " in command
        and "MR_R1_URL=" in command
        and "make r1 m8" in command
        and "MR_FAST" not in command
        for command in commands
    )


@pytest.mark.browser
def test_walkthrough_on_the_release_server(browser: Any, release: Site) -> None:
    """The R1 fixture uses the running image in CI, the real server command elsewhere."""
    if url := os.environ.get("MR_R1_URL"):
        assert release.url == url.rstrip("/")
    assert release.get("/healthz").json()["status"] == "ok"
    test_browser.test_the_walkthrough(browser, release)


def test_container_checks_can_reach_the_commit_that_produced_the_report() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/r1.yml").read_text("utf-8"))
    steps = workflow["jobs"]["container"]["steps"]
    [checkout] = [s for s in steps if s.get("uses", "").startswith("actions/checkout@")]
    assert checkout.get("with", {}).get("fetch-depth") == 0
