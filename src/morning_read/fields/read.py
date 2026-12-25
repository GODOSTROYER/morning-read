"""Recorded answers about postings, turned into reader-field rows. Build time only.

Answers come from fixtures through `model_client`. A quote is stored there as offsets into the
text the model was given: the canonical text, then one line with the title and one with the
place. So offsets into the canonical text need no change, and a quote from one of the two last
lines becomes the name of that field of the listing.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol

from morning_read.model_client import (
    TASKS,
    ModelClient,
    ReaderField,
    canonical_json,
    hash_text,
    load_prompt,
    render_prompt,
)

READ, REFERENCE, ADJUDICATE = "read_posting@1", "reference_read@1", "adjudicate@1"
CANARY: Final = "MRCANARY-FIELD-2c91"
GUIDE: Final = "field_guide.md"


class Values(Protocol):
    """Usual names, and whether two readings say the same. `fields.rules.RulesReader` is one."""

    def tidy(self, name: str, value: Any) -> Any: ...
    def agree(self, one: ReaderField, other: ReaderField) -> bool: ...
    def in_both(self, one: ReaderField, other: ReaderField) -> ReaderField: ...


@dataclass(frozen=True)
class Posting:
    content_hash: str
    text: str
    """Canonical text."""
    title: str
    location: str

    @property
    def block(self) -> str:
        """The `posting_text` block: what a model reads."""
        return f"{self.text}\nTitle: {self.title}\nLocation: {self.location or 'not given'}"


def load_guide(prompts: Path) -> str:
    """The `field_guide` block. Its hash is part of every key, so an edit replays nothing."""
    return (prompts / GUIDE).read_text("utf-8").strip()


def posting_refs(content_hash: str, block_hash: str, guide_hash: str) -> dict[str, str]:
    """The `input_refs` of both kinds of read. `block_hash` is committed, so no text is needed."""
    return {"posting": content_hash, "posting_text": block_hash, "field_guide": guide_hash}


def adjudicate_refs(refs: Mapping[str, str], hash_a: str, hash_b: str) -> dict[str, str]:
    return {**refs, "read_a": hash_a, "read_b": hash_b}


@dataclass(frozen=True)
class Answer:
    """One recorded answer: rows for `reader_fields.jsonl`, and the fields as they were given."""

    rows: Mapping[str, ReaderField]
    given: Mapping[str, Mapping[str, Any]]


@dataclass(frozen=True)
class Committed:
    """What git holds about one posting: hashes of its blocks, the length of its text, its title."""

    content_hash: str
    posting_text: str
    chars: int
    title: str
    read_a: str | None = None
    read_b: str | None = None
    unheld: tuple[str, ...] = ()


@dataclass(frozen=True)
class Recorded:
    """Every recorded answer about one posting, and the reference rows that follow."""

    model: Answer
    one: Answer
    other: Answer
    reference: list[ReaderField]


@dataclass(frozen=True)
class PostingReader:
    client: ModelClient
    prompts: Path
    values: Values

    def read(self, posting: Posting) -> Answer:
        """The system's read."""
        return self._answer("model", READ, self._blocks(posting), posting, 0)

    def reference(self, posting: Posting, replicate: int) -> Answer:
        """One of the two reference reads, 0 or 1."""
        return self._answer("reference", REFERENCE, self._blocks(posting), posting, replicate)

    def adjudicated(self, posting: Posting, one: Answer, other: Answer) -> Answer:
        """How the third reader settled what the two reference reads differ on."""
        blocks = {**self._blocks(posting), **self.read_blocks(posting, one, other)}
        return self._answer("reference", ADJUDICATE, blocks, posting, 0)

    def disputed(self, one: Answer, other: Answer) -> list[str]:
        """The fields on which two reads differ, in the order of the first."""
        names = dict.fromkeys([*one.rows, *other.rows])
        return [
            name
            for name in names
            if name not in one.rows
            or name not in other.rows
            or not self.values.agree(one.rows[name], other.rows[name])
        ]

    def read_blocks(self, posting: Posting, one: Answer, other: Answer) -> dict[str, str]:
        """`read_a` and `read_b`: the disputed fields, with the quotes put back from the text."""
        names = self.disputed(one, other)
        return {
            "read_a": _shown(one, names, posting.block),
            "read_b": _shown(other, names, posting.block),
        }

    def without_text(self, known: Committed) -> Recorded:
        """The same answers found and read from committed files alone, in a clone without text."""
        refs = posting_refs(
            known.content_hash, known.posting_text, hash_text(load_guide(self.prompts))
        )

        def ask(reader: str, version: str, refs: Mapping[str, str], replicate: int = 0) -> Answer:
            given = self._given(version, refs, None, replicate)
            return self._to_answer(reader, known.content_hash, known.chars, known.title, given)

        one, other = (ask("reference", REFERENCE, refs, replicate) for replicate in (0, 1))
        third = None
        if known.read_a and known.read_b:
            both = adjudicate_refs(refs, known.read_a, known.read_b)
            third = ask("reference", ADJUDICATE, both)
        return Recorded(
            ask("model", READ, refs), one, other, self.settle(one, other, third, known.unheld)
        )

    def settle(
        self, one: Answer, other: Answer, third: Answer | None, unheld: Collection[str] = ()
    ) -> list[ReaderField]:
        """The reference rows: what both reads say, or else what the third reader decided.

        `unheld` names the fields whose value from the third reader is not in the quote given for
        it (`build.unheld`). Such a reading settles nothing.
        """
        disputed = set(self.disputed(one, other))
        rows = []
        for name in dict.fromkeys([*one.rows, *other.rows]):
            if name not in disputed:
                rows.append(self.values.in_both(one.rows[name], other.rows[name]))
            elif third and name in third.rows and name not in unheld:
                rows.append(third.rows[name])
            else:  # nobody settled it, so it counts as unknown
                row = (one.rows.get(name) or other.rows[name]).row()
                unknown = {
                    "value": None,
                    "state": "ambiguous",
                    "quote_ref": None,
                    "ats_field": None,
                }
                rows.append(ReaderField.model_validate({**row, **unknown}))
        return rows

    # ----------------------------------------------------------------------------------

    def _blocks(self, posting: Posting) -> dict[str, str]:
        return {"posting_text": posting.block, "field_guide": load_guide(self.prompts)}

    def _answer(
        self, reader: str, version: str, blocks: Mapping[str, str], posting: Posting, replicate: int
    ) -> Answer:
        refs = {"posting": posting.content_hash, **{k: hash_text(v) for k, v in blocks.items()}}
        given = self._given(version, refs, blocks, replicate)
        return self._to_answer(
            reader, posting.content_hash, len(posting.text), posting.title, given
        )

    def _to_answer(
        self,
        reader: str,
        content_hash: str,
        chars: int,
        title: str,
        given: Mapping[str, Mapping[str, Any]],
    ) -> Answer:
        """Rows from an answer. Of the text they need no more than its length."""
        rows = {}
        for name, field in given.items():
            ref, listed = field["quote_ref"], None
            if ref and ref["end"] > chars:
                in_title = ref["start"] <= chars + len("\nTitle: ") + len(title)
                ref, listed = None, "title" if in_title else "location"
            rows[name] = self._as_row(reader, content_hash, field, ref, listed)
        return Answer(rows, given)

    def _given(
        self,
        version: str,
        refs: Mapping[str, str],
        blocks: Mapping[str, str] | None,
        replicate: int,
    ) -> dict[str, Mapping[str, Any]]:
        def render() -> str:
            if blocks is None:
                raise ValueError("this request has no text to send")
            return render_prompt(load_prompt(self.prompts, version), blocks)

        task = version.partition("@")[0]
        schema = TASKS[task].answer_model
        result = self.client.complete(task, version, refs, schema, render, replicate)
        return {field["name"]: field for field in result.response.model_dump(mode="json")["fields"]}

    def _as_row(
        self,
        reader: str,
        content_hash: str,
        field: Mapping[str, Any],
        ref: Mapping[str, Any] | None,
        listed: str | None,
    ) -> ReaderField:
        value = self.values.tidy(field["name"], field["value"])
        return ReaderField.model_validate(
            {
                "content_hash": content_hash,
                "name": field["name"],
                "reader": reader,
                "value": value,
                "state": field["state"],
                "quote_ref": ref,
                "ats_field": listed,
                "canary": CANARY,
            }
        )


def _shown(answer: Answer, names: Sequence[str], text: str) -> str:
    shown = []
    for name in names:
        field = answer.given.get(name)
        ref = field["quote_ref"] if field else None
        shown.append(
            {
                "name": name,
                "value": field["value"] if field else None,
                "state": field["state"] if field else "no_answer",
                "quote": text[ref["start"] : ref["end"]] if ref else None,
            }
        )
    return canonical_json(shown)
