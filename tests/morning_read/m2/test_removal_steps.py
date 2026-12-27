"""The steps after `mr remove`, as printed and as documented, run on a throwaway copy.

The copy is a repository of its own with the tracked files as they stand here. No step scores the
evaluation people: after a scored run the test stops where the new scored run would begin.
"""

import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from evals import after_removal, inputs, selftest
from evals.panel_use import NO_POLICY
from morning_read import cli, cli_capture, corpus
from morning_read.config import Settings
from tests.morning_read.m2.test_corpus import captured

ROOT = Path(__file__).resolve().parents[3]
FITTED = ("policies/risk@1.json", "evals/measured_variances.json")
COUNTED = ("reports/fields.json", "reports/label_rates_dev.json")
POWER = selftest.POWER
"""Made from the recorded world at its threshold, like the wide panel, so a removal moves it."""
KEPT = (*FITTED, "reports/power.json", "reports/wide.json", "reports/selftest.json", POWER)
FRESH = {
    "reports/fields.json": "m4/test_corpus_fields.py::test_the_committed_report_is_what_the_files_give",
    "reports/label_rates_dev.json": "m6a/test_pipeline_real.py::test_the_committed_label_rates_are_counted_again",
    "policies/risk@1.json": "m6a/test_pipeline_real.py::test_the_committed_risk_model_is_a_fresh_fit",
    "evals/measured_variances.json": "m6a/test_pipeline_real.py::test_the_committed_variances_are_measured_again",
}
"""The tests that compare a committed file with a fresh computation from the frozen files."""


def use(policy: str, commit: str = "abc1234") -> str:
    row = {"commit": commit, "date": "2026-12-26", "label_source": "code", "policy": policy}
    return json.dumps({**row, "reason": "Invented for a test"}) + "\n"


# --------------------------------------------------------------------------------------
# What is printed
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("uses", "scored"),
    [(None, False), ("", False), (use(NO_POLICY), False), (use("base"), True),
     (use("base") + use(NO_POLICY), True)],
)  # fmt: skip
def test_a_scored_run_is_a_use_of_the_people_with_a_policy(
    tmp_path: Path, uses: str | None, scored: bool
) -> None:
    (tmp_path / "evals").mkdir()
    if uses is not None:
        (tmp_path / "evals" / "panel_use.jsonl").write_text(uses)
    assert corpus.scored(Settings(tmp_path)) is scored


def printed(root: Path, monkeypatch: pytest.MonkeyPatch, uses: str) -> str:
    captured(root)
    (root / "evals").mkdir(exist_ok=True)
    (root / "evals" / "panel_use.jsonl").write_text(uses)
    monkeypatch.setenv("MR_ROOT", str(root))
    result = CliRunner().invoke(cli.app, ["remove", "--opening", "lever:tools:job-1"])
    assert result.exit_code == 0, result.output
    return result.output


def in_order(text: str, *pieces: str) -> bool:
    places = [text.find(piece) for piece in pieces]
    return -1 not in places and places == sorted(places)


def test_before_a_scored_run_everything_is_fitted_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = printed(tmp_path, monkeypatch, use(NO_POLICY))
    assert "No scored run exists" in text and "also after the freeze" in text
    assert in_order(text, "commit", "make after-removal", "make sim", "make report", "make check")
    assert all(name in text for name in (*FITTED, *COUNTED, "reports/power.json"))
    assert "keep" not in text.lower()


def test_before_a_scored_run_power_by_change_is_made_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = printed(tmp_path, monkeypatch, use(NO_POLICY))
    power = "python -m evals.selftest power"
    assert POWER in text
    assert in_order(text, "make after-removal", power, "make report", "make check")


def test_after_a_scored_run_nothing_is_fitted_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = printed(tmp_path, monkeypatch, use("base"))
    assert "A scored run exists" in text and "make sim" not in text
    # `make report` stops once a scored input has changed, so it is never a step of this case.
    assert "make report" not in text
    again, kept = text.split("Keep as scored")
    assert all(name in again for name in COUNTED) and not any(name in again for name in KEPT)
    assert all(name in kept for name in KEPT) and "threshold" in kept
    assert in_order(text, "commit", "make after-removal", "new scored run", "make check")


def test_the_steps_that_run_are_those_of_the_case() -> None:
    names = [" ".join(step) for step in after_removal.steps(scored=False, wide=True)]
    fit, measure = "evals.pipeline fit-risk", "evals.pipeline variances"
    assert in_order("\n".join(names), "evals.build_labels", fit, measure, "evals.selftest wide")
    after = [" ".join(step) for step in after_removal.steps(scored=True, wide=True)]
    assert after == [name for name in names if "pipeline" not in name and "selftest" not in name]
    assert not any("selftest" in " ".join(s) for s in after_removal.steps(scored=False, wide=False))


# --------------------------------------------------------------------------------------
# What the handover says (audit 2 finding 116)
# --------------------------------------------------------------------------------------

HANDOVER = ROOT / "docs" / "HANDOVER.md"
BEFORE_MARK = "**If no scored run exists yet.**"
AFTER_MARK = "**If a scored run exists.**"
TARGETS = r"make (after-removal|sim|report|check)\b"


def handover_cases() -> tuple[str, str, str]:
    """The section "After a removal", and its parts for each case."""
    text = HANDOVER.read_text("utf-8")
    section = text.split("\n## After a removal\n")[1].split("\n## ")[0]
    assert section.count(BEFORE_MARK) == 1 and section.count(AFTER_MARK) == 1
    assert section.index(BEFORE_MARK) < section.index(AFTER_MARK)
    before = section.split(BEFORE_MARK)[1].split(AFTER_MARK)[0]
    after = section.split(AFTER_MARK)[1].split("\n**Never edit**")[0]
    # A versioned filename resembles an address to the raw-text check in M9.
    # Require the whole literal path as displayed, once in each case, in inline HTML.
    path = FITTED[0]
    encoded = f"<code>{path.replace('@', '&#64;')}</code>"
    for part in (before, after):
        assert part.count(encoded) == 1
        assert html.unescape(part).count(path) == 1
    return section, html.unescape(before), html.unescape(after)


@pytest.mark.parametrize("scored", [False, True], ids=["before scoring", "after scoring"])
def test_the_handover_gives_the_printed_steps_of_each_case(scored: bool) -> None:
    section, before, after = handover_cases()
    part = after if scored else before
    printed = cli_capture.AFTER_SCORING if scored else cli_capture.BEFORE_SCORING
    targets = re.findall(TARGETS, printed)
    assert "after-removal" in targets and targets[-1] == "check"
    assert in_order(part, "commit", *(f"make {name}" for name in targets))
    assert re.findall(TARGETS, part) == targets  # no step that the command omits
    assert "evals/panel_use.jsonl" in section  # where the case is read from


def test_the_handover_fits_again_only_before_a_scored_run() -> None:
    _, before, after = handover_cases()
    assert all(name in before for name in (*FITTED, *COUNTED, "reports/power.json"))
    assert POWER in before and "python -m evals.selftest power" in before
    assert "make sim" in before and "make sim" not in after
    assert "make report" not in after and "python -m evals.run" in after
    again, kept = after.split("Keep as scored")
    assert all(name in again for name in COUNTED) and not any(name in again for name in KEPT)
    assert all(name in kept for name in KEPT) and "threshold" in kept


def test_power_by_change_is_left_for_the_background_only_before_scoring() -> None:
    """It takes about 40 minutes, so it is named, like `make sim`, and never run inline."""
    power = ("evals.selftest", "power")
    assert after_removal.later(scored=False, power=True) == [power]
    assert after_removal.later(scored=False, power=False) == []
    assert after_removal.later(scored=True, power=True) == []
    for scored in (False, True):
        assert power not in after_removal.steps(scored=scored, wide=True)


@pytest.mark.parametrize("scored", [False, True], ids=["before scoring", "after scoring"])
def test_after_removal_names_power_by_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    scored: bool,
) -> None:
    (tmp_path / "reports").mkdir()
    (tmp_path / POWER).write_text("{}")
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    monkeypatch.setattr(after_removal, "scored", lambda _settings: scored)
    monkeypatch.setattr(after_removal, "steps", lambda **_: [])
    assert after_removal.main() == 0
    out = capsys.readouterr().out
    assert POWER in out
    assert ("python -m evals.selftest power" in out) is not scored


def test_make_runs_them() -> None:
    done = subprocess.run(
        ["make", "-n", "after-removal"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    assert "python -m evals.after_removal" in done.stdout


# --------------------------------------------------------------------------------------
# What happens, on a copy of the real files
# --------------------------------------------------------------------------------------


def git(root: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "gc.auto=0"]
    command = ["git", *identity, "-c", "commit.gpgsign=false", *args]
    return subprocess.run(command, cwd=root, check=True, capture_output=True, text=True).stdout


def python(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MR_", "GIT_"))}
    env |= {"MR_ROOT": str(root), "PYTHONPATH": os.pathsep.join([str(root / "src"), str(root)])}
    return subprocess.run(
        [sys.executable, *args], cwd=root, env=env, capture_output=True, text=True
    )


SCORED = ("reports/report.json", "reports/selftest.json", "reports/wide.json")


def copy(root: Path, scored: bool) -> Path:
    """The tracked files as they stand, committed, as before any scored run or as after one.

    The scored run is invented: a line in the record of use, and a report that holds only the
    hashes of its inputs. That is what tells the two cases apart.
    """
    for name in git(ROOT, "ls-files", "-z").split("\0"):
        if name and (ROOT / name).is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, root / name)
    for name in SCORED:
        (root / name).unlink(missing_ok=True)
    record = root / "evals" / "panel_use.jsonl"
    earlier = [x for x in record.read_text().splitlines() if json.loads(x)["policy"] == NO_POLICY]
    record.write_text("".join(f"{line}\n" for line in earlier))
    git(root, "init", "-q")
    git(root, "add", "-A")  # the copy holds nothing but tracked files
    git(root, "commit", "-q", "-m", "before")
    if scored:
        commit = git(root, "rev-parse", "--short=7", "HEAD").strip()
        record.write_text(record.read_text() + use("base", commit))
        report = {"scored": {"input_hashes": inputs.hashes(root, inputs.SCORED)}, "metrics": []}
        (root / "reports" / "report.json").write_text(json.dumps(report))
        git(root, "add", "--", "reports/report.json")
        git(root, "commit", "-q", "-am", "a scored run")
    return root


def fresh(root: Path) -> set[str]:
    """The files that are as a fresh computation gives them, by the suite's own tests."""
    tests = {name: f"tests/morning_read/{test}" for name, test in FRESH.items()}
    done = python(root, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", *tests.values())
    passed = {name for name, test in tests.items() if f"PASSED {test}" in done.stdout}
    failed = {name for name, test in tests.items() if f"FAILED {test}" in done.stdout}
    assert passed | failed == set(tests), done.stdout + done.stderr
    return passed


def commit_all(root: Path, message: str) -> None:
    """Every changed file is one that git had before: a step leaves nothing new behind."""
    status = git(root, "status", "--porcelain").splitlines()
    assert not [line for line in status if line.startswith("??")], status
    git(root, "commit", "-q", "-am", message)


@pytest.mark.parametrize("scored", [False, True], ids=["before scoring", "after scoring"])
def test_the_documented_steps_leave_no_stale_file(tmp_path: Path, scored: bool) -> None:
    root = copy(tmp_path, scored)
    before = {name: (root / name).read_bytes() for name in FITTED}
    # A posting that people of the fit were offered, so that its removal moves the model.
    ids = {row.opening_id for row in corpus.read_openings(Settings(root))}
    choice = ("greenhouse:coupang:8490825", "greenhouse:okta:7831189")
    opening = next(name for name in choice if name in ids)
    done = python(root, "-m", "morning_read.cli", "remove", "--opening", opening)
    assert done.returncode == 0, done.stdout + done.stderr
    assert ("Keep as scored" in done.stdout) is scored
    commit_all(root, "removal")
    assert inputs.removed_after_scoring(root) == ((opening,) if scored else ())
    stale = set(FRESH) - fresh(root)
    assert stale == (set(COUNTED) if scored else set(FRESH))  # else this test shows nothing

    done = python(root, "-m", "evals.after_removal")
    assert done.returncode == 0, done.stdout + done.stderr
    commit_all(root, "made again")
    assert fresh(root) == set(FRESH)
    assert {name: (root / name).read_bytes() for name in FITTED if scored} == (
        before if scored else {}
    )
    done = python(root, "-m", "morning_read.cli", "corpus-verify")
    assert done.returncode == 0, done.stdout
