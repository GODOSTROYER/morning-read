"""`make verify`: everything, from a clean state, with one line for each step at the end.

Run in a fresh clone after `make setup`. It needs no API key, and `tests/morning_read/r1/offline.py`
closes the network around it where the system allows that. Every milestone runs through its own
command, so a test that skips where that command calls a skip a failure is a failure here too.

A step that fails does not stop the others. The exit code is 1 if any step failed. A quality
target that prints MISSED is a result and fails nothing: only exit codes and the checks in this
file count.
"""

from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # for `evals`, which is imported only by the step that needs it
TESTS = Path("tests") / "morning_read"
SCANS = ("lint", "types", "check-license", "check-claims")
REPORTS = ("reports/report.json", "reports/report.md", "docs/RESULTS.md")
DEMO_WAIT = 600.0  # MILESTONES M9: /healthz answers within 10 minutes
# Left out of every step: keys, and settings that would make a run smaller or look elsewhere.
DROPPED = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "MR_FAST", "MR_MODEL_MODE", "MR_NETWORK_TESTS",
    "MR_REPORT", "MR_ROOT", "MAKEFLAGS", "MAKELEVEL", "MFLAGS",
)  # fmt: skip


class Failed(Exception):
    """A step that did not pass, with the reason in plain words."""


@dataclass(frozen=True)
class Step:
    name: str
    run: Callable[[], str]
    """Returns a short note for the summary, or raises."""


def environment() -> dict[str, str]:
    kept = {name: value for name, value in os.environ.items() if name not in DROPPED}
    return {**kept, "UV_OFFLINE": "1"}


def make(root: Path, target: str) -> str:
    """Runs one target and shows its output as it comes. The note is the count of tests."""
    process = subprocess.Popen(
        ["make", target], cwd=root, env=environment(), text=True, errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )  # fmt: skip
    note = ""
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="", flush=True)
        if re.search(r"\b\d+ (passed|failed|skipped|errors?)\b.* in [\d.]+s", line):
            note = line.strip(" =\n")
    if process.wait() != 0:
        raise Failed(f"exit code {process.returncode}" + (f"; {note}" if note else ""))
    return note


def git_status(root: Path) -> list[str]:
    done = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=root, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return done.stdout.splitlines()


def check_clean(root: Path, why: str) -> str:
    """Ignored files do not count: the demo and the tests rebuild what they need of them."""
    changed = git_status(root)
    if changed:
        more = f" and {len(changed) - 5} more" if len(changed) > 5 else ""
        raise Failed(f"{why}: {', '.join(line[3:] for line in changed[:5])}{more}")
    commit = ["git", "rev-parse", "--short", "HEAD"]
    done = subprocess.run(commit, cwd=root, capture_output=True, text=True, check=True)
    return f"commit {done.stdout.strip()}"


def folders(root: Path) -> list[str]:
    return sorted({path.parent.name for path in (root / TESTS).glob("*/test_*.py")})


def check_milestones(root: Path) -> str:
    """The build is not done while the Makefile leaves a milestone out of `make check`."""
    text = (root / "Makefile").read_text("utf-8")
    lists = {}
    for name in ("IN_CHECK", "BEING_BUILT"):
        line = re.search(rf"^{name} :=(.*)$", text, re.M)
        if line is None:
            raise Failed(f"the Makefile has no list called {name}")
        lists[name] = line[1].split()
    if lists["BEING_BUILT"]:
        raise Failed(f"still being built: {' '.join(lists['BEING_BUILT'])}")
    missing = [name for name in folders(root) if name not in lists["IN_CHECK"]]
    if missing:
        raise Failed(f"not in IN_CHECK: {' '.join(missing)}")
    return f"{len(lists['IN_CHECK'])} in the check"


def simulation_hashes(root: Path) -> dict[str, str]:
    """The files `make sim` writes, each with the hash of the inputs as they stand."""
    from evals import simulate

    found = {"reports/sim.json": simulate.input_hash(simulate.Settings())}
    measured = root / "evals" / "measured_variances.json"
    if measured.is_file():
        settings = simulate.Settings.load(measured)
        found["reports/power.json"] = simulate.input_hash(settings)
    return found


def check_simulations(root: Path, wanted: Mapping[str, str]) -> str:
    """Compares hashes only. The simulations themselves run in `make sim`. The wide panel and the
    self-test have a rule of their own, which says nothing while they do not exist."""
    from evals import inputs

    problems = inputs.stale(root)
    for name, digest in sorted(wanted.items()):
        path = root / name
        if not path.is_file():
            problems.append(f"{name} does not exist: run make sim")
        elif json.loads(path.read_text("utf-8")).get("input_hash") != digest:
            problems.append(f"{name} was made from other code or settings: run make sim")
    if problems:
        raise Failed("; ".join(problems))
    return f"{len(wanted)} file{'s' if len(wanted) != 1 else ''} made from the inputs as they stand"


def check_release(root: Path) -> str:
    """A reproducible pending report still lacks the scored release and its generated page."""
    for name in REPORTS:
        path = root / name
        if not path.is_file() or not path.read_bytes().strip():
            raise Failed(f"missing or empty release file: {name}")
    data = json.loads((root / "reports/report.json").read_text("utf-8"))
    if data.get("synthetic") or not (data.get("scored") or {}).get("input_hashes"):
        raise Failed("the report has no scored run on committed inputs")
    return "scored report and generated results present"


def check_report(root: Path) -> str:
    """`make report` gives the committed bytes, twice. The committed files are put back."""

    def read() -> dict[str, bytes | None]:
        paths = {name: root / name for name in REPORTS}
        return {name: p.read_bytes() if p.is_file() else None for name, p in paths.items()}

    committed = read()
    if committed["reports/report.json"] is None:
        raise Failed("there is no committed report yet: reports/report.json")
    try:
        for which in ("first", "second"):
            # A no-op must not pass on a stale page. Keep JSON for removal checks.
            for name in REPORTS:
                if name.endswith(".md"):
                    (root / name).unlink(missing_ok=True)
            make(root, "report")
            made = read()
            other = [name for name in REPORTS if made[name] != committed[name]]
            if other:
                raise Failed(f"the {which} run wrote other bytes: {', '.join(other)}")
    finally:
        for name, content in committed.items():
            if content is not None:
                (root / name).write_bytes(content)
            else:
                (root / name).unlink(missing_ok=True)
    return "the committed bytes both times"


def check_demo(root: Path, wait: float = DEMO_WAIT) -> str:
    """Starts `make demo` on a free port, asks /healthz until it answers, and stops it."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}/healthz"
    ask = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    # Its output goes straight to ours, so no full pipe can hold it up.
    sys.stdout.flush()
    process = subprocess.Popen(
        ["make", "demo", f"PORT={port}"], cwd=root, env=environment(), start_new_session=True
    )
    began = time.monotonic()
    try:
        while time.monotonic() - began < wait:
            if process.poll() is not None:
                raise Failed(f"make demo stopped with exit code {process.returncode}")
            try:
                with ask.open(url, timeout=5) as answer:
                    if json.load(answer).get("status") == "ok":
                        return f"/healthz answered after {time.monotonic() - began:.0f} s"
            except (OSError, urllib.error.URLError, ValueError):
                pass
            time.sleep(0.2)
        raise Failed(f"/healthz did not answer within {wait:.0f} s")
    finally:
        _stop(process)


def _stop(process: subprocess.Popen[bytes]) -> None:
    """The whole group: make, uv and the server."""
    for sent in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sent)
        except ProcessLookupError:
            break
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            continue
    process.wait()


def steps(root: Path) -> list[Step]:
    clean = partial(check_clean, root)
    return [
        Step("clean state", partial(clean, "not committed")),
        Step("milestones", partial(check_milestones, root)),
        *(Step(f"make {name}", partial(make, root, name)) for name in SCANS),
        Step("simulation files", lambda: check_simulations(root, simulation_hashes(root))),
        *(Step(f"make {name}", partial(make, root, name)) for name in folders(root)),
        Step("scored release", partial(check_release, root)),
        Step("make report, twice", partial(check_report, root)),
        Step("make demo", partial(check_demo, root)),
        Step("nothing left behind", partial(clean, "changed by the steps above")),
    ]


def run(todo: Sequence[Step]) -> int:
    lines, failed = [], 0
    for step in todo:
        print(f"\n=== {step.name}", flush=True)
        began = time.monotonic()
        try:
            mark, note = "passed", step.run()
        except Failed as error:
            mark, note = "FAILED", str(error)
        except Exception as error:  # a check that breaks has not passed
            mark, note = "FAILED", f"{type(error).__name__}: {error}"
        failed += mark == "FAILED"
        took = time.monotonic() - began
        lines.append(f"{mark}  {step.name:<20} {took:6.0f} s  {note}".rstrip())
        print(lines[-1], flush=True)
    print("\nSummary")
    print("\n".join(lines))
    print(f"{failed} of {len(todo)} steps failed" if failed else f"all steps passed ({len(todo)})")
    return 1 if failed else 0


def main() -> int:
    code = run(steps(ROOT))
    if os.environ.get("MR_OFFLINE") != "1":
        print("The network was not closed on this system, so this run does not show that none is needed.")  # fmt: skip
    return code


if __name__ == "__main__":
    sys.exit(main())
