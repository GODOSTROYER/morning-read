"""`scripts/check_claims.py` finds each kind of claim the rules forbid, and only those."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path, PureWindowsPath

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "check_claims.py"
_spec = importlib.util.spec_from_file_location("check_claims", SCRIPT)
assert _spec and _spec.loader
check_claims = importlib.util.module_from_spec(_spec)
sys.modules["check_claims"] = check_claims
_spec.loader.exec_module(check_claims)

FORBIDDEN = [
    ("R6", "This is the first tool of its kind."),
    ("R6", "It is the only release check for career agents."),
    ("R6", "The first project to replay matching rules."),
    ("R6", "Nobody else has built this."),
    ("R6", "No other project measures it."),
    ("R6", "A novel approach, never been done before."),
    ("R6", "It is not only a check but the first of its kind."),
    ("R6", "It is the\nonly   system that\ndoes this."),
    ("R6", "We are the only team doing this."),
    ("R6", "We're the only people who measure it."),
    ("R6", "It is the only open-source release gate for matching."),
    ("R6", "This is the first public, replayable release gate."),
    ("R1", "Elip struggles with seniority."),
    ("R1", "Elip misreads minimums."),
    ("R1", "Elip often overlooks pay."),
    ("R1", "Elip sends too many jobs."),
    ("R1", "Elip's matches are stale."),
    ("R1", "Elip is slow to learn."),
    ("R1", "Elip sends people the wrong jobs."),
    ("R1", "We found a bug in Elip."),
    ("R1", "Elip does not check dealbreakers."),
    ("R1", "Elip's ranking uses embeddings."),
    ("R1", "Under the hood, Elip runs on a vector database."),
    ("ARCHITECTURE 7", "Search works with OpenSearch."),
    ("ARCHITECTURE 7", "It ships an OpenSearch adapter."),
    ("ARCHITECTURE 3", "The store supports SQLite and Postgres."),
    ("ARCHITECTURE 3", "Tested on PostgreSQL 16."),
    ("SPEC 6", "It handles 5,000 decisions per second."),
    ("SPEC 6", "Scales to millions of people."),
    ("SPEC 6", "Built for high throughput."),
    ("ARCHITECTURE 5", "Haiku reads the fields with 96% accuracy."),
    ("ARCHITECTURE 5", "The accuracy of Sonnet was high."),
    # A denial of something else, or too far away, excuses nothing.
    ("R6", "This is not a toy: it is the first tool of its kind."),
    ("R6", "It needs no key, and it is the only tool of its kind."),
    ("R6", "It works without a network and is the first tool of its kind."),
    ("R6", "There is no doubt this is the first tool of its kind."),
    ("R6", "We do not exaggerate when we say that this is the first tool of its kind."),
    ("R6", "Nothing is hidden (this is the first tool of its kind)."),
    ("ARCHITECTURE 7", "Not a prototype: search works with OpenSearch."),
    ("ARCHITECTURE 3", "No setup is needed, since it supports Postgres."),
    ("ARCHITECTURE 5", "Haiku is not slow, and its accuracy is 96%."),
    ("R1", "This is not an attack, but we found a bug in Elip."),
    # A denial ends where a new subject and verb begin.
    ("R6", "With no key it is the only tool of its kind."),
    ("R6", "Without a key this is the first tool of its kind."),
    ("R6", "With no network the demo is the only tool of its kind."),
    ("R6", "With no key we are the only team doing this."),
    ("ARCHITECTURE 3", "With no setup it supports Postgres."),
    ("ARCHITECTURE 7", "Without setup the search works with OpenSearch."),
    # A "not" inside the claim denies something else.
    ("R6", "It is the first tool, not a service, of its kind."),
    ("R6", "It is the only one not needing a key of its kind."),
    ("ARCHITECTURE 7", "It works with a cluster, or without one, of OpenSearch."),
    ("ARCHITECTURE 5", "Haiku did not need long for its 96% accuracy."),
    ("ARCHITECTURE 3", "It runs on SQLite, not files, and Postgres."),
    ("ARCHITECTURE 5", "Haiku was not slow and had 96% accuracy."),
    # Plain wordings.
    ("R6", "No one has done this before."),
    ("R6", "Nobody has built this."),
    ("R6", "No one has ever measured it."),
    ("R6", "This has not been done before."),
    ("R6", "There is nothing like it."),
    ("R6", "No such tool exists."),
    ("R6", "This is the first-ever check of its sort."),
    ("R6", "We were first to publish the losses."),
    ("R6", "It is a world first."),
    ("R6", "Never before could a team replay a morning."),
    ("R1", "Tryelip misreads minimums."),
    ("R1", "We found a bug in tryelip.com last week."),
    ("R1", "Tryelip.ai misreads minimums."),
    ("R1", "We found a bug in tryelip.ai last week."),
    ("R1", "The matches on www.tryelip.ai are wrong."),
    ("ARCHITECTURE 5", "Fable reads the fields with 96% accuracy."),
    ("ARCHITECTURE 5", "Reading a posting with claude-haiku-5-5 costs $0.0004."),
]

ALLOWED = [
    "This is not the first work of its kind; see the prior art.",
    "stretch-1y is the only primary comparison.",
    "The first release scores everything by code.",
    "The only way to remove that doubt is independent people.",
    "This repository makes no statement about faults in Elip.",
    "Not affiliated with Elip.",
    "This is a proof of work for Elip, built on synthetic people.",
    "Elip is a career agent.",
    "The only change is one line of the policy.",
    "This is the only gate that failed in the run.",
    "The first gate in the list is a hard rule.",
    "[elip-stale-check](https://github.com/x/elip-stale-check) rechecks wrong or closed postings.",
    "Elip Intelligence Lab shows what a preference change does to a list.",
    "No OpenSearch adapter ships.",
    "Version 1 does not support Postgres and was never tested on it.",
    "Limit: 30 POST requests a minute per client.",
    "Answers were recorded by build subagents and say nothing about Haiku or Sonnet quality.",
    "It blocks the change if the harm is measurable.",
    "We do not say that this is the first tool of its kind.",
    "It is neither the first nor the only tool of its kind.",
    "We do not claim it is the only tool of its kind.",
    "No claim is made that this is the first tool of its kind.",
    "Never say that we are the first to test this.",
    "No part of the tool supports Postgres.",
    "It runs without OpenSearch support.",
    "No one has graded a pair yet.",
    "The first thing to check is the limit on pay.",
    "Recorded answers never show the accuracy of Haiku.",
]


@pytest.mark.parametrize(("rule", "sentence"), FORBIDDEN)
def test_a_planted_claim_is_found_under_its_rule(rule: str, sentence: str) -> None:
    text = f"All people are synthetic. {sentence} See the limits page."
    assert rule in {claim.rule for claim, _ in check_claims.find_claims(text)}


@pytest.mark.parametrize("sentence", ALLOWED)
def test_an_honest_sentence_passes(sentence: str) -> None:
    assert check_claims.find_claims(sentence) == []


@pytest.mark.parametrize("name", ["SPEC.md", "PRIOR_ART.md", "DEMO.md"])
def test_the_specification_as_it_stands_makes_no_claim(name: str) -> None:
    text = (REPO / "docs" / name).read_text("utf-8")
    about = {"of its kind", "first or only tool", "we are first or only", "how Elip behaves"}
    found = check_claims.find_claims(text)
    assert [sentence for claim, sentence in found if claim.name in about] == []


def test_every_phrase_names_its_rule_and_reason_and_is_exercised() -> None:
    used = {claim.name for _, s in FORBIDDEN for claim, _ in check_claims.find_claims(s)}
    assert used == {claim.name for claim in check_claims.CLAIMS}
    assert all(claim.rule and claim.reason for claim in check_claims.CLAIMS)


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "docs/PRIOR_ART.md",
        "docs/RESULTS.md",
        "src/morning_read/web/templates/limits.html",
        "reports/report.json",
        "reports/report.md",
    ],
)
def test_every_published_place_is_scanned(
    tmp_path: Path, path: str, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / path
    file.parent.mkdir(parents=True, exist_ok=True)
    claim = "This is the only tool of its kind."
    text = {
        ".json": json.dumps({"metrics": [{"id": "a", "reason": claim}]}),
        ".html": "<p>This is the <b>only</b>\n tool of its kind.</p>{{ x }}",
    }.get(file.suffix, claim)
    file.write_text(text, "utf-8", newline="\n")
    assert check_claims.main(["--root", str(tmp_path)]) == 1
    output = capsys.readouterr().out
    assert path in output and "R6" in output


def test_paths_are_printed_the_same_way_on_every_system(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class WindowsPath(PureWindowsPath):
        def resolve(self) -> "WindowsPath":
            return self

    monkeypatch.setattr(check_claims, "Path", WindowsPath)
    monkeypatch.setattr(check_claims, "published", lambda root: [root / "docs" / "RESULTS.md"])
    monkeypatch.setattr(check_claims, "read_text", lambda path: "The only tool of its kind.")
    assert check_claims.main(["--root", "C:/repo"]) == 1
    assert "docs/RESULTS.md: " in capsys.readouterr().out


def test_private_reports_are_not_read(tmp_path: Path) -> None:
    file = tmp_path / "reports" / "private" / "x.md"
    file.parent.mkdir(parents=True)
    file.write_text("The only tool of its kind.")
    (tmp_path / "README.md").write_text("Hello.")
    assert check_claims.main(["--root", str(tmp_path)]) == 0


def test_a_folder_with_nothing_to_scan_is_an_error(tmp_path: Path) -> None:
    assert check_claims.main(["--root", str(tmp_path)]) == 2


def test_this_repository_passes_from_the_command_line() -> None:
    done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
