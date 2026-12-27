"""The one list of what decides the numbers, and what is refused when a listed file has changed."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from evals import freeze, inputs, pipeline, report, run, score_prefs, selftest
from evals.panel_use import PANEL_USE, Uncommitted, scored_commit
from morning_read.config import load_settings

from .test_faults_freeze import AT, Repo

SETTINGS = load_settings({})
ROOT = SETTINGS.root


# --- the list is whole ---


def path_of(module: str) -> Path | None:
    """The file of a project module."""
    base = ROOT / ("src" if module.startswith("morning_read") else "") / module.replace(".", "/")
    return next((p for p in (base.with_suffix(".py"), base / "__init__.py") if p.is_file()), None)


def imported_by(module: str) -> set[str]:
    """Project modules named in any import statement of a module, also inside a function."""
    path = path_of(module)
    assert path is not None, module
    found = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            package = node.module or ""
            if node.level:
                parents = module.split(".")
                up = node.level - (path.name == "__init__.py")
                package = ".".join([*parents[: len(parents) - up], *([package] if package else [])])
            found |= {package} | {f"{package}.{alias.name}" for alias in node.names}
    named = {name for name in found if name.split(".")[0] in ("evals", "morning_read")}
    parents = {name.rpartition(".")[0] for name in named} - {""}
    return {name for name in named | parents if path_of(name) is not None}


def followed(start: str) -> set[str]:
    """Every project module behind a run. An excused one is a dead end."""
    seen: set[str] = set()
    left = {start}
    while left:
        module = left.pop()
        seen.add(module)
        if module not in inputs.EXCUSED:
            left |= imported_by(module) - seen
    return seen


def listed(paths: tuple[str, ...], name: str) -> bool:
    return any(name == one or name.startswith(f"{one}/") for one in paths)


RUNS = {
    "evals.pipeline": inputs.CORE,
    "evals.selftest": inputs.SELFTEST_INPUTS,
    "evals.score_prefs": inputs.PREFS,
    "evals.run": inputs.SCORED,
}


@pytest.mark.parametrize("start", RUNS)
def test_every_imported_project_module_is_listed_or_excused(start: str) -> None:
    missing = []
    for module in sorted(followed(start) - set(inputs.EXCUSED)):
        path = path_of(module)
        assert path is not None
        if not listed(RUNS[start], path.relative_to(ROOT).as_posix()):
            missing.append(module)
    assert missing == []


def test_every_excuse_is_needed_and_has_a_reason() -> None:
    reached = set().union(*(followed(start) for start in RUNS))
    assert set(inputs.EXCUSED) <= reached
    for module, reason in inputs.EXCUSED.items():
        path = path_of(module)
        assert path is not None and len(reason) > 20
        assert not listed(inputs.SCORED, path.relative_to(ROOT).as_posix()), module


WATCH = """
import os, sys
seen = set()
def hook(event, args):
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        seen.add(os.path.abspath(os.fsdecode(args[0])))
sys.addaudithook(hook)
"""
LOAD = """
from evals import pipeline
from morning_read.config import load_settings
pipeline.load_world(load_settings({}), ("dev", "calibrate"))
print("\\n".join(sorted(seen)))
"""


def test_every_file_that_the_pipeline_opens_is_listed() -> None:
    """Data files, which no import statement names. Dev and calibration people only."""
    command = [sys.executable, "-c", WATCH + LOAD]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    opened = [Path(line) for line in done.stdout.splitlines()]
    names = [path.relative_to(ROOT).as_posix() for path in opened if path.is_relative_to(ROOT)]
    data = [n for n in names if not n.endswith((".py", ".pyc")) and not n.startswith(".")]
    assert "data/frozen/openings.jsonl" in data
    allowed = (*inputs.CORE, *inputs.EXCUSED_DATA)
    assert [name for name in data if not listed(allowed, name)] == []


def test_the_runs_use_the_shared_list() -> None:
    assert run.SCORED is inputs.SCORED and score_prefs.SCORED is inputs.PREFS
    assert selftest.INPUTS is inputs.WIDE_INPUTS
    for paths in RUNS.values():
        assert set(inputs.CORE) <= set(paths)
    # The three files that the audit named, and two of the first kind.
    for name in ("config.py", "db.py", "schemas.py", "text.py", "mornings.py"):
        assert f"src/morning_read/{name}" in inputs.CORE


# --- the hashes ---


def test_a_change_in_a_name_or_a_byte_is_told_by_file(tmp_path: Path) -> None:
    (tmp_path / "policies" / "__pycache__").mkdir(parents=True)
    rule = tmp_path / "policies" / "base.yaml"
    rule.write_text("a: 1\n", "utf-8")
    first = inputs.hashes(tmp_path, inputs.CORE)

    def changed() -> list[str]:
        return inputs.differing(tmp_path, first, inputs.CORE)

    (tmp_path / "policies" / "__pycache__" / "x.pyc").write_text("cache", "utf-8")
    (tmp_path / "other.txt").write_text("not an input", "utf-8")
    assert list(first) == ["policies/base.yaml"] and changed() == []
    rule.write_text("a: 2\n", "utf-8")
    assert changed() == ["policies/base.yaml"]
    rule.write_text("a: 1\n", "utf-8")
    rule.rename(rule.with_name("other.yaml"))
    assert changed() == ["policies/base.yaml", "policies/other.yaml"]


# --- what is refused ---


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = Repo(tmp_path)
    made.write("src/morning_read/engine.py", "one\n")
    made.write("data/frozen/openings.jsonl", "a\nb\n")
    made.write("data/frozen/people.jsonl", "p\n")
    made.write("data/frozen/LOCK.json", "2\n")
    made.write("fixtures/read_person/0.jsonl", "a reading\n")
    made.write(inputs.REMOVALS, "")
    made.commit("an engine and a corpus")
    freeze.add_entry(made.root, at=AT, reason="M6a passed")
    made.commit("freeze")
    return made


THRESHOLDS = {"code": {"risk": {"0.10": 0.255}, "similarity_cutoff": None}}


def store(repo: Repo) -> None:
    """Both files of the self-test, as far as the check on their inputs goes."""
    for name, paths in ((inputs.WIDE, inputs.WIDE_INPUTS), (inputs.SELFTEST, inputs.SELFTEST_INPUTS)):  # fmt: skip
        made = {"input_hashes": inputs.hashes(repo.root, paths), "thresholds": THRESHOLDS}
        repo.write(name, json.dumps({"scored": made}))


def test_a_self_test_from_other_inputs_is_stale(repo: Repo) -> None:
    assert inputs.stale(repo.root) == []  # neither file exists yet
    store(repo)
    assert inputs.stale(repo.root) == []
    repo.write("src/morning_read/engine.py", "fixed\n")
    wide, scored = inputs.stale(repo.root)
    assert wide.startswith(inputs.WIDE) and scored.startswith(inputs.SELFTEST)
    assert all("src/morning_read/engine.py" in told for told in (wide, scored))
    repo.write("src/morning_read/engine.py", "one\n")
    assert inputs.stale(repo.root) == []
    repo.write(inputs.WIDE, json.dumps({"changes": []}))  # typed by hand, or from older code
    assert len(inputs.stale(repo.root)) == 2  # the self-test rests on the wide panel too


@pytest.mark.parametrize("break_it", ["closed file", "stale self-test"])
def test_neither_the_scored_run_nor_the_report_starts(
    break_it: str, repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = replace(SETTINGS, root=repo.root)
    for module in (run, report):
        monkeypatch.setattr(module, "load_settings", lambda: settings)
    monkeypatch.setattr(run, "evaluation", lambda _: pytest.fail("people were scored"))
    monkeypatch.setattr(report, "pending", lambda _: pytest.fail("a report was built"))
    if break_it == "closed file":
        name, told = "src/morning_read/gate.py", "gate.py is not as it was frozen"
    else:
        store(repo)
        name, told = "src/morning_read/engine.py", "selftest.json was not made from its inputs"
    repo.write(name, "edited\n")
    repo.commit("an edit after the freeze")
    assert run.main(["--reason", "a test"]) == 1
    assert told in capsys.readouterr().out
    assert report.main([]) == 1
    assert told in capsys.readouterr().out
    assert not (repo.root / "reports" / "report.json").exists()


def test_the_label_sample_stays_as_first_committed(repo: Repo) -> None:
    inputs.check_sample(repo.root)  # nothing drawn yet
    repo.write(inputs.SAMPLE, '{"slots": [1]}\n')
    inputs.check_sample(repo.root)  # just written by the first scored run
    repo.commit("the sample")
    commit = repo.git("rev-parse", "HEAD").strip()
    inputs.check_sample(repo.root)
    report.check_unchanged(repo.root, commit)
    repo.write(inputs.SAMPLE, '{"slots": [2]}\n')
    repo.commit("drawn again")
    with pytest.raises(inputs.Refused, match="not as first committed"):
        inputs.check_sample(repo.root)
    with pytest.raises(report.Changed, match="not as first committed"):
        report.check_unchanged(repo.root, commit)
    (repo.root / inputs.SAMPLE).unlink()
    repo.commit("gone")
    with pytest.raises(inputs.Refused, match="not as first committed"):
        inputs.check_sample(repo.root)
    repo.write(inputs.SAMPLE, '{"slots": [1]}\n')
    inputs.check_sample(repo.root)


def test_a_scored_run_refuses_another_sample(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run, "load_settings", lambda: replace(SETTINGS, root=repo.root))
    monkeypatch.setattr(run, "evaluation", lambda _: pytest.fail("people were scored"))
    for text in ("one\n", "two\n"):
        repo.write(inputs.SAMPLE, text)
        repo.commit(text)
    assert run.main(["--reason", "a test"]) == 1
    assert "not as first committed" in capsys.readouterr().out


# --- a posting removed after a scored run ---


def use(repo: Repo, policy: str = "base") -> None:
    line = {"date": AT, "commit": "abc1234", "policy": policy, "label_source": "code", "reason": "t"}  # fmt: skip
    path = repo.root / PANEL_USE
    before = path.read_text("utf-8") if path.is_file() else ""
    repo.write(str(PANEL_USE), before + json.dumps(line) + "\n")
    repo.commit(f"scored {policy}")


def remove(repo: Repo, name: str) -> None:
    """What `mr remove` does to the inputs, as far as it goes here."""
    lines = (repo.root / inputs.REMOVALS).read_text("utf-8")
    row = json.dumps({"opening_id": name, "removed_at": AT})
    repo.write(inputs.REMOVALS, lines + row + "\n")
    repo.write("data/frozen/openings.jsonl", "b\n")
    repo.write("data/frozen/LOCK.json", f"{name} is out\n")


def test_a_removal_counts_only_after_a_run_that_applied_a_policy(repo: Repo) -> None:
    store(repo)
    use(repo, "none")  # the reading of people's words was scored, and no policy
    remove(repo, "x:y:1")
    assert inputs.removed_after_scoring(repo.root) == ()
    assert len(inputs.stale(repo.root)) == 2  # refit, and make both files again
    use(repo)
    assert inputs.removed_after_scoring(repo.root) == ("x:y:1",)
    assert inputs.stale(repo.root) == []


def test_removals_after_scoring_add_up(repo: Repo) -> None:
    store(repo)
    use(repo)
    assert inputs.removed_after_scoring(repo.root) == ()
    for number in (2, 1):
        remove(repo, f"x:y:{number}")
        repo.commit("removed")
        use(repo)  # the renewed report
    assert inputs.removed_after_scoring(repo.root) == ("x:y:1", "x:y:2")
    inputs.check(repo.root)


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("src/morning_read/engine.py", "fixed\n"),
        ("policies/risk@1.json", "refitted\n"),
        ("data/frozen/people.jsonl", "q\n"),
        ("fixtures/read_person/0.jsonl", "another reading\n"),
        (inputs.REMOVALS, "the earlier line is gone\n"),
    ],
)
def test_any_other_difference_is_refused_beside_a_removal(repo: Repo, name: str, text: str) -> None:
    remove(repo, "x:y:0")  # from before the run
    repo.commit("an earlier removal")
    store(repo)
    use(repo)
    remove(repo, "x:y:1")
    assert inputs.removed_after_scoring(repo.root) == ("x:y:1",)
    repo.write(name, text)
    assert inputs.removed_after_scoring(repo.root) == ()
    with pytest.raises(inputs.Refused, match="not made from its inputs"):
        inputs.check(repo.root)


def test_frozen_fields_edited_with_no_removal_are_refused(repo: Repo) -> None:
    store(repo)
    use(repo)
    repo.write("data/frozen/openings.jsonl", "b\n")
    assert inputs.removed_after_scoring(repo.root) == () and len(inputs.stale(repo.root)) == 2


def test_after_a_removal_the_self_test_is_not_made_again(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store(repo)
    use(repo)
    remove(repo, "x:y:1")
    repo.commit("removed")
    monkeypatch.setattr(selftest, "load_settings", lambda: replace(SETTINGS, root=repo.root))
    monkeypatch.setattr(pipeline, "load_world", lambda *_: pytest.fail("people were loaded"))
    monkeypatch.delenv("MR_FAST", raising=False)
    for command in (["wide"], ["power"], ["run", "--date", AT]):
        assert selftest.main(command) == 1
        assert "stay as scored" in capsys.readouterr().out


def test_each_threshold_is_that_of_the_newest_committed_result(repo: Repo) -> None:
    def risks() -> dict[str, dict[str, float | None]]:
        kept = inputs.kept(repo.root)
        assert kept is not None and kept.removed == ("x:y:1",)
        return {source: dict(one["risk"]) for source, one in kept.thresholds.items()}

    def report_with(**scored: object) -> None:
        rows = [{"id": "bad_morning_rate", "label_source": s, "value": 0.1} for s in ("code", "full")]  # fmt: skip
        repo.write(inputs.REPORT, json.dumps({"metrics": rows, **scored}))
        repo.commit("a report")

    store(repo)
    use(repo)
    then = inputs.hashes(repo.root, inputs.SCORED)
    assert inputs.kept(repo.root) is None
    remove(repo, "x:y:1")
    repo.commit("removed before the first report")
    assert risks() == {"code": {"0.10": 0.255}}  # of the self-test; none was used for "full"

    both = {"code": {"risk": {"0.10": 0.255, "0.20": None}}, "full": {"risk": {"0.10": 0.3}}}
    report_with(scored={"input_hashes": then, "thresholds": both})
    assert risks() == {"code": {"0.10": 0.255, "0.20": None}, "full": {"0.10": 0.3}}

    del both["full"]
    report_with(scored={"input_hashes": then, "thresholds": both})
    with pytest.raises(inputs.Refused, match="does not hold its threshold for full labels"):
        inputs.kept(repo.root)
    report_with()  # results with nothing about their thresholds
    with pytest.raises(inputs.Refused, match=r"report\.json does not hold"):
        inputs.kept(repo.root)


# --- the prompt lock: the judge's entries apart ---

PROMPTS = "prompts/LOCK.json"
JUDGE_PROMPTS = f"{PROMPTS}#judge_fit"
LOCKED = {"judge_fit@1": "sha256:" + "1" * 64, "read_person@1": "sha256:" + "2" * 64}
OTHER = "sha256:" + "3" * 64


def lock(repo: Repo, entries: dict[str, str]) -> None:
    repo.write(PROMPTS, json.dumps(entries, indent=2, sort_keys=True) + "\n")


@pytest.fixture
def scored(repo: Repo) -> Repo:
    """Prompts locked, both files of the self-test stored and committed, the self-test scored."""
    lock(repo, LOCKED)
    repo.commit("prompts")
    store(repo)
    use(repo)
    return repo


def test_a_second_judge_prompt_leaves_the_self_test_as_made(scored: Repo) -> None:
    """The one permitted revision, `judge_fit@2`, comes after the self-test (MILESTONES 5). It
    decides no number of the wide panel or the self-test, so it may not make them stale."""
    lists = (inputs.CORE, inputs.WIDE_INPUTS, inputs.SELFTEST_INPUTS, inputs.PREFS)
    before = [inputs.hashes(scored.root, paths) for paths in lists]
    lock(scored, {**LOCKED, "judge_fit@2": OTHER})
    assert inputs.stale(scored.root) == []
    scored.commit("the judge prompt, revised once")
    assert inputs.stale(scored.root) == []
    inputs.check(scored.root)
    for paths, then in zip(lists, before, strict=True):
        assert inputs.differing(scored.root, then, paths) == []
    remove(scored, "x:y:1")  # a removal after it still counts as one
    assert inputs.removed_after_scoring(scored.root) == ("x:y:1",)
    assert inputs.stale(scored.root) == []


NOT_JUDGE = {
    "a hash changed": json.dumps({**LOCKED, "read_person@1": OTHER}),
    "a version added": json.dumps({**LOCKED, "read_person@2": OTHER}),
    "a version dropped": json.dumps({"judge_fit@1": LOCKED["judge_fit@1"]}),
    "a task named like the judge": json.dumps({**LOCKED, "judge_fit2@1": OTHER}),
    "not JSON": "{\n",
    "gone": None,
}


@pytest.mark.parametrize("edit", NOT_JUDGE)
def test_any_other_change_to_the_prompt_lock_is_still_refused(scored: Repo, edit: str) -> None:
    text = NOT_JUDGE[edit]
    if text is None:
        (scored.root / PROMPTS).unlink()
    else:
        scored.write(PROMPTS, text)
    for paths in (inputs.SELFTEST_INPUTS, inputs.PREFS, inputs.SCORED):
        with pytest.raises(Uncommitted):
            scored_commit(scored.root, paths)
    wide, scored_told = inputs.stale(scored.root)
    assert all(PROMPTS in told for told in (wide, scored_told))
    with pytest.raises(inputs.Refused, match="not made from its inputs"):
        inputs.check(scored.root)
    remove(scored, "x:y:1")
    assert inputs.removed_after_scoring(scored.root) == ()


def test_any_prompt_change_after_a_scored_report_is_caught(scored: Repo) -> None:
    commit = scored.git("rev-parse", "HEAD").strip()
    then = inputs.hashes(scored.root, inputs.SCORED)
    assert JUDGE_PROMPTS in then and JUDGE_PROMPTS not in inputs.hashes(scored.root, inputs.CORE)
    report.check_unchanged(scored.root, commit)
    lock(scored, {**LOCKED, "judge_fit@2": OTHER})
    with pytest.raises(Uncommitted):
        scored_commit(scored.root, inputs.SCORED)
    scored.commit("the judge prompt, revised after scoring")
    assert inputs.differing(scored.root, then, inputs.SCORED) == [JUDGE_PROMPTS]
    assert inputs.differing(scored.root, then, inputs.CORE) == []
    with pytest.raises(report.Changed, match=r"prompts/LOCK\.json"):
        report.check_unchanged(scored.root, commit)


def test_other_edits_do_not_reopen_the_self_test_after_removal(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    store(repo)
    use(repo)
    remove(repo, "x:y:1")
    repo.commit("removed")
    repo.write("src/morning_read/engine.py", "other code")
    assert inputs.stale(repo.root)
    monkeypatch.setattr(selftest, "load_settings", lambda: replace(SETTINGS, root=repo.root))
    monkeypatch.setattr(selftest, "registry", lambda: pytest.fail("changes were loaded"))
    monkeypatch.delenv("MR_FAST", raising=False)
    for name in ("wide", "power"):
        for path in (inputs.WIDE, selftest.POWER):
            assert selftest.main([name, "--out", str(repo.root / path)]) == 1
        assert selftest.main([name]) == 1
