"""`mr preflight`, `mr packs` and `mr prompts`, run through the command line."""

import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from morning_read import cli, packs, preflight
from morning_read.config import load_settings
from morning_read.model_client import hash_text

HOSTS = ["boards-api.greenhouse.io", "api.lever.co", "api.ashbyhq.com", "cdn.playwright.dev"]


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    (tmp_path / "prompts").mkdir()
    return tmp_path


def run(*args: str, code: int = 0) -> str:
    result = CliRunner().invoke(cli.app, list(args))
    assert result.exit_code == code, result.output
    return result.output


def test_preflight_makes_one_request_per_host_and_any_reply_counts_as_reachable() -> None:
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        assert request.headers["User-Agent"] == "morning-read/0.1"
        if request.url.host == "api.lever.co":
            raise httpx.ProxyError("403 Forbidden")
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        results = preflight.check_hosts(client)
    assert asked == HOSTS
    assert {name: r.status for name, r in results.items()} == {
        "boards-api.greenhouse.io": "reachable",
        "api.lever.co": "blocked",
        "api.ashbyhq.com": "reachable",
        "cdn.playwright.dev": "reachable",
    }
    assert "403" in results["api.lever.co"].detail


def test_preflight_command_writes_one_word_per_host(root: Path) -> None:
    output = run("preflight")  # sockets are blocked in tests, so every host is
    report = json.loads((root / "reports" / "preflight.json").read_text())
    assert report["hosts"] == dict.fromkeys(HOSTS, "blocked")
    assert set(report) == {"checked_on", "hosts"}
    assert all(host in output for host in HOSTS)


def test_packs_commands_go_from_items_to_fixtures(root: Path) -> None:
    (root / "prompts" / "read_person@1.md").write_text("Read the person.")
    run("prompts", "lock", "read_person@1")
    text = "I will not work onsite."
    item = packs.WorkItem({"person_text": text}, {"person": hash_text(text)})
    settings = load_settings({"MR_ROOT": str(root)})
    packs.write_items(settings, "read_person", [item])

    assert "to export: 1" in run("packs", "plan", "--task", "read_person")
    assert not settings.packs.exists()
    assert "system-reader-0001" in run("packs", "export", "--task", "read_person")
    settings.answers.mkdir()
    answers = {"i01": {"task": "read_person", "events": [], "not_understood": []}}
    row = {
        "pack_id": "system-reader-0001",
        "agent_run_id": "system-reader-run-0001",
        "answers": answers,
    }
    (settings.answers / "system-reader-0001.json").write_text(json.dumps(row))
    assert "accepted: 1" in run("packs", "import", "--task", "read_person")
    assert "read_person" in run("packs", "status")
    assert "nothing to export" in run("packs", "export", "--task", "read_person")


def test_commands_explain_what_is_missing(root: Path) -> None:
    assert "no locked prompt" in run("packs", "plan", "--task", "judge_fit", code=2)
    assert "no task called" in run("packs", "status", "--task", "guess", code=2)
    (root / "prompts" / "judge_fit@1.md").write_text("Grade.")
    run("prompts", "lock", "judge_fit@1")
    assert "no work items" in run("packs", "plan", "--task", "judge_fit", code=2)


def test_a_locked_prompt_cannot_be_relocked_from_the_command_line(root: Path) -> None:
    path = root / "prompts" / "judge_fit@1.md"
    path.write_text("Grade.")
    run("prompts", "lock", "judge_fit@1")
    run("prompts", "check")
    path.write_text("Grade harder.")
    assert "is locked" in run("prompts", "lock", "judge_fit@1", code=2)
    assert "template changed" in run("prompts", "check", code=1)


def test_the_newest_locked_version_is_the_default(root: Path) -> None:
    for version in (1, 2, 10):
        (root / "prompts" / f"judge_fit@{version}.md").write_text(f"Grade {version}.")
        run("prompts", "lock", f"judge_fit@{version}")
    assert cli.newest_prompt(load_settings(), "judge_fit") == "judge_fit@10"


def test_a_pack_is_closed_from_the_command_line(root: Path) -> None:
    (root / "prompts" / "read_person@1.md").write_text("Read the person.")
    run("prompts", "lock", "read_person@1")
    text = "I will not work onsite."
    item = packs.WorkItem({"person_text": text}, {"person": hash_text(text)})
    packs.write_items(load_settings(), "read_person", [item])
    run("packs", "export", "--task", "read_person")
    command = ("packs", "import", "--task", "read_person", "--close")
    assert "rejected: 1" in run(*command, "system-reader-0001")
    assert "closed already" in run(*command, "system-reader-0001", code=2)
    assert "system-reader-0002" in run("packs", "export", "--task", "read_person")
    assert "read_person" in run("packs", "short-quotes")
