"""Facts about the repository itself: locked prompts and pack ids through history, line endings."""

import json
import re
import subprocess
from pathlib import Path

import pytest

from morning_read.model_client import hash_text, read_jsonl

REPO = Path(__file__).resolve().parents[3]
LOCK = "prompts/LOCK.json"
MANIFEST = "fixtures/packs_manifest.jsonl"


def git(root: Path, *args: str) -> str:
    command = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    done = subprocess.run([*command, *args], check=True, capture_output=True)
    return done.stdout.decode("utf-8")


def rewritten_locks(root: Path) -> list[str]:
    """Prompt versions whose locked hash was ever changed or taken out, up to the file on disk.

    Every commit that touched the lock file is compared with the file on disk, side branches that
    were merged included. A shallow clone shows only the history it holds.
    """
    current = json.loads((root / LOCK).read_text("utf-8"))
    problems = set()
    for commit in git(root, "log", "--full-history", "--format=%H", "HEAD", "--", LOCK).split():
        # A commit that deleted the file shows up too, and holds none.
        if git(root, "ls-tree", "--name-only", commit, "--", LOCK):
            for version, digest in json.loads(git(root, "show", f"{commit}:{LOCK}")).items():
                if version not in current:
                    problems.add(f"{version} was locked in {commit[:7]} and is gone")
                elif current[version] != digest:
                    problems.add(f"{version} had another hash in {commit[:7]}")
    return sorted(problems)


def test_no_locked_prompt_hash_ever_changed_or_disappeared() -> None:
    assert json.loads((REPO / LOCK).read_text("utf-8"))
    assert rewritten_locks(REPO) == []


@pytest.mark.parametrize("change", ["rewritten", "removed", "changed and put back"])
def test_a_rewritten_lock_entry_is_found(tmp_path: Path, change: str) -> None:
    old, new = hash_text("Grade."), hash_text("Grade harder.")

    def lock(versions: dict[str, str]) -> None:
        (tmp_path / "prompts").mkdir(exist_ok=True)
        (tmp_path / LOCK).write_text(json.dumps(versions))
        git(tmp_path, "add", LOCK)
        git(tmp_path, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "x")

    git(tmp_path, "init", "-q")
    lock({"judge_fit@1": old})
    lock({"judge_fit@1": old, "judge_fit@2": new})
    assert rewritten_locks(tmp_path) == []
    lock({"judge_fit@2": new} if change == "removed" else {"judge_fit@1": new, "judge_fit@2": new})
    if change == "changed and put back":
        lock({"judge_fit@1": old, "judge_fit@2": new})
    problems = rewritten_locks(tmp_path)
    assert problems and all(problem.startswith("judge_fit@1") for problem in problems)


def test_no_recorded_pack_ever_changed_its_number() -> None:
    """A pack id leads from an answer to what its reader saw, so an id keeps its request."""
    now = read_jsonl(REPO / MANIFEST)
    requests = {row["pack_id"]: row["request_hash"] for row in now}
    assert len(requests) == len(now) == len(set(requests.values())) >= 268
    for commit in git(REPO, "log", "--full-history", "--format=%H", "HEAD", "--", MANIFEST).split():
        for line in git(REPO, "show", f"{commit}:{MANIFEST}").splitlines():
            row = json.loads(line)
            assert requests.get(row["pack_id"]) == row["request_hash"], row["pack_id"]


def test_every_text_file_is_checked_out_with_the_same_line_endings() -> None:
    """Hashes of files must not depend on the system that checked them out."""
    for line in git(REPO, "ls-files", "--eol").splitlines():
        about, _, name = line.partition("\t")
        held, _, rule = about.split(maxsplit=2)
        if held == "i/-text":  # binary
            continue
        assert held in ("i/lf", "i/none"), name
        assert "eol=lf" in rule, name


def test_every_setting_that_is_offered_is_read_somewhere() -> None:
    """A name in .env.example that no code reads would do nothing when the owner sets it."""
    offered = re.findall(r"^#?\s*([A-Z][A-Z_]+)=", (REPO / ".env.example").read_text("utf-8"), re.M)
    assert {"MR_MODEL_MODE", "ANTHROPIC_API_KEY"} <= set(offered)
    code = "".join(p.read_text("utf-8") for p in sorted((REPO / "src").rglob("*.py")))
    assert [name for name in offered if f'"{name}"' not in code] == []
