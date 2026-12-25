"""`scripts/check_license.py` finds each planted breach, in the files and in git history."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "check_license.py"
_spec = importlib.util.spec_from_file_location("check_license", SCRIPT)
assert _spec and _spec.loader
check_license = importlib.util.module_from_spec(_spec)
sys.modules["check_license"] = check_license
_spec.loader.exec_module(check_license)

HASH = "sha256:" + "0123456789abcdef" * 4
OTHER = "sha256:" + "fedcba9876543210" * 4
FIELDS = "data/frozen/fields.jsonl"
JUDGE = "fixtures/judge_fit/a.jsonl"
STAGE, END = "last_stage" + "_reached", "end_of" + "_process_date"


def git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    command = ["git", *identity, "-c", "commit.gpgsign=false", *args]
    subprocess.run(command, cwd=root, check=True, capture_output=True)


def span(n: int, words: int = 3, start: int | None = None, **changes: Any) -> dict[str, Any]:
    text = " ".join([f"w{n}"] * words)
    begin = 1000 * n if start is None else start
    row = {"content_hash": HASH, "name": "pay", "span": text}
    return {**row, "start": begin, "end": begin + len(text), **changes}


def lines(*rows: Any) -> str:
    return "".join(json.dumps(row) + "\n" for row in rows)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    commit(tmp_path, {FIELDS: lines(*(span(n) for n in range(6))), "README.md": "Hello.\n"})
    return tmp_path


def commit(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
        git(root, "add", "-f", "--", name)
    git(root, "commit", "-q", "-m", "x")


def run(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = check_license.main(["--root", str(root)])
    return code, capsys.readouterr().out


def test_a_repository_inside_the_limits_passes(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [span(n, words=16, content_hash=OTHER) for n in range(6)]  # 96 words, 6 spans
    commit(repo, {"reports/report.json": json.dumps({"traces": rows})})
    code, out = run(repo, capsys)
    assert code == 0, out


FIXTURE = {"input_refs": {"posting": HASH}, "task": "judge_fit"}
BREACHES: dict[str, tuple[dict[str, str], str]] = {
    "26-word span": ({FIELDS: lines(span(1, words=26))}, "26 words, limit 25"),
    "201-character span": ({FIELDS: lines(span(1, span="x" * 201))}, "201 characters, limit 200"),
    "two files, 4 spans each": (
        {
            FIELDS: lines(*(span(n) for n in range(4))),
            "reports/report.json": json.dumps([span(n) for n in range(4, 8)]),
        },
        "8 distinct spans, limit 6",
    ),
    "101 span words": (
        {FIELDS: lines(*(span(n, words=w) for n, w in enumerate((25, 25, 25, 25, 1))))},
        "101 span words, limit 100",
    ),
    "overlapping spans": (
        {FIELDS: lines(span(1, start=100), span(2, start=105))},
        "overlapping spans",
    ),
    "quote in a judge fixture": (
        {JUDGE: lines({**FIXTURE, "response": {"grade": 2, "quote": "in Pune"}})},
        "quote text",
    ),
    "quote in a posting fixture": (
        {
            "fixtures/read_posting/0.jsonl": lines(
                {**FIXTURE, "response": {"fields": [{"quote": "in Pune"}]}}
            )
        },
        "quote text",
    ),
    "span text in reader fields": (
        {"data/frozen/reader_fields.jsonl": lines({"content_hash": HASH, "span": "in Pune"})},
        "span text",
    ),
    "raw file": ({"data/raw/2026-12-26/x.json": "{}"}, "data/raw/"),
    "licensed file": ({"data/licensed/jth.csv": "a"}, "data/licensed/"),
    "pack": ({"work/packs/judge-0001.json": "{}"}, "work/"),
    "private report": ({"reports/private/jth.json": "{}"}, "reports/private/"),
    "secret file": ({".env": "A=1"}, ".env"),
    "denied path": ({"src/elip_match/x.py": "x = 1\n"}, "elip_match"),
    "denied notes": ({"docs/reviews/x.md": "x"}, "docs/reviews"),
    "denied literature": ({"docs/literature/x.md": "x"}, "docs/literature"),
    "denied string": ({"docs/NOTES.md": "from djinni\n"}, "djinni"),
    "denied string outside section 1": (
        {"docs/MILESTONES.md": "## 1. Before\nok\n## 2. Then\ndjinni\n"},
        "djinni",
    ),
    "JTH stage column": ({"data/x.csv": f"id,{STAGE}\n"}, STAGE),
    "JTH date column": ({"src/morning_read/x.py": f"A = '{END}'\n"}, END),
    "long string in openings": (
        {"data/frozen/openings.jsonl": lines({"title": "x" * 401})},
        "401 characters",
    ),
    "long string in a judge fixture": (
        {JUDGE: lines({**FIXTURE, "response": {"why": "x" * 401}})},
        "401 characters",
    ),
    "broken data file": ({FIELDS: "{oops\n"}, "not valid JSON"),
}


@pytest.mark.parametrize("name", sorted(BREACHES))
def test_each_breach_fails_and_is_named(
    repo: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    files, expected = BREACHES[name]
    commit(repo, files)
    code, out = run(repo, capsys)
    assert code == 1
    assert expected in out
    assert any(file in out for file in files)


@pytest.mark.parametrize("name", sorted(BREACHES))
def test_a_breach_that_was_deleted_later_is_still_found_in_history(
    repo: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    files, expected = BREACHES[name]
    commit(repo, files)
    for file in files:
        git(repo, "rm", "-q", "-f", "--", file)
    git(repo, "commit", "-q", "-m", "remove")
    code, out = run(repo, capsys)
    assert code == 1
    assert expected in out and "history" in out


def test_a_staged_file_is_checked_before_it_is_committed(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "data/raw").mkdir(parents=True)
    (repo / "data/raw/x.txt").write_text("x")
    assert run(repo, capsys)[0] == 0  # untracked files are nobody's business
    git(repo, "add", "-f", "data/raw/x.txt")
    assert run(repo, capsys)[0] == 1


def test_output_never_repeats_posting_text(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    commit(repo, {FIELDS: lines(span(1, span="secretword " * 26))})
    code, out = run(repo, capsys)
    assert code == 1 and "secretword" not in out


def test_invented_postings_are_exempt_from_the_quote_rules(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    long_text = "An invented posting. " * 40
    planted_hash = check_license.hash_text(long_text)
    commit(
        repo,
        {
            "evals/planted.jsonl": lines({"posting_text": long_text, "synthetic": True}),
            "data/frozen/openings.jsonl": lines({"content_hash": OTHER, "synthetic": True}),
            JUDGE: lines(
                {"input_refs": {"posting": planted_hash}, "response": {"quote": "An invented"}},
                {"input_refs": {"posting": OTHER}, "response": {"quote": "Also invented"}},
            ),
        },
    )
    code, out = run(repo, capsys)
    assert code == 0, out


def test_the_places_that_may_name_denied_things_pass(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(
        repo,
        {
            ".gitignore": "djinni\n",
            "docs/MILESTONES.md": "## 1. Before\nthe string djinni\n## 2. Then\nok\n",
            "docs/DATA.md": f"{STAGE}, {END}\n",
            "src/morning_read/adapters/jth.py": f"A = '{STAGE}'\n",
            "tests/morning_read/m9/test_jth.py": f"A = '{END}'\n",
        },
    )
    code, out = run(repo, capsys)
    assert code == 0, out


def test_spans_are_counted_per_commit_not_summed_over_revisions(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {FIELDS: lines(*(span(n) for n in range(10, 16)))})
    assert run(repo, capsys)[0] == 0


def test_a_folder_without_git_is_an_error_not_a_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(tmp_path, capsys)[0] == 2


def test_this_repository_passes_from_the_command_line() -> None:
    done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
