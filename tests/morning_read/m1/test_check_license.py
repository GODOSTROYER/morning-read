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

REPORT = "reports/report.json"
READERS = "data/frozen/reader_fields.jsonl"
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
        (root / name).write_text(text, "utf-8", newline="\n")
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
# Forty short sentences, as a posting has them: over 400 characters in all.
POSTING = " ".join(f"You will own ledger {n}." for n in range(40))
LONG = "characters that LONG_TEXT does not allow"
PACK = {"pack_id": "judge-0001", "items": [{"item_id": "i01", "blocks": {"posting_text": "Hi."}}]}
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
        {READERS: lines({"content_hash": HASH, "span": "in Pune"})},
        "span text",
    ),
    "ten spans under an opening id": (
        {
            REPORT: json.dumps(
                [
                    {"opening_id": "ashby:acme:1", "span": span(n, words=25)["span"]}
                    for n in range(10)
                ]
            )
        },
        "no content_hash",
    ),
    "a list of spans": (
        {REPORT: json.dumps({"content_hash": HASH, "spans": ["w " * 60] * 10})},
        "60 words, limit 25",
    ),
    "a list of quotes": (
        {REPORT: json.dumps({"content_hash": HASH, "quotes": [f"in {n}" for n in range(7)]})},
        "13 distinct spans",
    ),
    "spans by field name": (
        {REPORT: json.dumps({"content_hash": HASH, "spans": {"pay": "w " * 30}})},
        "30 words, limit 25",
    ),
    "posting text in a report": (
        {REPORT: json.dumps({"content_hash": HASH, "posting_text": "w " * 3000})},
        "3000 words",
    ),
    "posting text in the evals folder": (
        {"evals/x.jsonl": lines({"posting_text": "We are hiring."})},
        "no content_hash",
    ),
    "text in a report": (
        {REPORT: json.dumps({"content_hash": HASH, "text": "w " * 30})},
        "30 words, limit 25",
    ),
    "text in reader fields": (
        {READERS: lines({"content_hash": HASH, "text": "in Pune"})},
        "text text in a file",
    ),
    "a report quote marked as invented": (
        {REPORT: json.dumps({"synthetic": True, "rows": [span(1, words=26)]})},
        "26 words, limit 25",
    ),
    "a fixture quote marked as invented": (
        {JUDGE: lines({**FIXTURE, "synthetic": True, "response": {"quote": "in Pune"}})},
        "quote text",
    ),
    "a reader field marked as invented": (
        {READERS: lines({"content_hash": HASH, "synthetic": True, "span": "in Pune"})},
        "span text",
    ),
    "a placeholder hash in a report": (
        {REPORT: json.dumps(span(1, words=26, content_hash="sha256:" + "0" * 64))},
        "26 words, limit 25",
    ),
    "quotes on the report page": (
        {"reports/report.md": "".join(f'- "{span(n, words=20)["span"]}"\n' for n in range(20, 30))},
        "20 quoted words",
    ),
    "curly quotes in the results": (
        {"docs/RESULTS.md": "It says \u201cyou will own the ledger from end to end\u201d here.\n"},
        "9 quoted words",
    ),
    "a block quote on the report page": (
        {"reports/report.md": "Text\n\n> you will own the ledger from\n> end to end\n"},
        "9 quoted words",
    ),
    "a quoted posting on a web page": (
        {
            "reports/report.html": '<p class="a b c d e f g">x <q>you will own the ledger too</q></p>'
        },
        "6 quoted words",
    ),
    "quote in a reference fixture": (
        {
            "fixtures/reference_read/0.jsonl": lines(
                {**FIXTURE, "response": {"fields": [{"quote": "in Pune"}]}}
            )
        },
        "quote text",
    ),
    "quote in an adjudication fixture": (
        {
            "fixtures/adjudicate/0.jsonl": lines(
                {**FIXTURE, "response": {"fields": [{"quote": "in Pune"}]}}
            )
        },
        "quote text",
    ),
    "long string in fields": ({FIELDS: lines({"value": "x" * 401})}, "401 characters"),
    "database": ({"data/build/morning.sqlite": "x"}, "data/build/"),
    "cache": ({"data/cache/x.json": "{}"}, "data/cache/"),
    "unrelated bench": ({"bench/run.py": "x = 1\n"}, "bench/"),
    "unrelated project file": ({"pyproject.elip-match.toml": "x = 1\n"}, "elip-match.toml"),
    "unrelated test": ({"tests/test_x.py": "x = 1\n"}, "tests/test_x.py"),
    "JTH column in capitals": ({"data/x.csv": f"id,{STAGE.upper()}\n"}, STAGE),
    "JTH column in title case": ({"data/x.csv": f"id,{END.title()}\n"}, END),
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
    "a job-board reply kept as test data": (
        {"tests/morning_read/m2/golden/acme.json": json.dumps({"jobs": [{"content": POSTING}]})},
        LONG,
    ),
    "a description in a report": ({REPORT: json.dumps({"description": POSTING})}, LONG),
    "posting text as a name": ({REPORT: json.dumps({POSTING: 1})}, LONG),
    "posting text in a csv": ({"data/x.csv": f'id,body\n1,"{POSTING}"\n'}, LONG),
    "posting text in a yaml": ({"tests/x.yaml": f"jobs:\n  - body: {POSTING}\n"}, LONG),
    "posting text in a txt": ({"fixtures/x.txt": POSTING.replace(". ", ".\n\n")}, LONG),
    "posting text in a file of no known kind": ({"tests/x.dat": POSTING}, LONG),
    "posting text in a test": ({"tests/a/test_x.py": f"BODY = (\n    '{POSTING}'\n)\n"}, LONG),
    "posting text in a script": ({"tests/x.cjs": f"const body = `{POSTING}`;\n"}, LONG),
    "posting text on a page": ({"reports/x.html": f"<p>{POSTING}</p>\n"}, LONG),
    "posting text beside an allowed key": (
        {"data/frozen/people.jsonl": lines({"turns": [{"text": "Hi."}], "note": POSTING})},
        LONG,
    ),
    "more than a listed place may hold": (
        {"data/frozen/people.jsonl": lines({"turns": [{"text": "w " * 501}]})},
        LONG,
    ),
    "a file that is not text": ({"data/x.bin": "a\0b"}, "not a text file"),
    "a database by name": ({"docs/x.sqlite3": "x"}, "a database file"),
    "a database by content": ({"docs/x.dat": "SQLite format 3\0"}, "a database file"),
    "a pack outside the work folder": ({"docs/keep.json": json.dumps(PACK)}, "a pack or a work"),
    "a pack under another ending": ({"src/keep.txt": json.dumps(PACK, indent=1)}, "a pack or"),
    "a pack inside a list": ({"evals/keep.json": json.dumps([{"x": PACK}])}, "a pack or a work"),
    "work items": ({"evals/i.jsonl": lines({"blocks": {"posting_text": "Hi."}})}, "a pack or a"),
    "an answer file": (
        {"docs/a.json": json.dumps({"pack_id": "judge-0001", "answers": {"i01": {}}})},
        "an answer file",
    ),
    "a pem file": ({"docs/x.pem": "x"}, "a file for keys or passwords"),
    "a credentials file": ({"src/credentials.json": "{}"}, "a file for keys or passwords"),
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


# In two parts, so that this file holds nothing that looks like a key.
KEYS = {
    "an Anthropic key": ("sk-ant-", "api03-" + "aB3_" * 8),
    "an OpenAI key": ("sk-", "proj-" + "aB3d" * 10),
    "a GitHub token": ("ghp_", "aB3d" * 9),
    "a GitLab token": ("glpat-", "aB3d" * 5),
    "an AWS key id": ("AKIA", "ABCD" * 4),
    "a Google key": ("AIza", "aB3d_" * 7),
    "a Slack token": ("xoxb-", "1234567890-abc"),
    "a Hugging Face token": ("hf_", "aBcD" * 9),
    "a signed web token": ("eyJ", "hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3.c2lnbmF0dXJl"),
    "a private key": ("-----BEGIN ", "RSA PRIVATE KEY-----"),
    "a password in an address": ("postgres:", "//me:hunter22@db.example/x"),
    "a value assigned to a key, token or password": ("API_KEY = ", '"' + "aB3d" * 7 + '"'),
}


@pytest.mark.parametrize("kind", sorted(KEYS))
def test_a_secret_is_found_in_files_and_history_and_never_printed(
    repo: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    secret = "".join(KEYS[kind])
    commit(repo, {"src/x.py": f"# {secret}\n"})
    code, out = run(repo, capsys)
    assert code == 1 and f"[files] src/x.py: looks like {kind}" in out
    commit(repo, {"src/x.py": "x = 1\n"})
    code, history = run(repo, capsys)
    assert code == 1 and "[history " in history and f"looks like {kind}" in history
    assert KEYS[kind][1] not in out + history


def test_every_kind_of_secret_has_a_test() -> None:
    assert KEYS.keys() == check_license.SECRETS.keys()


def test_names_and_hashes_are_not_taken_for_secrets(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = (
        'api_key = settings.anthropic_api_key_from_environment\ntoken = "[name]"\n'
        f'ANTHROPIC_API_KEY=\ncontent = "{HASH}"\nurl = "http://localhost:8000/x@y"\n'
        "disk-usage-of-all-the-many-folders-here = 1\n"
    )
    passes(repo, capsys, {"src/x.py": text, ".env.example": "ANTHROPIC_API_KEY=\n"})


def test_the_places_for_long_text_are_these() -> None:
    """A place on this list may hold a posting unseen, so it grows only on purpose."""
    listed = [(path, key, most) for path, key, most, _ in check_license.LONG_TEXT]
    assert listed == [
        (r"data/frozen/people\.jsonl", r"turns\.text", 1000),
        (r"fixtures/write_person/\w\.jsonl", r"response\.turns\.text", 1000),
        (r"fixtures/write_planted/\w\.jsonl", r"response\.(person|posting)_text", 8000),
        (r"reports/fields\.json", r"note", 800),
        (r"reports/sim\.json", r"assumptions(\.\w+)*", 800),
        (r"tests/morning_read/m2/golden/greenhouse\.json", r"jobs\.content", 500),
        (r"tests/morning_read/m9/fixtures/jth_invented_40\.note\.md", r"", 1000),
        (r"tests/.*\.py", r"docstring", 800),
        (r"tests/morning_read/m1/test_boundaries\.py", r"DECIDE", 2000),
        (r"tests/morning_read/r1/test_browser\.py", r"wide|script", 1500),
    ]
    assert check_license.MAX_STRING == 400
    assert check_license.TEXT_FOLDERS == ("data/", "fixtures/", "reports/", "tests/")


def test_long_text_passes_only_where_it_is_listed(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = lines({"turns": [{"text": POSTING}]})
    passes(repo, capsys, {"data/frozen/people.jsonl": said})
    passes(
        repo, capsys, {"tests/a/test_x.py": f'def test_x() -> None:\n    """{POSTING[:700]}"""\n'}
    )
    commit(repo, {"data/frozen/persons.jsonl": said})
    assert LONG in run(repo, capsys)[1]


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


def passes(root: Path, capsys: pytest.CaptureFixture[str], files: dict[str, str]) -> None:
    commit(root, files)
    code, out = run(root, capsys)
    assert code == 0, out


def test_a_hash_that_stands_for_posting_text_is_not_posting_text(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fixture names its blocks by hash, under the block's name. A hash quotes nothing."""
    row = {**FIXTURE, "input_refs": {"posting": HASH, "posting_text": "sha256:" + "5e" * 32}}
    passes(repo, capsys, {"fixtures/read_posting/0.jsonl": lines(row)})


def test_posting_text_under_a_reference_key_is_still_found(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    row = {**FIXTURE, "input_refs": {"posting": HASH, "posting_text": "Senior engineer in Pune"}}
    commit(repo, {"fixtures/read_posting/0.jsonl": lines(row)})
    code, out = run(repo, capsys)
    assert code == 1 and "may hold only offsets" in out


def test_spans_repeated_in_a_report_without_offsets_count_once(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [span(n, words=16) for n in range(6)]  # 96 words
    short = [{"content_hash": HASH, "span": row["span"]} for row in rows]
    table = "| field | quote |\n|---|---|\n"
    page = table + "".join(f'| pay | "{row["span"]}" |\n' for row in rows)
    passes(
        repo,
        capsys,
        {FIELDS: lines(*rows), REPORT: json.dumps({"traces": short}), "reports/report.md": page},
    )


def test_a_span_removed_from_the_fields_may_not_stay_on_a_page(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = {"reports/report.md": f'"{span(1, words=9)["span"]}"\n'}
    passes(repo, capsys, {FIELDS: lines(span(1, words=9)), **page})
    commit(repo, {FIELDS: lines(span(2))})
    code, out = run(repo, capsys)
    assert code == 1 and "[files] reports/report.md" in out


def test_words_of_invented_people_may_be_quoted(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = "I am back in Jaipur for now, said Asha Rao, and I want hybrid work"
    turn = {"turn": 1, "speaker": "person", "text": said}
    passes(
        repo,
        capsys,
        {
            "data/frozen/people.jsonl": lines({"turns": [turn], "synthetic": True}),
            "evals/messages.jsonl": lines({"text": "Nothing below 40 lakh from now on, please"}),
            "fixtures/write_person/0.jsonl": lines({"response": {"turns": [turn]}}),
            REPORT: json.dumps(
                {
                    "turns": [turn],
                    "events": [{"source_quote": "back in Jaipur for  now, said [name], and I"}],
                    "message": {"text": "Nothing below 40 lakh from now on, please"},
                }
            ),
            "reports/report.md": "> I am back in Jaipur for now\n",
        },
    )


def test_a_quote_that_nobody_invented_said_is_found(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {REPORT: json.dumps({"source_quote": "[name] will own the ledger"})})
    code, out = run(repo, capsys)
    assert code == 1 and "no content_hash" in out


def test_a_reader_field_must_have_the_shape_of_its_record(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    example = REPO / "tests/morning_read/m1/examples/ReaderField.valid.json"
    row = json.loads(example.read_text("utf-8"))
    passes(repo, capsys, {READERS: lines(row)})
    commit(repo, {READERS: lines({**row, "note": "secretword"})})
    code, out = run(repo, capsys)
    assert code == 1 and "row 1 is not a reader field" in out and "secretword" not in out


def test_a_breach_on_another_branch_is_found(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repo, "checkout", "-q", "-b", "side")
    commit(repo, {"data/raw/x.json": "{}"})
    git(repo, "checkout", "-q", "-")
    code, out = run(repo, capsys)
    assert code == 1 and "history" in out and "data/raw/" in out


def test_a_shallow_clone_is_reported(
    repo: Path, tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "shallow" not in run(repo, capsys)[1]
    commit(repo, {"README.md": "Later.\n"})
    copy = tmp_path_factory.mktemp("clone") / "copy"
    git(repo, "clone", "-q", "--depth", "1", f"file://{repo}", str(copy))
    code, out = run(copy, capsys)
    assert code == 0 and "shallow clone: only 1 commits" in out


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


def test_a_cleared_file_version_is_one_blob_with_one_finding_and_no_quoted_text() -> None:
    """History is never rewritten, so a wrong finding on an old file version is cleared by name.

    Each cleared version must exist in this repository, raise exactly the finding it was cleared
    for, and hold nothing under a text key but the line our own code wrote.
    """
    root = REPO
    assert set(check_license.READ_AND_CLEARED) == {
        ("reports/fields.json", "62ceb2a8476f21fc3cd03c60c59de2abc476c240")
    }
    for (path, blob), finding in check_license.READ_AND_CLEARED.items():
        done = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-p", blob],
            capture_output=True,
            encoding="utf-8",
        )
        assert done.returncode == 0, "this test needs the full history (fetch-depth: 0)"
        problems = check_license.inspect(path, done.stdout, check_license.Known()).problems
        assert problems == [finding]
        assert json.loads(done.stdout)["checked_by_a_person"] == {
            "agrees": 0,
            "checked": 0,
            "planned": 50,
            "text": "checked by a person: 0 of 50",
        }


def test_the_same_finding_on_any_other_file_version_still_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, {"reports/fields.json": json.dumps({"note": {"text": "checked by a person"}})})
    code, out = run(repo, capsys)
    assert code == 1 and "no known source" in out


def test_this_repository_passes_from_the_command_line() -> None:
    done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
