"""`data/refetch_status.jsonl`: what a later refetch saw, kept apart from the frozen files."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from morning_read import capture, cli, cli_capture, corpus, mornings
from morning_read.config import Settings
from tests.morning_read.m1.test_boundaries import SRC, import_graph
from tests.morning_read.m2.test_corpus import DATE, Boards, captured, frozen, opening

ALL = [f"lever:tools:job-{n}" for n in range(12)]


def rows(settings: Settings) -> list[dict[str, str]]:
    text = (settings.data / "refetch_status.jsonl").read_text("utf-8")
    return [json.loads(line) for line in text.splitlines()]


def refetch(settings: Settings, boards: Boards, date: str) -> None:
    hashes = {row.opening_id: row.content_hash for row in corpus.read_openings(settings)}
    found = capture.refetch(settings, hashes, date, boards.get(settings))
    corpus.write_refetch_status(settings, found, date)


def test_no_file_means_as_captured(tmp_path: Path) -> None:
    assert corpus.refetch_status(tmp_path) == {}


def test_a_refetch_records_a_status_for_every_opening_and_rewrites_it(tmp_path: Path) -> None:
    settings, boards = captured(tmp_path)
    before = {path.name: path.read_bytes() for path in settings.frozen.iterdir()}
    changed, gone = boards.postings[2], boards.postings[3]
    was = changed["description"]
    changed["description"] = "<p>Another duty.</p>"
    boards.postings.remove(gone)
    refetch(settings, boards, "2026-12-30")

    assert [row["opening_id"] for row in rows(settings)] == sorted(ALL)
    assert all(set(row) == {"opening_id", "checked_at", "status"} for row in rows(settings))
    assert {row["checked_at"] for row in rows(settings)} == {"2026-12-30"}
    status = corpus.refetch_status(settings.data)
    assert {i: s for i, s in status.items() if s != "live"} == {
        "lever:tools:job-2": "changed",
        "lever:tools:job-3": "missed",
    }

    refetch(settings, boards, "2026-12-30")
    assert corpus.refetch_status(settings.data)["lever:tools:job-3"] == "gone"

    changed["description"] = was
    boards.postings.append(gone)
    boards.postings.append({**gone, "id": "job-new"})  # not in the corpus, so not in the file
    refetch(settings, boards, "2026-12-31")
    assert corpus.refetch_status(settings.data) == dict.fromkeys(sorted(ALL), "live")
    assert {row["checked_at"] for row in rows(settings)} == {"2026-12-31"}
    assert {path.name: path.read_bytes() for path in settings.frozen.iterdir()} == before


def test_a_board_that_cannot_be_read_keeps_what_was_last_seen(tmp_path: Path) -> None:
    settings, boards = captured(tmp_path)
    hashes = {row.opening_id: row.content_hash for row in corpus.read_openings(settings)}

    def broken(url: str) -> object:
        raise ValueError("no answer")

    unread = capture.refetch(settings, hashes, "2026-12-29", broken)
    corpus.write_refetch_status(settings, unread, "2026-12-29")
    assert rows(settings) == []  # nothing is known, so nothing is claimed

    gone = boards.postings.pop(3)
    refetch(settings, boards, "2026-12-30")
    seen = rows(settings)
    unread = capture.refetch(settings, hashes, "2026-12-31", broken)
    corpus.write_refetch_status(settings, unread, "2026-12-31")
    assert rows(settings) == seen

    # The failed poll counts for nothing: neither as the second miss nor as a sight of the job.
    refetch(settings, boards, "2027-01-01")
    assert corpus.refetch_status(settings.data)["lever:tools:job-3"] == "gone"
    refetch(settings, boards, "2027-01-02")
    assert corpus.refetch_status(settings.data)["lever:tools:job-3"] == "gone"
    boards.postings.append(gone)
    refetch(settings, boards, "2027-01-03")
    boards.postings.remove(gone)
    refetch(settings, boards, "2027-01-04")  # seen in between, so this is a first miss again
    assert corpus.refetch_status(settings.data)["lever:tools:job-3"] == "missed"


def test_an_empty_reply_never_records_a_job_as_missed_or_gone(tmp_path: Path) -> None:
    settings, boards = captured(tmp_path)
    shutil.rmtree(settings.raw)  # a fresh clone has no snapshot to compare with
    refetch(settings, boards, "2026-12-29")
    seen = rows(settings)
    shutil.rmtree(settings.raw)
    boards.postings.clear()
    for date in ("2026-12-30", "2026-12-31"):
        refetch(settings, boards, date)
        shutil.rmtree(settings.raw)
        assert rows(settings) == seen


def test_a_removed_opening_is_never_in_the_file(tmp_path: Path) -> None:
    settings, boards = captured(tmp_path)
    refetch(settings, boards, "2026-12-30")
    result = corpus.remove(settings, "lever:tools:job-1", "2026-12-31")
    assert "data/refetch_status.jsonl" in result.changed
    left = sorted(set(ALL) - {"lever:tools:job-1"})
    assert [row["opening_id"] for row in rows(settings)] == left
    refetch(settings, boards, "2027-01-01")
    assert [row["opening_id"] for row in rows(settings)] == left


def test_the_command_writes_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, boards = captured(tmp_path)
    del boards.postings[3]
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    get = boards.get(settings)
    monkeypatch.setattr(cli_capture.capture, "PoliteGet", lambda *args: get)
    result = CliRunner().invoke(cli.app, ["refetch", "--date", "2026-12-30"])
    assert result.exit_code == 0, result.output
    assert "missed once: lever:tools:job-3" in result.output
    assert "run `mr refetch` again" in result.output and "gone: 0" in result.output
    result = CliRunner().invoke(cli.app, ["refetch", "--date", "2026-12-30"])
    assert "gone: lever:tools:job-3" in result.output and "gone: 1" in result.output
    assert "run `mr refetch` again" not in result.output
    assert corpus.refetch_status(settings.data)["lever:tools:job-3"] == "gone"
    assert {row["checked_at"] for row in rows(settings)} == {"2026-12-30"}


GOOD = [
    {"opening_id": opening(n).opening_id, "checked_at": "2026-12-30", "status": status}
    for n, status in ((0, "missed"), (40, "gone"), (80, "changed"))
]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, None),
        ({"opening_id": "lever:nobody:1"}, "not in the corpus"),
        ({"status": "closed"}, "row 1"),
        ({"checked_at": "yesterday"}, "row 1"),
        ({"checked_at": "2026-12-24"}, "before the capture"),
        ({"url": "https://example.invalid"}, "row 1"),
        ({"opening_id": GOOD[2]["opening_id"]}, "not in order"),
        ({"opening_id": GOOD[1]["opening_id"]}, "not in order"),
        (None, "row 1"),
    ],
)
def test_verify_checks_the_file(
    tmp_path: Path, change: dict[str, str] | None, expected: str | None
) -> None:
    settings = frozen(tmp_path, 650)
    first = "[1" if change is None else json.dumps({**GOOD[0], **change})
    text = "\n".join([first, *map(json.dumps, GOOD[1:])]) + "\n"
    (settings.data / "refetch_status.jsonl").write_text(text)
    problems = [p for p in corpus.verify(settings).problems if "refetch_status" in p]
    assert (problems == []) if expected is None else (expected in " ".join(problems))
    assert corpus.verify(settings).problems == problems
    assert DATE < "2026-12-30"


def test_the_web_can_read_the_status_without_reaching_capture() -> None:
    assert mornings.refetch_status is corpus.refetch_status
    imports = import_graph(SRC)["morning_read.mornings"]
    own = {name for name in imports if name.startswith("morning_read")}
    assert own <= {"morning_read", "morning_read.schemas"}


def test_the_licence_scan_accepts_the_file(tmp_path: Path) -> None:
    status = tmp_path / "data" / "refetch_status.jsonl"
    status.parent.mkdir()
    status.write_text("".join(json.dumps(row) + "\n" for row in GOOD))
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    commit = [*identity, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "x"]
    for command in (["init", "-q"], ["add", "--", "data/refetch_status.jsonl"], commit):
        subprocess.run(["git", *command], cwd=tmp_path, check=True, capture_output=True)
    script = SRC.parent / "scripts" / "check_license.py"
    scan = [sys.executable, str(script), "--root", str(tmp_path)]
    done = subprocess.run(scan, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
