"""`make verify`: what it counts as a failure, tried on small invented projects.

Whether this project passes is for `make verify` itself to say, so nothing here asks that.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "verify.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("verify", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["verify"] = module
    spec.loader.exec_module(module)
    return module


verify = _load()

SERVER = """
import http.server, json, sys
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response({code}); self.end_headers(); self.wfile.write(b'{{"status": "ok"}}')
    def log_message(self, *_): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
"""


def git(root: Path, *args: str) -> None:
    who = ("-c", "user.name=test", "-c", "user.email=test@example.invalid")
    subprocess.run(["git", "-C", str(root), *who, *args], check=True, capture_output=True)


def project(root: Path, makefile: str, *folders: str) -> Path:
    """A repository with one commit: a Makefile and a folder of tests for each name."""
    (root / "Makefile").write_text(makefile, "utf-8")
    for name in folders:
        (root / "tests" / "morning_read" / name).mkdir(parents=True)
        (root / "tests" / "morning_read" / name / "test_it.py").write_text("", "utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    return root


def steps(root: Path, *names: str) -> list:  # type: ignore[type-arg]
    found = [step for step in verify.steps(root) if step.name in names]
    assert [step.name for step in found] == list(names)
    return found


def test_a_step_that_fails_is_named_and_the_rest_still_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = project(tmp_path, "m1:\n\t@echo one\nm2:\n\t@echo two; exit 3\nm3:\n\t@echo three\n", "m1", "m2", "m3")  # fmt: skip
    assert verify.run(steps(root, "make m1", "make m2", "make m3")) == 1
    out = capsys.readouterr().out
    assert "three" in out
    summary = out[out.index("Summary") :].splitlines()
    assert [line.split()[0] for line in summary[1:4]] == ["passed", "FAILED", "passed"]
    assert "make m2" in summary[2] and "1 of 3 steps failed" in summary[4]
    assert verify.run(steps(root, "make m1", "make m3")) == 0


def test_a_missed_target_never_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = project(tmp_path, "m1:\n\t@echo 'harmful changes blocked: 7 of 12 MISSED'\n", "m1")
    assert verify.run(steps(root, "make m1")) == 0
    assert "MISSED" in capsys.readouterr().out


def test_tests_that_skipped_are_counted_in_the_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = project(tmp_path, "m1:\n\t@echo '10 passed, 2 skipped in 1.0s'\n", "m1")
    assert verify.run(steps(root, "make m1")) == 0
    summary = capsys.readouterr().out.split("Summary")[1]
    assert "10 passed, 2 skipped" in summary


def test_a_step_that_breaks_is_a_failure(capsys: pytest.CaptureFixture[str]) -> None:
    def broken() -> str:
        raise KeyError("no such thing")

    assert verify.run([verify.Step("odd", broken)]) == 1
    assert "no such thing" in capsys.readouterr().out.split("Summary")[1]


def test_every_folder_of_tests_runs_in_full_without_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("MR_FAST", "ANTHROPIC_API_KEY", "MR_ROOT"):
        monkeypatch.setenv(name, "1")
    target = '\t@echo "[$$MR_FAST$$ANTHROPIC_API_KEY$$MR_ROOT] offline=$$UV_OFFLINE"\n'
    root = project(tmp_path, f"m1:\n{target}m2:\n{target}", "m1", "m2")
    assert verify.run(steps(root, "make m1", "make m2")) == 0
    assert capsys.readouterr().out.count("[] offline=1") == 2
    names = [step.name for step in verify.steps(ROOT)]
    folders = {path.parent.name for path in (ROOT / "tests/morning_read").glob("*/test_*.py")}
    assert {f"make {name}" for name in folders} <= set(names)
    assert {"make lint", "make types", "make check-license", "make check-claims"} <= set(names)


@pytest.mark.parametrize(
    ("lists", "wanted"),
    [
        ("IN_CHECK := m1 m2\nBEING_BUILT :=\n", None),
        ("IN_CHECK := m1\nBEING_BUILT := m2\n", "still being built: m2"),
        ("IN_CHECK := m1\nBEING_BUILT :=\n", "not in IN_CHECK: m2"),
        ("", "IN_CHECK"),
    ],
)
def test_a_milestone_left_out_of_the_check_fails(
    tmp_path: Path, lists: str, wanted: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    root = project(tmp_path, lists, "m1", "m2")
    assert verify.run(steps(root, "milestones")) == (0 if wanted is None else 1)
    assert wanted is None or wanted in capsys.readouterr().out


def test_a_stale_or_missing_simulation_file_is_caught(tmp_path: Path) -> None:
    (tmp_path / "reports").mkdir()
    path = tmp_path / "reports" / "sim.json"
    with pytest.raises(verify.Failed, match=r"reports/sim\.json does not exist"):
        verify.check_simulations(tmp_path, {"reports/sim.json": "sha256:aa"})
    path.write_text(json.dumps({"input_hash": "sha256:bb"}), "utf-8")
    with pytest.raises(verify.Failed, match=r"reports/sim\.json .*make sim"):
        verify.check_simulations(tmp_path, {"reports/sim.json": "sha256:aa"})
    path.write_text(json.dumps({"input_hash": "sha256:aa"}), "utf-8")
    assert "1 file" in verify.check_simulations(tmp_path, {"reports/sim.json": "sha256:aa"})


def test_the_simulations_are_checked_with_the_hash_that_wrote_them() -> None:
    from evals import simulate

    measured = simulate.Settings.load(ROOT / "evals" / "measured_variances.json")
    assert verify.simulation_hashes(ROOT) == {
        "reports/sim.json": simulate.input_hash(simulate.Settings()),
        "reports/power.json": simulate.input_hash(measured),
    }


def test_a_stale_selftest_is_caught_by_the_rule_that_evals_keeps(tmp_path: Path) -> None:
    """`reports/wide.json` and `reports/selftest.json` carry a hash too. Without them, no complaint."""
    (tmp_path / "reports").mkdir()
    assert "0 files" in verify.check_simulations(tmp_path, {})
    made_from = {"input_hashes": {"policies/base.yaml": "sha256:bb"}}  # not there any more
    path = tmp_path / "reports" / "wide.json"
    path.write_text(json.dumps({"scored": made_from}), "utf-8")
    with pytest.raises(verify.Failed, match=r"reports/wide\.json was not made from"):
        verify.check_simulations(tmp_path, {})


def report_project(root: Path, recipe: str) -> Path:
    (root / "reports").mkdir()
    (root / "reports" / "report.json").write_text("one\n", "utf-8", newline="\n")
    return project(root, f"report:\n\t@{recipe}\n")


@pytest.mark.parametrize(
    ("recipe", "code"),
    [
        ("echo one > reports/report.json", 0),
        ("echo two > reports/report.json", 1),
        # The first run writes the committed bytes, the second adds to them.
        ("test ! -f again || echo two >> reports/report.json; touch again", 1),
        ("echo x > reports/report.md", 1),
    ],
)
def test_the_report_must_come_out_the_same_twice(tmp_path: Path, recipe: str, code: int) -> None:
    root = report_project(tmp_path, recipe)
    assert verify.run(steps(root, "make report, twice")) == code
    assert (root / "reports" / "report.json").read_text("utf-8") == "one\n", "it is put back"
    assert not (root / "reports" / "report.md").exists()


def test_no_report_is_a_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = project(tmp_path, "report:\n\t@echo made > reports.txt\n")
    assert verify.run(steps(root, "make report, twice")) == 1
    assert "no committed report" in capsys.readouterr().out
    assert not (root / "reports.txt").exists()


def test_a_tree_with_changes_is_not_a_clean_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = project(tmp_path, "m1:\n\t@echo x > left-behind.txt\n", "m1")
    first, last = "clean state", "nothing left behind"
    assert verify.run(steps(root, first, "make m1", last)) == 1
    summary = capsys.readouterr().out.split("Summary")[1]
    assert "left-behind.txt" in summary and summary.count("FAILED") == 1
    assert verify.run(steps(root, first)) == 1


def demo_project(root: Path, code: int) -> Path:
    (root / "server.py").write_text(SERVER.format(code=code), "utf-8")
    return project(root, f"PORT ?= 1\ndemo:\n\t{sys.executable} server.py $(PORT)\n")


def test_the_demo_is_started_asked_and_stopped(tmp_path: Path) -> None:
    root = demo_project(tmp_path, 200)
    assert "/healthz" in verify.check_demo(root, wait=30)
    left = subprocess.run(["pgrep", "-f", str(root)], capture_output=True, text=True)
    assert not [pid for pid in left.stdout.split() if _is_server(pid, root)]


def _is_server(pid: str, root: Path) -> bool:
    cwd = Path(f"/proc/{pid}/cwd")
    return cwd.exists() and cwd.resolve() == root


def test_a_demo_that_does_not_answer_fails(tmp_path: Path) -> None:
    with pytest.raises(verify.Failed, match="did not answer"):
        verify.check_demo(demo_project(tmp_path, 500), wait=2)


def test_a_demo_that_stops_fails(tmp_path: Path) -> None:
    with pytest.raises(verify.Failed, match="stopped"):
        verify.check_demo(project(tmp_path, "demo:\n\t@exit 4\n"), wait=30)


def test_the_target_runs_the_script_with_the_network_closed() -> None:
    done = subprocess.run(
        ["make", "-n", "verify"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    assert "tests/morning_read/r1/offline.py python scripts/verify.py" in done.stdout


def test_repeatable_pending_report_is_not_a_scored_release(tmp_path: Path) -> None:
    root = report_project(tmp_path, "echo one > reports/report.json")
    assert verify.run(steps(root, "make report, twice")) == 0
    report = root / "reports" / "report.json"
    report.write_text(json.dumps({"scored": None}), "utf-8")
    (root / "reports" / "report.md").write_text("pending", "utf-8")
    (root / "docs").mkdir()
    results = root / "docs" / "RESULTS.md"
    assert verify.run(steps(root, "scored release")) == 1
    results.write_text("an old page", "utf-8")
    assert verify.run(steps(root, "scored release")) == 1
    report.write_text(json.dumps({"scored": {"input_hashes": {"a": "b"}}}), "utf-8")
    assert verify.run(steps(root, "scored release")) == 0
    results.write_text("", "utf-8")
    assert verify.run(steps(root, "scored release")) == 1


def test_stale_markdown_left_in_place_is_not_a_rebuild(tmp_path: Path) -> None:
    root = report_project(tmp_path, "echo one > reports/report.json")
    (root / "docs").mkdir()
    for name in ("reports/report.md", "docs/RESULTS.md"):
        (root / name).write_text("stale page", "utf-8")
    with pytest.raises(verify.Failed, match=r"report.md.*RESULTS.md"):
        verify.check_report(root)
    for name in ("reports/report.md", "docs/RESULTS.md"):
        assert (root / name).read_text("utf-8") == "stale page"
