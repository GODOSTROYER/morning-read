"""Build `reader_fields.jsonl` and `fields.jsonl` from raw postings and recorded answers.

It needs the raw text on this disk. The hashes in `fixtures/posting_refs.jsonl` let a clone
without any posting text work out the key of every recorded answer.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from morning_read.capture import raw_structured, raw_text
from morning_read.config import Settings
from morning_read.corpus import read_openings
from morning_read.fields.read import Answer, Committed, Posting, PostingReader
from morning_read.fields.rules import RulesReader, ats_fields, merge, to_rows
from morning_read.model_client import (
    FixtureMissing,
    canonical_json,
    hash_text,
    make_client,
    read_jsonl,
    write_file,
)
from morning_read.schemas import MergedField, ReaderField

REFS: Final = "posting_refs.jsonl"
FIELDS_FILE, READER_FILE = "fields.jsonl", "reader_fields.jsonl"
READERS: Final = ("ats", "rules", "model", "reference")


def find_postings(settings: Settings) -> tuple[dict[str, Posting], list[str]]:
    """The frozen postings whose text is on this disk, by content hash, and the openings of others."""
    found: dict[str, Posting] = {}
    gone = []
    for opening in read_openings(settings):
        text = raw_text(opening.content_hash, settings)
        if text is None:
            gone.append(opening.opening_id)
        else:
            found[opening.content_hash] = Posting(
                opening.content_hash, text, opening.title, opening.location_text
            )
    return found, gone


def load_postings(settings: Settings) -> list[Posting]:
    """Every frozen posting, once per content hash. All raw texts must be on this disk."""
    found, gone = find_postings(settings)
    if gone:
        raise ValueError(
            f"no raw text for {len(gone)} openings, such as {gone[0]}. This step reads the full "
            "posting texts, which are never in git; `mr refetch` fetches them while the jobs are "
            "still online. A clone without them can still find every recorded answer and check the "
            "readings and the merged values against them: `make m4`"
        )
    return [found[key] for key in sorted(found)]


def make_reader(settings: Settings, rules: RulesReader | None = None) -> PostingReader:
    values = rules or RulesReader.load(settings.data)
    return PostingReader(make_client(settings), settings.prompts, values)


# --------------------------------------------------------------------------------------
# Hashes that a clone without posting text needs
# --------------------------------------------------------------------------------------


def refs_path(settings: Settings) -> Path:
    return settings.fixtures / REFS


def load_refs(settings: Settings) -> dict[str, dict[str, Any]]:
    """Content hash to the hashes of its blocks and `text_chars`, the length of its text."""
    return {row.pop("content_hash"): row for row in read_jsonl(refs_path(settings))}


def load_committed(settings: Settings) -> list[Committed]:
    """What a clone without posting text knows about each posting."""
    titles = {opening.content_hash: opening.title for opening in read_openings(settings)}
    return [
        Committed(
            content_hash=key,
            posting_text=row["posting_text"],
            chars=row["text_chars"],
            title=titles[key],
            read_a=row["read_a"],
            read_b=row["read_b"],
        )
        for key, row in sorted(load_refs(settings).items())
    ]


def save_refs(
    settings: Settings,
    postings: Iterable[Posting],
    reads: dict[str, dict[str, str]] | None = None,
) -> None:
    """Record the hash of every `posting_text` block and, if given, of the blocks of two reads."""
    old = load_refs(settings)
    rows = []
    for posting in postings:
        before = old.get(posting.content_hash, {"read_a": None, "read_b": None})
        blocks = {} if reads is None else reads.get(posting.content_hash, {})
        shown = (
            before if reads is None else {name: blocks.get(name) for name in ("read_a", "read_b")}
        )
        row: dict[str, Any] = {
            "content_hash": posting.content_hash,
            "posting_text": hash_text(posting.block),
            "read_a": shown["read_a"],
            "read_b": shown["read_b"],
            "text_chars": len(posting.text),
        }
        rows.append(row)
    rows.sort(key=lambda row: row["content_hash"])
    write_file(refs_path(settings), "".join(canonical_json(row) + "\n" for row in rows))


# --------------------------------------------------------------------------------------
# The build
# --------------------------------------------------------------------------------------


@dataclass
class Built:
    merged: list[MergedField] = field(default_factory=list)
    readers: list[ReaderField] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    """Answers that were allowed to be absent, one line each."""


def build(settings: Settings, allow_missing: bool = False) -> Built:
    """Read every posting with every reader and merge.

    A missing answer is an error. `allow_missing` is for answers given up after three rejected
    tries: the merge then goes on without the model, and a reference read stands alone.
    """
    rules = RulesReader.load(settings.data)
    reader = make_reader(settings, rules)
    built = Built()

    def ask(what: str, call: Callable[[], Answer]) -> Answer | None:
        try:
            return call()
        except FixtureMissing:
            if not allow_missing:
                raise
            built.missing.append(what)
            return None

    for posting in load_postings(settings):
        key, name = posting.content_hash, posting.content_hash[:19]
        structured = raw_structured(key, settings) or {}
        about = {**structured, "location_text": posting.location}
        rows = to_rows(key, "ats", ats_fields(about, rules.cities))
        rows += to_rows(key, "rules", rules.read(posting.text, posting.title, posting.location))
        model = ask(f"{name} read_posting", lambda p=posting: reader.read(p))  # type: ignore[misc]
        rows += model.rows.values() if model else []
        rows += _reference(reader, posting, ask)
        built.readers += rows
        built.merged += merge(key, rows, posting.text)
    built.readers.sort(key=lambda row: (row.content_hash, row.name, READERS.index(row.reader)))
    built.merged.sort(key=lambda row: (row.content_hash, row.name))
    return built


def _reference(
    reader: PostingReader,
    posting: Posting,
    ask: Callable[[str, Callable[[], Answer]], Answer | None],
) -> list[ReaderField]:
    name = posting.content_hash[:19]
    one = ask(f"{name} reference_read 0", lambda: reader.reference(posting, 0))
    other = ask(f"{name} reference_read 1", lambda: reader.reference(posting, 1))
    if one is None or other is None:
        alone = one or other
        return list(alone.rows.values()) if alone else []
    third = None
    if reader.disputed(one, other):
        third = ask(f"{name} adjudicate", lambda: reader.adjudicated(posting, one, other))
    return reader.settle(one, other, third)


def save(settings: Settings, built: Built) -> None:
    for name, rows in ((FIELDS_FILE, built.merged), (READER_FILE, built.readers)):
        lines = (canonical_json(row.row()) + "\n" for row in rows)
        write_file(settings.frozen / name, "".join(lines))
