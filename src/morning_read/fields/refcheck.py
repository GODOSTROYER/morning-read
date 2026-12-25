"""The owner's hand check of 50 reference fields: a sheet to fill in, and its import.

Only the owner may fill the sheet. The import refuses any row that is not marked as checked by
the owner, that is marked synthetic, that names an agent, or that is not one of the fields drawn.
It cannot prove that a person typed the answers. It only refuses what says otherwise.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from random import Random
from typing import Final, get_args

from morning_read.config import Settings
from morning_read.fields.read import Posting
from morning_read.model_client import canonical_json, read_jsonl, write_file
from morning_read.schemas import FieldName, ReaderField, RefCheck

DRAWN: Final = 50
COLUMNS: Final = (
    "number", "content_hash", "name", "value", "state", "quote", "title", "url", "text_file",
    "agrees", "note", "checked_by",
)  # fmt: skip
_AGENT: Final = re.compile(r"\bagent[-_]\w|\b(?:reader|adjudicator|judge|writer)-run-\d", re.I)
HOW: Final = """How to fill in sheet.csv

Open the file named in `text_file`. Decide whether the posting says what `value` and `state` say,
by the rules in field_guide.md. Then fill three columns:

- agrees: yes or no
- note: what is wrong, in your own words (optional; do not paste text from the posting)
- checked_by: owner

Leave rows empty that you have not checked. Then run `mr refcheck import`.
"""


def folder(settings: Settings) -> Path:
    return settings.work / "refcheck"


def checked_path(settings: Settings) -> Path:
    return settings.root / "evals" / "human" / "refcheck.jsonl"


def draw(rows: Sequence[ReaderField], seed: int) -> list[ReaderField]:
    """50 reference fields in a seeded order: about 7 of each field, mostly stated ones.

    Drawn evenly, the sheet would hold mostly "not stated" for pay and employment type, and say
    nothing about their values. So the share that agrees is no estimate over all fields.
    """
    random = Random(f"{seed} refcheck")
    pools: dict[str, list[ReaderField]] = {name: [] for name in get_args(FieldName)}
    for row in sorted(rows, key=lambda row: (row.content_hash, row.name)):
        if row.reader == "reference":
            pools[row.name].append(row)
    drawn: list[ReaderField] = []
    spare: list[ReaderField] = []
    for pool in pools.values():
        random.shuffle(pool)
        unsure = [[row for row in pool if row.state == s][:1] for s in ("ambiguous", "not_stated")]
        others = [row for part in unsure for row in part]
        first = [*others, *(row for row in pool if row.state == "stated")]
        first += [row for row in pool if row.state != "stated" and row not in others]
        drawn += first[: DRAWN // len(pools)]
        spare += first[DRAWN // len(pools) :]
    spare.sort(key=lambda row: row.state != "stated")
    drawn += spare[: DRAWN - len(drawn)]
    random.shuffle(drawn)
    return drawn


def _value(row: ReaderField) -> str:
    return json.dumps(row.row()["value"], sort_keys=True, ensure_ascii=False)


def _quote(row: ReaderField, posting: Posting) -> str:
    if row.quote_ref:
        return posting.text[row.quote_ref.start : row.quote_ref.end]
    return {"title": posting.title, "location": posting.location}.get(row.ats_field or "", "")


def _safe(cell: str) -> str:
    """Posting text is data: a spreadsheet must not run it as a formula."""
    return f"'{cell}" if cell[:1] in ("=", "+", "-", "@", "\t") else cell


def export(
    settings: Settings,
    drawn: Sequence[ReaderField],
    postings: Mapping[str, Posting],
    urls: Mapping[str, str],
    guide: str,
) -> Path:
    """Write the sheet and the full texts under `work/`, which git ignores."""
    path = folder(settings) / "sheet.csv"
    if path.exists():
        raise ValueError(f"{path} exists; move it away first, so that no answer is lost")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for number, row in enumerate(drawn, 1):
        posting = postings[row.content_hash]
        text_file = f"texts/{number:02d}.txt"
        write_file(folder(settings) / text_file, posting.block + "\n")
        shown = [_safe(_quote(row, posting)), _safe(posting.title), urls[row.content_hash]]
        writer.writerow(
            [
                number,
                row.content_hash,
                row.name,
                _value(row),
                row.state,
                *shown,
                text_file,
                "",
                "",
                "",
            ]
        )
    write_file(folder(settings) / "field_guide.md", guide + "\n")
    write_file(folder(settings) / "README.txt", HOW)
    write_file(path, out.getvalue())
    return path


def read_sheet(
    text: str, drawn: Sequence[ReaderField], accept_synthetic: bool = False
) -> list[RefCheck]:
    """The filled rows of a sheet, or an error that names the first bad one.

    `accept_synthetic` exists for tests only. No command passes it.
    """
    wanted: dict[tuple[str, str], ReaderField] = {
        (row.content_hash, row.name): row for row in drawn
    }
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    names = set(reader.fieldnames or ())
    missing, extra = set(COLUMNS) - names, names - set(COLUMNS) - {"synthetic"}
    if missing or extra:
        raise ValueError(f"the sheet lacks {sorted(missing)} and has extra {sorted(extra)}")
    found: dict[tuple[str, str], RefCheck] = {}
    for line, cells in enumerate(reader, 2):
        where = f"line {line}"
        if None in cells or None in cells.values():
            raise ValueError(f"{where}: wrong number of columns")
        cell = {name: value.strip() for name, value in cells.items()}
        if cell.get("synthetic", "").lower() not in ("", "false") and not accept_synthetic:
            raise ValueError(f"{where}: marked synthetic; only a real check may be imported")
        if not (cell["agrees"] or cell["checked_by"] or cell["note"]):
            continue
        if any(_AGENT.search(cell[name]) for name in ("agrees", "note", "checked_by")):
            raise ValueError(f"{where}: names an agent; only a person may fill in the sheet")
        if cell["checked_by"] != "owner":
            raise ValueError(f"{where}: checked_by must be owner")
        if cell["agrees"].lower() not in ("yes", "no"):
            raise ValueError(f"{where}: agrees must be yes or no")
        row = wanted.get((cell["content_hash"], cell["name"]))
        if row is None:
            raise ValueError(f"{where}: not one of the fields drawn")
        if (cell["value"], cell["state"]) != (_value(row), row.state):
            raise ValueError(f"{where}: the value shown is not the reference value")
        if (row.content_hash, row.name) in found:
            raise ValueError(f"{where}: the same field twice")
        found[row.content_hash, row.name] = RefCheck(
            content_hash=row.content_hash,
            name=row.name,
            checked_by="owner",
            agrees=cell["agrees"].lower() == "yes",
            note=cell["note"] or None,
        )
    return [found[key] for key in sorted(found)]


def store(settings: Settings, checks: Sequence[RefCheck]) -> None:
    write_file(checked_path(settings), "".join(canonical_json(row.row()) + "\n" for row in checks))


def load(settings: Settings) -> list[RefCheck]:
    """What the owner has checked so far. Empty until the owner imports a sheet."""
    return [RefCheck.model_validate(row) for row in read_jsonl(checked_path(settings))]
