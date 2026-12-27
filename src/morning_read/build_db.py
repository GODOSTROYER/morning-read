"""`mr build-db`: the database file, made from committed files alone.

Recorded answers about people and messages come through `prefs.read` in replay mode, so nothing
here needs a network or a key. The file is written anew each time and then takes the place of
the old one, which also drops any labels and decisions the old one held.
"""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import sqlalchemy as sa
import yaml

from morning_read import db
from morning_read.config import Settings
from morning_read.corpus import read_lock, read_openings
from morning_read.fields.rules import read_of, same_reading
from morning_read.hashing import canonical_json
from morning_read.model_client import make_client, read_jsonl
from morning_read.mornings import mornings, pools
from morning_read.prefs import state
from morning_read.prefs.read import PrefReader
from morning_read.prefs.rules import Tidy
from morning_read.schemas import ChangeMessage, MergedField, Person, PrefEvent, ReaderField
from morning_read.text import Cities, load_colleges, person_text

READ_PERSON: Final = "read_person@1"
READ_MESSAGE: Final = "read_message@1"
ANYBODY: Final = "p0001"
"""Fills the person id in the events of an example message, which belongs to nobody.
`prefs.state.record` puts in the person who clicks it."""
SPLITS: Final[tuple[db.Split, ...]] = ("dev", "calibrate", "evaluate")
EVERY_FIELD_BUT_SKILLS: Final = (
    "experience_years", "location", "work_mode", "employment_type", "pay", "role_family",
)  # fmt: skip


@dataclass(frozen=True)
class Built:
    path: Path
    rows: dict[str, int]
    """Rows written to each table."""


def build(
    settings: Settings, path: Path | None = None, splits: Collection[db.Split] = SPLITS
) -> Built:
    """Write the database to `path`. `splits` can leave people out, for work on dev people only."""
    path = path or settings.database
    content = _contents(settings, splits)
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(path.name + ".new")
    unfinished.unlink(missing_ok=True)
    database = db.connect(unfinished)
    try:
        db.metadata.create_all(database)
        with database.begin() as connection:
            rows = {t.name: db.add_rows(connection, t, given) for t, given in content}
    finally:
        database.dispose()
    os.replace(unfinished, path)
    return Built(path, rows)


def _contents(
    settings: Settings, splits: Collection[db.Split]
) -> list[tuple[sa.Table, list[db.Row]]]:
    lock, openings = read_lock(settings), read_openings(settings)
    merged = _read(settings, "fields.jsonl", MergedField)
    readers = _read(settings, "reader_fields.jsonl", ReaderField)
    known = {opening.content_hash for opening in openings}
    if known != {field.content_hash for field in merged}:
        raise ValueError("fields.jsonl and openings.jsonl do not hold the same postings")
    about = {
        "capture_date": lock.capture_date,
        "corpus_kind": lock.corpus_kind,
        "mornings": mornings(lock.capture_date),
        "readers_disagree": sorted(readers_disagree(readers) & known),
    }
    days = pools(openings, lock.capture_date)
    names = {column.name for column in db.OPENING.columns}
    reader = _reader(settings, lock.capture_date)
    people = [
        person
        for person in _read(settings, "people.jsonl", Person)
        # A variant repeats another person with one cue changed. It is for the cue test only.
        if person.variant_of is None and person.split in splits
    ]
    colleges = load_colleges(settings.data / "colleges.yaml")
    events = [
        _pref_row(position, event)
        for person in people
        for position, event in enumerate(person_events(reader, person, colleges))
    ]
    return [
        (db.META, [{"key": key, "value": canonical_json(value)} for key, value in about.items()]),
        (db.OPENING, [{k: v for k, v in o.row().items() if k in names} for o in openings]),
        (
            db.POSTING_VERSION,
            [
                {
                    "content_hash": o.content_hash, "opening_id": o.opening_id,
                    "captured_at": o.captured_at, "closed_at": None,
                }
                for o in openings
            ],
        ),
        (db.FIELD, [_merged_row(f) for f in merged] + [_reader_row(f) for f in readers]),
        (
            db.POOL_DAY,
            [
                {"morning": day, "opening_id": opening_id, "source": "reconstructed"}
                for day, pool in days.items()
                for opening_id in pool
            ],
        ),
        (
            db.PERSON,
            [
                {
                    "person_id": p.person_id, "split": p.split, "display_name": p.display_name,
                    "text_hash": p.text_hash,
                }
                for p in people
            ],
        ),
        (db.PREF_EVENT, events),
        (db.MESSAGE_ANSWER, _messages(settings, reader)),
    ]  # fmt: skip


def _read(settings: Settings, name: str, kind: Any) -> list[Any]:
    path = settings.frozen / name
    if not path.is_file():
        raise ValueError(f"{path} does not exist yet")
    return [kind.model_validate(row) for row in read_jsonl(path)]


def readers_disagree(rows: Iterable[ReaderField]) -> set[str]:
    """Postings on which the rules and the model both state a field and read it differently.

    Skills are left out, because two lists of skills nearly always differ a little.
    """
    stated: dict[tuple[str, str], dict[str, ReaderField]] = {}
    for row in rows:
        if row.reader in ("rules", "model") and row.state == "stated":
            stated.setdefault((row.content_hash, row.name), {})[row.reader] = row
    return {
        content_hash
        for (content_hash, name), found in stated.items()
        if name in EVERY_FIELD_BUT_SKILLS
        and len(found) == 2
        and not same_reading(name, read_of(found["rules"]), read_of(found["model"]))
    }


def _merged_row(field: MergedField) -> db.Row:
    row = field.row()
    del row["canary"]
    return row | {"value": _json(row["value"])}


def _reader_row(field: ReaderField) -> db.Row:
    """A reading keeps the place of its quote and never the words."""
    ref = field.quote_ref
    return {
        "content_hash": field.content_hash, "name": field.name, "reader": field.reader,
        "value": _json(field.row()["value"]), "state": field.state, "span": None,
        "start": ref.start if ref else None, "end": ref.end if ref else None,
        "span_hash": ref.span_hash if ref else None, "ats_field": field.ats_field,
    }  # fmt: skip


def _json(value: Any) -> str | None:
    return None if value is None else canonical_json(value)


# --------------------------------------------------------------------------------------
# People and messages, from recorded answers
# --------------------------------------------------------------------------------------


def _reader(settings: Settings, capture_date: str) -> PrefReader:
    boards = yaml.safe_load((settings.data / "boards.yaml").read_text("utf-8"))
    companies = tuple(sorted({board["company"] for group in boards.values() for board in group}))
    tidy = Tidy(Cities.load(settings.data / "cities.yaml"), companies)
    # Whatever mode the environment asks for, the database comes from recorded answers.
    client = make_client(dataclasses.replace(settings, mode="replay"))
    return PrefReader(client, settings.prompts, tidy, capture_date)


def person_events(
    reader: PrefReader, person: Person, colleges: Iterable[str]
) -> tuple[PrefEvent, ...]:
    text = person_text(person.turns, person.display_name, colleges)
    found = reader.person(person.person_id, text, READ_PERSON).events
    events, _ = state.record((), found, person.person_id, reader.at, whole_story=True)
    return events


def _pref_row(position: int, event: PrefEvent) -> db.Row:
    row = event.row()
    return row | {"value": _json(row["value"]), "position": position}


def _messages(settings: Settings, reader: PrefReader) -> list[db.Row]:
    rows = []
    for line in read_jsonl(settings.data / "demo_messages.jsonl"):
        message = ChangeMessage.model_validate(line)
        prefs = message.row()["current_prefs"]
        found = reader.message(ANYBODY, message.text, prefs, READ_MESSAGE)
        rows.append(
            {
                "text_key": db.message_key(message.text), "message_id": message.message_id,
                "text": message.text, "current_prefs": canonical_json(prefs),
                "action": found.action,
                "events": canonical_json([event.row() for event in found.events]),
                "not_understood": canonical_json(found.not_understood),
                "reason_dropped": found.reason_dropped,
            }
        )  # fmt: skip
    return rows
