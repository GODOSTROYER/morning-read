"""Fail if git holds anything that docs/DATA.md section 5 keeps out of it.

Looks at every tracked file as it is on disk, and at every version of every file in history.
Limits per posting are counted across all files together, once for the files on disk and once
for each commit. Messages name the file and the rule and never repeat the text.

Exit codes: 0 clean, 1 breach found, 2 could not check.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

from morning_read.model_client import hash_text
from morning_read.text import span_problem

MAX_SPANS = 6
MAX_WORDS = 100
MAX_STRING = 400

# Never tracked: raw text, licensed data, work in progress, private notes and secrets.
PRIVATE_PATHS = (
    "data/raw/",
    "data/build/",
    "data/cache/",
    "data/licensed/",
    "work/",
    "reports/private/",
    "research/",
)
SECRET_FILE = re.compile(r"(^|/)\.env(\.(?!example$)[^/]*)?$")
# Unrelated code and notes that share the owner's folder (docs/MILESTONES.md section 1).
DENIED_PATHS = ("elip_match", "docs/literature", "docs/reviews")
DENIED_STRINGS = ("djinni",)
MAY_NAME_DENIED = (
    ".gitignore",
    "scripts/check_license.py",
    "tests/morning_read/m1/test_check_license.py",
)
MILESTONES = "docs/MILESTONES.md"
# Joined here so that this file does not hold the names it looks for.
JTH_COLUMNS = ("_".join(("last", "stage", "reached")), "_".join(("end", "of", "process", "date")))
MAY_NAME_JTH = re.compile(r"^(docs/|src/morning_read/adapters/jth|tests/.*jth)")

POSTING_FIXTURES = re.compile(r"^fixtures/(read_posting|reference_read|adjudicate|judge_fit)/")
READER_FIELDS = "data/frozen/reader_fields.jsonl"
SHORT_STRINGS_ONLY = ("data/frozen/openings.jsonl", "data/frozen/fields.jsonl")
DATA_FOLDERS = ("data/", "fixtures/", "evals/", "reports/")
QUOTE_KEYS = ("span", "quote", "source_quote")
HAS_QUOTE = re.compile(r'"(?:span|quote|source_quote)"\s*:\s*"')
# A hash of one repeated digit is a placeholder in an example, never a real posting.
PLACEHOLDER = re.compile(r"^sha256:([0-9a-f])\1{63}$")


@dataclass(frozen=True)
class Span:
    content_hash: str
    start: int | None
    end: int | None
    text: str


@dataclass
class Findings:
    """What one version of one file holds."""

    problems: list[str] = field(default_factory=list)
    spans: list[Span] = field(default_factory=list)


# --------------------------------------------------------------------------------------
# One file
# --------------------------------------------------------------------------------------


def path_problems(path: str) -> Iterator[str]:
    for prefix in PRIVATE_PATHS:
        if path.startswith(prefix):
            yield f"tracked file under {prefix}"
    if SECRET_FILE.search(path):
        yield "tracked .env file"
    for part in DENIED_PATHS:
        if part in path:
            yield f"denied path {part}"


def string_problems(path: str, text: str) -> Iterator[str]:
    if path not in MAY_NAME_DENIED:
        searched = text
        if path == MILESTONES:
            searched = re.sub(r"^## 1\..*?(?=^## |\Z)", "", text, flags=re.S | re.M)
        for word in DENIED_STRINGS:
            if word in searched.lower():
                yield f"denied string {word}"
    if not MAY_NAME_JTH.match(path):
        for column in JTH_COLUMNS:
            if column in text:
                yield f"JTH column name {column}"


def parse(path: str, text: str) -> list[Any]:
    if path.endswith(".jsonl"):
        return [json.loads(line) for line in text.split("\n") if line.strip()]
    return [json.loads(text)]


def walk(
    value: Any, content_hash: str | None = None, synthetic: bool = False
) -> Iterator[tuple[dict[str, Any], str | None, bool]]:
    """Every object, with the posting it belongs to and whether it is marked as invented."""
    if isinstance(value, dict):
        refs = value.get("input_refs")
        own = value.get("content_hash") or (refs.get("posting") if isinstance(refs, dict) else None)
        content_hash = own if isinstance(own, str) else content_hash
        synthetic = synthetic or value.get("synthetic") is True
        yield value, content_hash, synthetic
        for child in value.values():
            yield from walk(child, content_hash, synthetic)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child, content_hash, synthetic)


def strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from strings(child)


def invented_hashes(path: str, text: str) -> set[str]:
    """Hashes of postings that this repository made up itself."""
    if path not in ("data/frozen/openings.jsonl", "evals/planted.jsonl"):
        return set()
    try:
        rows = parse(path, text)
    except ValueError:
        return set()
    found = set()
    for row in rows:
        if isinstance(row, dict) and row.get("synthetic") is True:
            if isinstance(row.get("content_hash"), str):
                found.add(row["content_hash"])
            if isinstance(row.get("posting_text"), str):
                found.add(hash_text(row["posting_text"]))
    return found


def inspect(path: str, text: str, invented: set[str]) -> Findings:
    findings = Findings(list(string_problems(path, text)))
    if not path.endswith((".json", ".jsonl")):
        return findings
    no_quotes = path == READER_FIELDS or bool(POSTING_FIXTURES.match(path))
    no_long_strings = path in SHORT_STRINGS_ONLY or bool(POSTING_FIXTURES.match(path))
    in_data = path.startswith(DATA_FOLDERS)
    if not (in_data or HAS_QUOTE.search(text)):
        return findings
    try:
        rows = parse(path, text)
    except ValueError:
        if in_data:
            findings.problems.append("not valid JSON, so it cannot be checked")
        return findings
    if no_long_strings:
        longest = max((len(s) for row in rows for s in strings(row)), default=0)
        if longest > MAX_STRING:
            findings.problems.append(f"a string of {longest} characters, limit {MAX_STRING}")
    if not HAS_QUOTE.search(text):
        return findings
    for record, content_hash, synthetic in walk(rows):
        if synthetic or content_hash in invented or PLACEHOLDER.match(content_hash or ""):
            continue
        for key in QUOTE_KEYS:
            quote = record.get(key)
            if not isinstance(quote, str) or not quote:
                continue
            if no_quotes:
                findings.problems.append(f"{key} text in a file that may hold only offsets")
            if key == "source_quote" and content_hash is None:
                continue  # an invented person's words, not a posting's
            problem = span_problem(quote)
            if problem:
                findings.problems.append(f"a {key} of {problem}")
            if content_hash is not None:
                start, end = record.get("start"), record.get("end")
                located = isinstance(start, int) and isinstance(end, int)
                findings.spans.append(
                    Span(content_hash, *((start, end) if located else (None, None)), quote)
                )
    return findings


# --------------------------------------------------------------------------------------
# All files of one state together
# --------------------------------------------------------------------------------------


def total_problems(files: Iterable[tuple[str, Findings]]) -> Iterator[tuple[str, str]]:
    """Limits per posting, over every file of one commit or of the working tree."""
    by_posting: dict[str, dict[Span, set[str]]] = {}
    for path, findings in files:
        for span in findings.spans:
            by_posting.setdefault(span.content_hash, {}).setdefault(span, set()).add(path)
    for content_hash, spans in sorted(by_posting.items()):
        where = ", ".join(sorted(set().union(*spans.values())))
        name = content_hash[:19]
        if len(spans) > MAX_SPANS:
            yield where, f"{len(spans)} distinct spans, limit {MAX_SPANS}, for {name}"
        words = sum(len(span.text.split()) for span in spans)
        if words > MAX_WORDS:
            yield where, f"{words} span words, limit {MAX_WORDS}, for {name}"
        placed = sorted(
            (s.start, s.end) for s in spans if s.start is not None and s.end is not None
        )
        if any(later[0] < earlier[1] for earlier, later in pairwise(placed)):
            yield where, f"overlapping spans for {name}"


# --------------------------------------------------------------------------------------
# Git
# --------------------------------------------------------------------------------------


def git(root: Path, *args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.decode("utf-8", "replace").strip())
    return done.stdout


def commit_files(root: Path, commit: str) -> list[tuple[str, str]]:
    """(path, blob id) of every file in a commit."""
    files = []
    for entry in git(root, "ls-tree", "-r", "-z", commit).split(b"\0"):
        if entry:
            meta, _, name = entry.partition(b"\t")
            _, kind, blob = meta.decode().split()
            if kind == "blob":
                files.append((name.decode("utf-8", "replace"), blob))
    return files


def read_blobs(root: Path, blobs: list[str]) -> Iterator[tuple[str, str]]:
    with subprocess.Popen(
        ["git", "-C", str(root), "cat-file", "--batch"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as process:
        assert process.stdin and process.stdout
        for blob in blobs:
            process.stdin.write(blob.encode() + b"\n")
            process.stdin.flush()
            size = int(process.stdout.readline().split()[2])
            body = process.stdout.read(size)
            process.stdout.read(1)
            yield blob, body.decode("utf-8", "replace")
        process.stdin.close()


def check(root: Path) -> tuple[list[str], list[str]]:
    """(breaches, notes)."""
    notes = []
    names = git(root, "ls-files", "-z").decode("utf-8", "replace").split("\0")
    current = {
        name: (root / name).read_text("utf-8", errors="replace")
        for name in sorted(set(names) - {""})
        if (root / name).is_file()
    }
    commits = git(root, "rev-list", "--all", "HEAD").decode().split() if has_commits(root) else []
    if git(root, "rev-parse", "--is-shallow-repository").strip() == b"true":
        notes.append(f"shallow clone: only {len(commits)} commits of history were checked")

    trees = {commit: commit_files(root, commit) for commit in commits}
    paths_of: dict[str, set[str]] = {}
    for files in trees.values():
        for path, blob in files:
            paths_of.setdefault(blob, set()).add(path)
    texts = dict(read_blobs(root, sorted(paths_of)))

    invented: set[str] = set()
    for name, text in current.items():
        invented |= invented_hashes(name, text)
    for blob, text in texts.items():
        for path in paths_of[blob]:
            invented |= invented_hashes(path, text)

    breaches: dict[tuple[str, str], str] = {}

    def add(where: str, path: str, problem: str) -> None:
        breaches.setdefault((path, problem), where)

    now = {name: inspect(name, text, invented) for name, text in current.items()}
    for name in sorted(set(names) - {""}):
        for problem in path_problems(name):
            add("files", name, problem)
    for name, findings in now.items():
        for problem in findings.problems:
            add("files", name, problem)
    for path, problem in total_problems(now.items()):
        add("files", path, problem)

    past = {
        (path, blob): inspect(path, texts[blob], invented)
        for blob in sorted(paths_of)
        for path in sorted(paths_of[blob])
    }
    seen: set[frozenset[tuple[str, str]]] = set()
    for commit in commits:
        where = f"history {commit[:7]}"
        with_spans = []
        for path, blob in trees[commit]:
            for problem in (*path_problems(path), *past[path, blob].problems):
                add(where, path, problem)
            if past[path, blob].spans:
                with_spans.append((path, blob))
        if frozenset(with_spans) not in seen:
            seen.add(frozenset(with_spans))
            for path, problem in total_problems((p, past[p, b]) for p, b in with_spans):
                add(where, path, problem)
    lines = [f"[{where}] {path}: {problem}" for (path, problem), where in breaches.items()]
    notes.append(f"checked {len(current)} files and {len(commits)} commits")
    return sorted(lines), notes


def has_commits(root: Path) -> bool:
    try:
        git(root, "rev-parse", "--verify", "HEAD")
    except RuntimeError:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args(argv).root
    try:
        breaches, notes = check(root)
    except (RuntimeError, OSError) as error:
        print(f"licence check could not run: {error}")
        return 2
    for line in [*breaches, *notes]:
        print(line)
    print(f"licence check: {len(breaches)} breaches" if breaches else "licence check: clean")
    return 1 if breaches else 0


if __name__ == "__main__":
    sys.exit(main())
