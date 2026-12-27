"""Build `reader_fields.jsonl` and `fields.jsonl` from raw postings and recorded answers.

It needs the raw text on this disk. The hashes in `fixtures/posting_refs.jsonl` let a clone
without any posting text work out the key of every recorded answer.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from morning_read import corpus
from morning_read.capture import raw_structured, raw_text
from morning_read.config import Settings
from morning_read.corpus import read_openings
from morning_read.fields.read import Answer, Committed, Posting, PostingReader
from morning_read.fields.rules import RulesReader, ats_fields, merge, to_rows
from morning_read.fields.years import quote_holds
from morning_read.model_client import (
    FixtureMissing,
    canonical_json,
    hash_text,
    make_client,
    read_jsonl,
    write_file,
)
from morning_read.schemas import Experience, MergedField, ReaderField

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
    """Content hash to the hashes of its blocks, `text_chars`, the length of its text, and `unheld`,
    the fields that the third reader stated with a quote that does not hold the value."""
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
            unheld=tuple(row.get("unheld", [])),
        )
        for key, row in sorted(load_refs(settings).items())
    ]


def save_refs(
    settings: Settings,
    postings: Iterable[Posting],
    reads: dict[str, dict[str, str]] | None = None,
    unheld: Mapping[str, list[str]] | None = None,
) -> None:
    """Record the hash of every `posting_text` block and, if given, of the blocks of two reads."""
    old = load_refs(settings)
    rows = []
    for posting in postings:
        before = old.get(posting.content_hash, {"read_a": None, "read_b": None, "unheld": []})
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
            "unheld": before.get("unheld", [])
            if unheld is None
            else unheld.get(posting.content_hash, []),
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
    unheld: dict[str, list[str]] = field(default_factory=dict)
    """Content hash to the fields that the third reader stated without support."""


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
        rows += _reference(reader, posting, ask, built.unheld)
        built.readers += rows
        built.merged += merge(key, rows, posting.text)
    built.readers.sort(key=lambda row: (row.content_hash, row.name, READERS.index(row.reader)))
    built.merged.sort(key=lambda row: (row.content_hash, row.name))
    return built


def _reference(
    reader: PostingReader,
    posting: Posting,
    ask: Callable[[str, Callable[[], Answer]], Answer | None],
    lacking: dict[str, list[str]],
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
    names = unheld(third.rows.values(), posting.text) if third else []
    if names:
        lacking[posting.content_hash] = names
    return reader.settle(one, other, third, names)


def unheld(rows: Iterable[ReaderField], text: str) -> list[str]:
    """`experience_years`, if a stated figure is not in the quote given for it.

    One employer wrote "810 years". A reader who takes that for 8 to 10 is guessing.
    """
    return [
        row.name
        for row in rows
        if isinstance(row.value, Experience)
        and row.quote_ref
        and not quote_holds(row.value, text[row.quote_ref.start : row.quote_ref.end])
    ]


def _files(built: Built) -> dict[str, str]:
    return {
        name: "".join(canonical_json(row.row()) + "\n" for row in rows)
        for name, rows in ((FIELDS_FILE, built.merged), (READER_FILE, built.readers))
    }


def save(settings: Settings, built: Built) -> None:
    """Write both files. Files that are frozen already are left as they are, or it is an error."""
    files = _files(built)
    locked = settings.frozen / "LOCK.json"
    listed = corpus.read_lock(settings).files if locked.is_file() else {}
    changed = [n for n, text in files.items() if n in listed and listed[n] != hash_text(text)]
    if changed:
        raise ValueError(f"{' and '.join(changed)} would change, and data/frozen/ is locked")
    for name, text in files.items():
        write_file(settings.frozen / name, text)
    save_refs(settings, find_postings(settings)[0].values(), unheld=built.unheld)


# --------------------------------------------------------------------------------------
# The last rebuild
# --------------------------------------------------------------------------------------


def rebuild_path(settings: Settings) -> Path:
    return settings.data / "fields_rebuild.json"


@dataclass(frozen=True)
class Rebuilt:
    fields: int
    changed: dict[str, int]
    """Merged fields with another value or state, by name."""
    reader_rows_changed: dict[str, int]
    """The same for the readings, by reader and name: which reader made the difference."""
    unheld: int


def rebuild(settings: Settings, write: bool) -> Rebuilt:
    """Build the frozen fields again from every raw text and the recorded answers, once.

    The owner allowed this one time, before the rules of the evaluation are frozen. It refuses
    unless every text is the one that was frozen and every answer is there. With `write` it
    replaces the two files with their hashes in the lock and records what changed. The record is
    written first; if anything fails after it, every file is put back and the record goes.
    """
    if rebuild_path(settings).exists():
        raise ValueError(
            "the last rebuild is done and the frozen fields are closed; only `mr remove` may "
            "change a frozen file"
        )
    if (settings.root / "evals" / "GATE_FROZEN.json").exists():
        raise ValueError("evals/GATE_FROZEN.json exists: nothing it rests on may be rebuilt")
    problems = corpus.lock_problems(settings)
    if problems:
        raise ValueError("; ".join(problems))
    texts = corpus.check_texts(settings)
    bad = [*texts.missing, *texts.altered]
    if bad:
        raise ValueError(
            f"{len(bad)} of {len(bad) + len(texts.matching)} raw texts are missing or not the "
            f"frozen ones, such as {bad[0]}; the fields are never rebuilt from part of them"
        )
    built = build(settings, allow_missing=True)
    if built.missing:
        raise ValueError(
            f"{len(built.missing)} recorded answers are missing: {', '.join(built.missing[:5])}"
        )
    done = Rebuilt(
        fields=len(built.merged),
        changed=_changes(settings, FIELDS_FILE, built.merged, ("name",)),
        reader_rows_changed=_changes(settings, READER_FILE, built.readers, ("reader", "name")),
        unheld=sum(map(len, built.unheld.values())),
    )
    if write:
        old = corpus.read_lock(settings).files
        files = _files(built)
        record = {
            "after": {name: hash_text(text) for name, text in files.items()},
            "before": {name: old[name] for name in files},
            "merged_fields": done.fields,
            "merged_values_changed": done.changed,
            "missing_answers": len(built.missing),
            "reader_rows_changed": done.reader_rows_changed,
            "third_readings_not_in_their_quote": done.unheld,
            "version": 1,
        }
        paths = [*(settings.frozen / name for name in files), settings.frozen / "LOCK.json"]
        kept = {p: p.read_bytes() if p.is_file() else None for p in [*paths, refs_path(settings)]}
        # The record closes the rebuild before anything is replaced, so that no crash opens it
        # again. It goes only once every file is back as it was.
        write_file(rebuild_path(settings), json.dumps(record, indent=2, sort_keys=True) + "\n")
        try:
            corpus.replace_locked(settings, files)
            save_refs(settings, load_postings(settings), unheld=built.unheld)
        except BaseException:
            for path, data in kept.items():
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(data)
            rebuild_path(settings).unlink(missing_ok=True)
            raise
    return done


def _changes(
    settings: Settings,
    name: str,
    rows: Iterable[MergedField | ReaderField],
    by: tuple[str, ...],
) -> dict[str, int]:
    """How many rows have another value or state than the frozen ones."""

    def key(row: Mapping[str, Any]) -> tuple[str, ...]:
        return row["content_hash"], row["name"], row["reader"]

    old = {key(row): (row["value"], row["state"]) for row in read_jsonl(settings.frozen / name)}
    new = {key(row): row for row in (row.row() for row in rows)}
    if old.keys() != new.keys():
        raise ValueError(f"{name}: the rebuild does not have the same rows")
    changed = Counter(
        " ".join(row[part] for part in by)
        for place, row in new.items()
        if old[place] != (row["value"], row["state"])
    )
    return dict(sorted(changed.items()))
