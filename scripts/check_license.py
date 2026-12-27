"""Look in git for what docs/DATA.md section 5 keeps out of it, and for secret keys.

Looks at every tracked file as it is on disk, and at every version of every file in history.
Limits per posting are counted across all files together, once for the files on disk and once
for each commit. Messages name the file and the rule and never repeat the text.

In `data/frozen/`, `fixtures/` and `reports/` every quoted text must either belong to a posting,
named by a `content_hash` on it or around it, or be the words of an invented person. A
`synthetic` mark is not believed there: a posting is invented only if `openings.jsonl` or
`planted.jsonl` says so.

In `data/`, `fixtures/`, `reports/` and `tests/` no text may be longer than 400 characters,
whatever its name, unless `LONG_TEXT` lists its file and key as text of our own. Files that cannot
be read as text are refused there. Databases, packs and answer files are refused everywhere.

A clean result is not proof. What this script cannot see:
- posting text of up to 400 characters under a key it does not know, or cut into such pieces;
- text in a place that `LONG_TEXT` allows, up to the length given there;
- unquoted text on a report page, if each line is short;
- comments in code, and long text in `docs/`, `evals/`, `src/` and `scripts/` that is not under
  one of the known keys;
- commit messages, and keys of a kind that `SECRETS` does not list.

Exit codes: 0 clean, 1 breach found, 2 could not check.
"""

from __future__ import annotations

import argparse
import ast
import csv
import html
import io
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any, get_args

import yaml
from pydantic import ValidationError

from morning_read.model_client import hash_text
from morning_read.schemas import FieldName, ReaderField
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
KEY_FILE = re.compile(
    r"(^|/)(credentials\.json|\.netrc|id_(rsa|dsa|ecdsa|ed25519)|[^/]*\.(pem|p12|pfx|key))$", re.I
)
DATABASE_FILE = re.compile(r"\.(db|sqlite3?|duckdb|mdb|parquet)(-(wal|shm|journal))?$", re.I)
# Kinds of secret, by the form their owners give them. Only the kind is ever printed.
SECRETS = {
    "an Anthropic key": r"sk-ant-[\w-]{16,}",
    "an OpenAI key": r"(?<![\w-])sk-(?!ant-)(?:[a-z]+-)?[A-Za-z0-9_]{32,}",
    "a GitHub token": r"(?:gh[oprsu]_[A-Za-z0-9]{30,}|github_pat_\w{30,})",
    "a GitLab token": r"glpat-[\w-]{20,}",
    "an AWS key id": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "a Google key": r"AIza[\w-]{35}",
    "a Slack token": r"xox[abeoprs]-[\w-]{10,}",
    "a Hugging Face token": r"(?<!\w)hf_[A-Za-z0-9]{30,}",
    "a signed web token": r"eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}",
    "a private key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY",
    "a password in an address": r"://[^\s/:@\"'{}<>$]+:[^\s/:@\"'{}<>$]{6,}@",
    "a value assigned to a key, token or password": (
        r"(?i:api_?key|access_?key|secret|token|passwd|password)[\"']?\s*[:=]\s*[\"']?"
        r"(?=[\w+/-]*\d)(?=[\w+/-]*[A-Za-z])[\w+/-]{24,}"
    ),
}
# Unrelated code and notes that share the owner's folder (docs/MILESTONES.md section 1).
DENIED_PATHS = ("elip_match", "elip-match.toml", "docs/literature", "docs/reviews")
DENIED_FILE = re.compile(r"^bench/|^tests/test_[^/]*\.py$")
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
# Here a quote needs a content hash or an invented speaker.
STRICT_FOLDERS = ("data/frozen/", "fixtures/", "reports/")
QUOTE_KEYS = ("span", "spans", "quote", "quotes", "source_quote", "source_quotes")
HAS_QUOTE = re.compile(r'"(?:span|quote|source_quote)s?"\s*:')
PERSON_KEYS = ("source_quote", "source_quotes", "text")
FIELD_NAMES = frozenset(get_args(FieldName))
# Everything in these is made up: conversations, messages, test sentences and planted pairs.
INVENTED_TEXT = re.compile(
    r"^(data/frozen/people\.jsonl|evals/(messages|sentences|planted)\.jsonl)$"
)
WRITER_FIXTURES = re.compile(r"^fixtures/write_\w+/")
PAGES = re.compile(r"^(reports/.*\.(md|html|txt)|docs/RESULTS\.md)$")
MIN_RUN = 6
"""Quoted runs shorter than this on a page are not looked up."""
# Where a text over MAX_STRING characters may stand: the file, the key, the most characters and why
# it is ours. The key of a Python string is the nearest function or name it is assigned to.
TEXT_FOLDERS = ("data/", "fixtures/", "reports/", "tests/")
LONG_TEXT: tuple[tuple[str, str, int, str], ...] = (
    (r"data/frozen/people\.jsonl", r"turns\.text", 1000, "an invented person speaks"),
    (r"fixtures/write_person/\w\.jsonl", r"response\.turns\.text", 1000, "the same, as recorded"),
    (
        r"fixtures/write_planted/\w\.jsonl",
        r"response\.(person|posting)_text",
        8000,
        "invented pairs, whose writers saw no posting",
    ),
    (r"reports/fields\.json", r"note", 800, "a note of evals/fields_report.py"),
    (r"reports/sim\.json", r"assumptions(\.\w+)*", 800, "made without any posting"),
    (r"tests/morning_read/m2/golden/greenhouse\.json", r"jobs\.content", 500, "an invented job"),
    (r"tests/morning_read/m9/fixtures/jth_invented_40\.note\.md", r"", 1000, "how it was made"),
    (r"tests/.*\.py", r"docstring", 800, "what a test shows"),
    (r"tests/morning_read/m1/test_boundaries\.py", r"DECIDE", 2000, "a program"),
    (r"tests/morning_read/r1/test_browser\.py", r"wide|script", 1500, "a program"),
)
# Examples of the record formats, written by hand and held to the length limit.
PACK_EXAMPLES = re.compile(
    r"^tests/morning_read/m1/examples/(Pack|PackItem|AnswerFile)\.\w+\.json$"
)
MAYBE_PACK = re.compile(r'"(?:shared_blocks|blocks|answers)"\s*:\s*\{')
JS_STRING = re.compile(r"`(?:[^`\\]|\\.)*`|'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"", re.S)
# A hash of one repeated digit is a placeholder in an example, never a real posting.
PLACEHOLDER = re.compile(r"^sha256:([0-9a-f])\1{63}$")
# A fixture names each block by its hash, under the block's own name. A hash quotes nothing.
HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
# History is never rewritten, so one old file version that the scan flags wrongly is cleared here
# by its git blob id, with the single finding it may raise. The first fields report used the key
# "text" for a status line written by this repository's own code ("checked by a person: 0 of 50").
# Any other finding on that version, and the same finding on any other version, still fails.
READ_AND_CLEARED: dict[tuple[str, str], str] = {
    ("reports/fields.json", "62ceb2a8476f21fc3cd03c60c59de2abc476c240"): (
        "a text with no content_hash and no known source"
    ),
}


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


@dataclass
class Known:
    """What the repository says about texts, needed to judge any one file."""

    invented: set[str] = field(default_factory=set)
    """Content hashes of invented postings."""
    said: set[str] = field(default_factory=set)
    """Texts of invented people and postings."""
    spans: set[str] = field(default_factory=set)
    """Span texts in fields.jsonl."""

    def learn(self, path: str, text: str) -> None:
        self.invented |= invented_hashes(path, text)
        is_fields = path == "data/frozen/fields.jsonl"
        if is_fields or INVENTED_TEXT.match(path) or WRITER_FIXTURES.match(path):
            try:
                rows = parse(path, text)
            except ValueError:
                return
            if is_fields:
                found = (row.get("span") for row in rows if isinstance(row, dict))
                self.spans |= {plain(span) for span in found if isinstance(span, str)}
            else:
                self.said |= {plain(s) for row in rows for s in strings(row) if " " in s}

    def is_invented(self, quote: str) -> bool:
        """Whether an invented text holds this quote. Redaction tokens may stand for anything."""
        parts = [part for part in (p.strip() for p in TOKEN.split(plain(quote))) if part]
        return bool(parts) and any(all(part in text for part in parts) for text in self.said)

    def is_span(self, quote: str) -> bool:
        return any(plain(quote) in span for span in self.spans)


TOKEN = re.compile(r"\[(?:name|pronoun|college)\]")


def plain(text: str) -> str:
    return " ".join(text.split())


# --------------------------------------------------------------------------------------
# One file
# --------------------------------------------------------------------------------------


def path_problems(path: str) -> Iterator[str]:
    for prefix in PRIVATE_PATHS:
        if path.startswith(prefix):
            yield f"tracked file under {prefix}"
    if SECRET_FILE.search(path):
        yield "tracked .env file"
    if KEY_FILE.search(path):
        yield "a file for keys or passwords"
    if DATABASE_FILE.search(path):
        yield "a database file"
    for part in DENIED_PATHS:
        if part in path:
            yield f"denied path {part}"
    if DENIED_FILE.search(path):
        yield f"denied path {path}"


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
            if column in text.lower():
                yield f"JTH column name {column}"


def secret_problems(text: str) -> Iterator[str]:
    for kind, pattern in SECRETS.items():
        if re.search(pattern, text):
            yield f"looks like {kind}"


def keyed(value: Any, key: str = "") -> Iterator[tuple[str, str]]:
    """Every string in a JSON or YAML value with the names that lead to it. A name counts too."""
    if isinstance(value, str):
        yield key, value
    elif isinstance(value, dict):
        for name, child in value.items():
            yield f"{key} (a name)", str(name)
            yield from keyed(child, f"{key}.{name}" if key else str(name))
    elif isinstance(value, list):
        for child in value:
            yield from keyed(child, key)


def python_strings(node: ast.AST, name: str = "") -> Iterator[tuple[str, str]]:
    for child in ast.iter_child_nodes(node):
        inner = name
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            inner = child.name
        elif isinstance(child, ast.Assign) and isinstance(child.targets[0], ast.Name):
            inner = child.targets[0].id
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            yield "docstring" if isinstance(node, ast.Expr) else name, child.value
        yield from python_strings(child, inner)


def texts_in(path: str, text: str) -> Iterable[tuple[str, str]]:
    """(key, text) of every text in a file. A file of no known kind is one text."""
    kind = path.rpartition(".")[2]
    try:
        if kind in ("json", "jsonl"):
            return list(keyed(parse(path, text)))
        if kind in ("yaml", "yml"):
            return list(keyed(yaml.load(text, Loader=yaml.CSafeLoader)))
        if kind == "py":
            return list(python_strings(ast.parse(text)))
        if kind == "csv":
            return [("", cell) for row in csv.reader(io.StringIO(text)) for cell in row]
    except (ValueError, SyntaxError, yaml.YAMLError, csv.Error, RecursionError):
        return [("", text)]
    if kind in ("js", "cjs", "mjs"):
        return [("", found) for found in JS_STRING.findall(text)]
    if PAGES.match(path):
        return [("", line) for line in re.sub(r"<[^>]*>", " ", text).split("\n")]
    return [("", text)]


def _no_long_string(path: str, text: str) -> bool:
    """A quick look that spares most JSON files a full parse. It may only err towards "no"."""
    plainly = text.replace('\\"', "''")
    return path.endswith((".json", ".jsonl")) and not re.search(
        rf'[^"]{{{MAX_STRING + 1}}}', plainly
    )


def long_text_problems(path: str, text: str) -> Iterator[str]:
    if "\0" in text:
        yield "not a text file, so it cannot be checked"
        return
    if len(text) <= MAX_STRING or _no_long_string(path, text):
        return
    rules = [rule for rule in LONG_TEXT if re.fullmatch(rule[0], path)]
    longest = 0
    for key, found in texts_in(path, text):
        if len(found) > MAX_STRING:
            limits = [most for _, name, most, _ in rules if re.fullmatch(name, key)]
            if len(found) > max(limits, default=MAX_STRING):
                longest = max(longest, len(found))
    if longest:
        yield f"a text of {longest} characters that LONG_TEXT does not allow, limit {MAX_STRING}"


def pack_problems(path: str, text: str) -> Iterator[str]:
    """Packs, their items and answer files, under any file name. They hold whole texts."""
    if path.endswith((".py", ".md")) or PACK_EXAMPLES.match(path) or not MAYBE_PACK.search(text):
        return
    try:
        rows = parse(path if path.endswith(".jsonl") else "x.json", text)
    except ValueError:
        return
    for record, _, _ in walk(rows):
        blocks = [record.get("blocks"), record.get("shared_blocks")]
        held = [v for block in blocks if isinstance(block, dict) for v in block.values()]
        if any(isinstance(v, str) and not HASH_REF.match(v) for v in held):
            yield "a pack or a work item"
            return
        if "pack_id" in record and isinstance(record.get("answers"), dict):
            yield "an answer file"
            return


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


def quoted(record: dict[str, Any], keys: Iterable[str]) -> Iterator[tuple[str, str]]:
    """Texts quoted directly in a record: a string, a list of them, or one per field name."""
    for key in keys:
        value = record.get(key)
        if isinstance(value, dict) and value.keys() <= FIELD_NAMES:
            value = list(value.values())
        for text in value if isinstance(value, list) else [value]:
            if isinstance(text, str) and text.strip() and not HASH_REF.match(text):
                yield key, text


def page_problems(path: str, text: str, known: Known) -> Iterator[str]:
    """Quoted runs on a page that are neither a published span nor invented."""
    if path.endswith(".html"):
        text = re.sub(r"<(?:q|blockquote)\b[^>]*>", "\u201c", text)
        text = re.sub(r"</(?:q|blockquote)>", "\u201d", text)
        text = html.unescape(re.sub(r"<[^>]*>", " ", text))
    text = text.replace("\\|", "|").replace("*", "")
    runs = re.findall(r"\u201c([^\u201d]*)\u201d", text)
    runs += re.findall(r'"([^"\n]+)"', text)
    for block in re.findall(r"(?:^[ \t]*>.*\n?)+", text, re.M):
        runs.append(re.sub(r"^[ \t]*>", "", block, flags=re.M))
    for run in runs:
        words = len(run.split())
        run = run.strip(' .\u2026"\u201c\u201d\n')
        if words >= MIN_RUN and not known.is_span(run) and not known.is_invented(run):
            yield f"{words} quoted words that are not a span of fields.jsonl or invented"


def reader_field_problems(text: str) -> Iterator[str]:
    """Rows that are not a `ReaderField`. Not asked of history, where the shape may differ."""
    for n, line in enumerate(filter(str.strip, text.split("\n")), start=1):
        try:
            ReaderField.model_validate_json(line)
        except ValidationError as error:
            kinds = ", ".join(sorted({entry["type"] for entry in error.errors()}))
            yield f"row {n} is not a reader field ({kinds})"


def inspect(path: str, text: str, known: Known) -> Findings:
    findings = Findings([*string_problems(path, text), *secret_problems(text)])
    findings.problems += pack_problems(path, text)
    if text.startswith("SQLite format 3"):
        findings.problems.append("a database file")
    elif path.startswith(TEXT_FOLDERS):
        findings.problems += long_text_problems(path, text)
    if PAGES.match(path):
        findings.problems += page_problems(path, text, known)
    if not path.endswith((".json", ".jsonl")):
        return findings
    no_quotes = path == READER_FIELDS or bool(POSTING_FIXTURES.match(path))
    no_long_strings = path in SHORT_STRINGS_ONLY or bool(POSTING_FIXTURES.match(path))
    in_data, strict = path.startswith(DATA_FOLDERS), path.startswith(STRICT_FOLDERS)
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
    if WRITER_FIXTURES.match(path):
        return findings  # its writers saw no posting
    keys = [*QUOTE_KEYS, *(["posting_text"] if in_data else []), *(["text"] if strict else [])]
    for record, content_hash, synthetic in walk(rows):
        if content_hash in known.invented:
            continue
        if not strict and (synthetic or PLACEHOLDER.match(content_hash or "")):
            continue
        for key, quote in quoted(record, keys):
            if key == "posting_text" and hash_text(quote) in known.invented:
                continue
            if key in PERSON_KEYS and strict and known.is_invented(quote):
                continue
            if no_quotes:
                findings.problems.append(f"{key} text in a file that may hold only offsets")
            if content_hash is None:
                if key == "posting_text" or (strict and not known.is_invented(quote)):
                    findings.problems.append(f"a {key} with no content_hash and no known source")
                if key.startswith("source_quote"):
                    continue  # an invented person's words, not a posting's
            problem = span_problem(quote)
            if problem:
                findings.problems.append(f"a {key} of {problem}")
            if content_hash is not None:
                start, end = record.get("start"), record.get("end")
                located = isinstance(start, int) and isinstance(end, int)
                place = (start, end) if located else (None, None)
                findings.spans.append(Span(content_hash, *place, plain(quote)))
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
        texts = {span.text for span in spans}  # a repeat may come without its offsets
        if len(texts) > MAX_SPANS:
            yield where, f"{len(texts)} distinct spans, limit {MAX_SPANS}, for {name}"
        words = sum(len(text.split()) for text in texts)
        if words > MAX_WORDS:
            yield where, f"{words} span words, limit {MAX_WORDS}, for {name}"
        placed = sorted(
            {(s.start, s.end) for s in spans if s.start is not None and s.end is not None}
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

    # History is judged by all that was ever known, the files by what they say now.
    known, ever = Known(), Known()
    for name, text in current.items():
        known.learn(name, text)
        ever.learn(name, text)
    for blob, text in texts.items():
        for path in paths_of[blob]:
            ever.learn(path, text)

    breaches: dict[tuple[str, str], str] = {}

    def add(where: str, path: str, problem: str) -> None:
        breaches.setdefault((path, problem), where)

    now = {name: inspect(name, text, known) for name, text in current.items()}
    for name in sorted(set(names) - {""}):
        for problem in path_problems(name):
            add("files", name, problem)
    for name, findings in now.items():
        for problem in findings.problems:
            add("files", name, problem)
    for problem in reader_field_problems(current.get(READER_FIELDS, "")):
        add("files", READER_FIELDS, problem)
    for path, problem in total_problems(now.items()):
        add("files", path, problem)

    past = {
        (path, blob): inspect(path, texts[blob], ever)
        for blob in sorted(paths_of)
        for path in sorted(paths_of[blob])
    }
    seen: set[frozenset[tuple[str, str]]] = set()
    for commit in commits:
        where = f"history {commit[:7]}"
        with_spans = []
        for path, blob in trees[commit]:
            for problem in (*path_problems(path), *past[path, blob].problems):
                if READ_AND_CLEARED.get((path, blob)) != problem:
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
