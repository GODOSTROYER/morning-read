"""Starting from nothing: `make demo` in a fresh clone, and what the image is given."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from ._page import assert_ranked
from .conftest import ROOT, build_demo_database, free_port, wait_for

PAGES = ("/", "/morning/p0001", "/changes", "/changes/mornings", "/limits", "/healthz")
DOCKERFILE = (ROOT / "Dockerfile").read_text("utf-8")


def given(stage: str) -> list[str]:
    """What a stage copies, by path from the root of the repository."""
    lines = re.findall(r"^COPY (?:--from=build )?(.+) \./\S+$", stage, re.M)
    patterns = [name.removeprefix("/app/") for line in lines for name in line.split()]
    return [name for name in patterns if not name.endswith("*") or list(ROOT.glob(name))]


def assert_all_pages(url: str) -> None:
    for path in PAGES:
        response = httpx.get(url + path, trust_env=False, timeout=30)
        assert response.status_code == 200, path
        assert_ranked(path, response.text)


def stop_all(process: subprocess.Popen[str]) -> None:
    """`make` and the server it started. Windows has no process groups to signal."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGTERM)


def test_make_demo_works_from_a_fresh_clone(clone: Path) -> None:
    """The committed files and the package cache are all it has. Nothing is fetched."""
    if os.environ.get("MR_FAST") == "1":
        pytest.skip("belongs to `make r1`")
    port = free_port()
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "MR_ROOT")}
    process = subprocess.Popen(
        ["make", "demo", "UV=uv --offline", f"PORT={port}"], cwd=clone, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
    )  # fmt: skip
    try:
        wait_for(f"http://127.0.0.1:{port}", process, 100)
        assert_all_pages(f"http://127.0.0.1:{port}")
    finally:
        if process.poll() is None:
            stop_all(process)
        process.communicate(timeout=20)
    left = subprocess.run(["git", "status", "--short"], cwd=clone, capture_output=True, text=True)
    assert not left.stdout, "make demo changed a tracked file"


def test_the_files_of_the_image_are_enough_and_hold_no_answers(tmp_path: Path) -> None:
    """The last stage of the Dockerfile, laid out in a folder and started without the rest."""
    last = DOCKERFILE.split("\nFROM ")[-1]
    names = [name for name in given(last) if name != ".venv"]
    assert "src" in names and not [n for n in names if n.startswith(("evals", "fixtures"))]
    built = "data/build/morning.sqlite"
    for name in names:
        source, target = ROOT / name, tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if name == built:
            build_demo_database(target)
        elif source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("private", "__pycache__"))
        else:
            shutil.copy(source, target)
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "morning_read.web", "--port", str(port)], cwd=tmp_path,
        env={"PYTHONPATH": str(tmp_path / "src"), "PATH": "/usr/bin:/bin"}
        | {name: os.environ[name] for name in ("SYSTEMROOT",) if name in os.environ},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )  # fmt: skip
    try:
        wait_for(f"http://127.0.0.1:{port}", process, 60)
        assert_all_pages(f"http://127.0.0.1:{port}")
    finally:
        process.terminate()
        process.communicate(timeout=20)


def test_the_image_is_built_from_named_folders_only() -> None:
    lines = [
        line
        for line in (ROOT / ".dockerignore").read_text("utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    assert lines[0] == "*"
    allowed = {line[1:] for line in lines if line.startswith("!")}
    first = DOCKERFILE.split("\nFROM ")[1]
    copied = set(re.findall(r"^COPY (?!--from)(.+) \./\S*$", first, re.M))
    wanted = {name for names in copied for name in names.split()}
    assert {name.split("/")[0] for name in allowed} == wanted | {"NOTICE"}
    for name in allowed:
        tracked = subprocess.run(
            ["git", "ls-files", name], cwd=ROOT, capture_output=True, text=True
        )
        assert tracked.stdout, f"{name} is not in the repository"
    for private in ("data/raw", "data/licensed", "data/build", "reports/private"):
        assert private in lines
