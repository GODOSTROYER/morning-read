"""The commands of this milestone, the capture workflow and the module boundaries."""

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from morning_read import cli, corpus
from morning_read.config import Settings
from tests.morning_read.m1.test_boundaries import SRC, import_graph
from tests.morning_read.m2.test_corpus import frozen, opening, snapshot_root

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    return tmp_path


def run(*args: str, code: int = 0) -> str:
    result = CliRunner().invoke(cli.app, list(args))
    assert result.exit_code == code, result.output
    return result.output


def test_a_capture_without_network_reports_each_board_and_fails(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    (root / "data").mkdir()
    (root / "data" / "boards.yaml").write_text("lever:\n  - {board: tools, company: Tools}\n")
    output = run("capture", "--date", "2026-12-25", code=1)
    assert "lever:tools error" in output and "1 error" in output


def test_freeze_verify_and_a_bad_date(root: Path) -> None:
    snapshot_root(root)
    output = run("freeze", "--date", "2026-12-25")
    assert "in India: 5" in output
    # Two companies cannot fill a corpus, so a tiny one fails its floor and says so.
    output = run("corpus-verify", code=1)
    assert "below the floor of 400" in output and "MISSED" in output
    assert "already frozen" in run("freeze", "--date", "2026-12-25", code=2)
    assert "error" in run("freeze", "--date", "yesterday", code=2)


@pytest.mark.parametrize("scored", [False, True])
def test_verify_lock_and_remove(root: Path, scored: bool) -> None:
    settings = frozen(root, 650)
    assert "corpus-verify: passed" in run("corpus-verify")
    assert "nothing new" in run("corpus-lock")
    if scored:
        (root / "evals").mkdir(exist_ok=True)
        (root / "evals/panel_use.jsonl").write_text(json.dumps({"policy": "base"}) + "\n")
    gone = opening(7).opening_id
    output = run("remove", "--opening", gone, "--date", "2027-01-10")
    # `make report` stops once a scored input has changed, so the steps are in the handover.
    assert "'After a removal' in docs/HANDOVER.md" in output
    if scored:
        assert "A scored run exists" in output
        assert "make report" not in output + run("remove", "--help")
    else:
        assert "No scored run exists" in output
        assert "make report" in output and "make report" not in run("remove", "--help")
    assert [r.opening_id for r in corpus.read_removals(settings)] == [gone]
    assert "corpus-verify: passed" in run("corpus-verify")
    assert "not in the corpus" in run("remove", "--opening", gone, code=2)


def test_the_capture_workflow_starts_only_by_hand_and_keeps_no_text() -> None:
    text = (ROOT / ".github" / "workflows" / "capture.yml").read_text("utf-8")
    workflow = yaml.safe_load(text)
    assert list(workflow[True]) == ["workflow_dispatch"]  # YAML reads the key `on` as true
    assert workflow["permissions"] == {"contents": "read"}
    uploads = [
        step["with"]["path"]
        for job in workflow["jobs"].values()
        for step in job["steps"]
        if "upload-artifact" in step.get("uses", "")
    ]
    assert uploads == ["data/raw/*/manifest.json"]


MAY_IMPORT = {
    "sources": {"schemas"},
    "sources.greenhouse": {"schemas", "sources"},
    "sources.lever": {"schemas", "sources"},
    "sources.ashby": {"schemas", "sources"},
    "capture": {"schemas", "config", "text", "sources"},
    "mornings": {"schemas"},
    "corpus": {"schemas", "config", "text", "sources", "capture", "mornings"},
}


@pytest.mark.parametrize("module", sorted(MAY_IMPORT))
def test_modules_import_only_what_the_table_allows(module: str) -> None:
    imports = import_graph(SRC)[f"morning_read.{module}"]
    own = {name.removeprefix("morning_read.") for name in imports if "morning_read." in name}
    assert {name for name in own if not name.startswith("sources.")} <= MAY_IMPORT[module]


def test_the_committed_corpus_holds_only_the_opening_record() -> None:
    settings = Settings(ROOT)
    path = settings.frozen / "openings.jsonl"
    if not path.exists():
        pytest.skip("no corpus yet")
    for line in path.read_text("utf-8").splitlines():
        row = json.loads(line)
        assert all(len(value) <= 400 for value in row.values() if isinstance(value, str))
