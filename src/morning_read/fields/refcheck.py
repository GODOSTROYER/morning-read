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
from morning_read.schemas import FieldName, Opening, ReaderField, RefCheck

DRAWN: Final = 50
COLUMNS: Final = (
    "number", "content_hash", "name", "value", "state", "quote", "title", "url", "text_file",
    "agrees", "note", "checked_by",
)  # fmt: skip
GONE: Final = "text no longer available"
_AGENT: Final = re.compile(r"\bagent[-_]\w|\b(?:reader|adjudicator|judge|writer)-run-\d", re.I)
HOW: Final = """How to fill in sheet.csv

Open the file named in `text_file`. Decide whether the posting says what `value` and `state` say,
by the rules in field_guide.md. Then fill three columns:

- agrees: yes or no
- note: what is wrong, in your own words (optional; do not paste text from the posting)
- checked_by: owner

Leave rows empty that you have not checked. A row whose `text_file` says "text no longer available"
cannot be checked: leave it empty too, it is counted. Then run `mr refcheck import`.
"""


def folder(settings: Settings) -> Path:
    return settings.work / "refcheck"


def checked_path(settings: Settings) -> Path:
    return settings.root / "evals" / "human" / "refcheck.jsonl"


def unavailable_path(settings: Settings) -> Path:
    return settings.root / "evals" / "human" / "refcheck_unavailable.jsonl"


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


def _quote(row: ReaderField, posting: Posting | None) -> str:
    if posting is None:
        return ""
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
    openings: Sequence[Opening],
    guide: str,
) -> Path:
    """Write the sheet and the full texts under `work/`, which git ignores.

    A drawn field whose posting is not in `postings` stays in the sheet and says so. Another field
    in its place would change the draw.
    """
    about = {opening.content_hash: opening for opening in reversed(openings)}
    if not any(row.content_hash in postings for row in drawn):
        raise ValueError("no text of a drawn posting is on this disk; run `mr refetch` first")
    path = folder(settings) / "sheet.csv"
    if path.exists():
        raise ValueError(f"{path} exists; move it away first, so that no answer is lost")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for number, row in enumerate(drawn, 1):
        posting, opening = postings.get(row.content_hash), about[row.content_hash]
        if posting:
            text_file = f"texts/{number:02d}.txt"
            write_file(folder(settings) / text_file, posting.block + "\n")
        else:
            text_file = f"{GONE}: {opening.opening_id}"
        shown = [_safe(_quote(row, posting)), _safe(opening.title), opening.url]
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
        if cell["text_file"].startswith(GONE):
            raise ValueError(f"{where}: {GONE}, so this field cannot be checked; leave it empty")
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


def unavailable(text: str, drawn: Sequence[ReaderField]) -> list[dict[str, str]]:
    """The drawn fields that the sheet lists as having no text any more."""
    wanted = {(row.content_hash, row.name) for row in drawn}
    rows = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    gone = {(r["content_hash"], r["name"]) for r in rows if r["text_file"].startswith(GONE)}
    return [{"content_hash": key[0], "name": key[1]} for key in sorted(gone & wanted)]


def store(
    settings: Settings, checks: Sequence[RefCheck], gone: Sequence[Mapping[str, str]]
) -> None:
    write_file(checked_path(settings), "".join(canonical_json(row.row()) + "\n" for row in checks))
    write_file(
        unavailable_path(settings), "".join(canonical_json(dict(row)) + "\n" for row in gone)
    )


def load(settings: Settings) -> list[RefCheck]:
    """What the owner has checked so far. Empty until the owner imports a sheet."""
    return [RefCheck.model_validate(row) for row in read_jsonl(checked_path(settings))]


def load_unavailable(settings: Settings) -> int:
    """How many drawn fields could not be checked, because their text was gone at the export."""
    return len(read_jsonl(unavailable_path(settings)))


def progress(checked: int, gone: int) -> str:
    line = f"checked by a person: {checked} of {DRAWN}"
    return f"{line}, {gone} unavailable" if gone else line
