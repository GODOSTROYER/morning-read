"""The one database file: tables, append-only writes, and loaders (docs/ARCHITECTURE.md section 3).

SQL goes through SQLAlchemy Core and uses nothing that only SQLite has. JSON values are stored as
text in one fixed form. `build_db` fills the file; the web app only reads it.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

import sqlalchemy as sa
import yaml

from morning_read.engine import Ledger, Run
from morning_read.fields.rules import SkillNames
from morning_read.hashing import canonical_json, hash_json, hash_text
from morning_read.schemas import (
    CANARIES,
    DecisionEvent,
    MergedField,
    Opening,
    PrefEvent,
)
from morning_read.text import Cities
from morning_read.world import Corpus, make_corpus

Row = dict[str, Any]
Split = Literal["dev", "calibrate", "evaluate"]

metadata = sa.MetaData()


def _text(name: str, **given: Any) -> sa.Column[Any]:
    return sa.Column(name, sa.Text, nullable=given.pop("nullable", False), **given)


def _maybe(name: str, kind: Any = sa.Text) -> sa.Column[Any]:
    return sa.Column(name, kind, nullable=True)


def _number(name: str, kind: Any = sa.Integer, **given: Any) -> sa.Column[Any]:
    return sa.Column(name, kind, nullable=False, **given)


META = sa.Table("meta", metadata, _text("key", primary_key=True), _text("value"))
"""The capture date, the five mornings, the kind of corpus, and the postings read two ways."""

OPENING = sa.Table(
    "opening", metadata,
    _text("opening_id", primary_key=True), _text("ats"), _text("board"), _text("company"),
    _text("title"), _text("location_text"), _text("url"), _text("published_at"),
    _number("published_is_last", sa.Boolean), _text("last_seen_live_at"),
    _number("synthetic", sa.Boolean),
)  # fmt: skip
POSTING_VERSION = sa.Table(
    "posting_version", metadata,
    _text("content_hash", primary_key=True), _text("opening_id"), _text("captured_at"),
    _maybe("closed_at"),
)  # fmt: skip
FIELD = sa.Table(
    "field", metadata,
    _text("content_hash", primary_key=True), _text("name", primary_key=True),
    _text("reader", primary_key=True), _maybe("value"), _text("state"), _maybe("span"),
    _maybe("start", sa.Integer), _maybe("end", sa.Integer), _maybe("span_hash"),
    _maybe("ats_field"),
)  # fmt: skip
POOL_DAY = sa.Table(
    "pool_day", metadata,
    _number("morning", primary_key=True, autoincrement=False),
    _text("opening_id", primary_key=True), _text("source"),
)  # fmt: skip
PERSON = sa.Table(
    "person", metadata,
    _text("person_id", primary_key=True), _text("split"), _text("display_name"),
    _text("text_hash"),
)  # fmt: skip
PREF_EVENT = sa.Table(
    "pref_event", metadata,
    _text("event_id", primary_key=True), _number("position"), _text("person_id", index=True),
    _text("field"), _text("op"), _maybe("value"), _text("strength"), _text("status"),
    _maybe("valid_until"), _maybe("source_quote"), _number("reason_dropped", sa.Boolean),
    _maybe("turn", sa.Integer), _maybe("supersedes"), _text("at"),
)  # fmt: skip
MESSAGE_ANSWER = sa.Table(
    "message_answer", metadata,
    _text("text_key", primary_key=True), _text("message_id"), _text("text"),
    _text("current_prefs"), _text("action"), _text("events"), _text("not_understood"),
    _number("reason_dropped", sa.Boolean),
)  # fmt: skip
DECISION_EVENT = sa.Table(
    "decision_event", metadata,
    _text("event_id", primary_key=True), _text("run_id", index=True), _text("policy_id"),
    _text("policy_hash"), _text("label_source"), _maybe("lambda", sa.Float), _number("morning"),
    _text("person_id"), _text("opening_id"), _text("content_hash"), _text("pref_state_hash"),
    _text("checks"), _maybe("risk", sa.Float), _text("stage"), _text("action"),
    _text("reason_code"), _maybe("slate_position", sa.Integer),
    _maybe("shown_position", sa.Integer), _number("p_send", sa.Float),
    _maybe("p_position", sa.Float), _maybe("shown_hash"), _number("slates_14d"),
    _number("panel_count_today"), _text("actor"), _maybe("p_company_yes", sa.Float),
    _text("p_company_yes_status"),
)  # fmt: skip
STAGE_COUNT = sa.Table(
    "stage_count", metadata,
    _text("run_id", primary_key=True), _number("morning", primary_key=True, autoincrement=False),
    _text("person_id", primary_key=True), _text("stage", primary_key=True), _number("openings"),
)  # fmt: skip
"""Openings with no event of their own, counted by stage."""
LABEL = sa.Table(
    "label", metadata,
    _text("person_id", primary_key=True), _text("opening_id", primary_key=True),
    _text("source", primary_key=True), _text("rater", primary_key=True),
    _number("replicate", primary_key=True, autoincrement=False), _maybe("grade"),
    _number("cannot_tell", sa.Boolean), _maybe("quote_ref"), _maybe("pack_id"),
    _maybe("inclusion_prob", sa.Float),
)  # fmt: skip
RUN = sa.Table(
    "run", metadata,
    _text("run_id", primary_key=True), _text("policy_id"), _text("policy_hash"),
    _text("label_source"), _maybe("lambda", sa.Float), _number("seed", sa.BigInteger),
    _text("input_hash"),
)  # fmt: skip

# A guard in the file itself. SQL for triggers differs between databases, so another one would
# need its own: `add_rows` never rewrites a row anywhere.
for _table in (RUN, DECISION_EVENT, STAGE_COUNT):
    for _change in ("UPDATE", "DELETE"):
        sa.event.listen(
            _table,
            "after_create",
            sa.DDL(  # type: ignore[no-untyped-call]
                f"CREATE TRIGGER {_table.name}_no_{_change.lower()} BEFORE {_change} ON {_table.name} "
                f"BEGIN SELECT RAISE(ABORT, '{_table.name} is append-only'); END"
            ).execute_if(dialect="sqlite"),
        )


def connect(database: Path | str) -> sa.Engine:
    """An engine for a file, or for any database URL."""
    return sa.create_engine(f"sqlite:///{database}" if isinstance(database, Path) else database)


# --------------------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------------------


class RowChanged(ValueError):
    """A stored row differs from the one offered. Rows are never rewritten."""


_CHUNK: Final = 500


def add_rows(database: sa.Connection, table: sa.Table, rows: Iterable[Row]) -> int:
    """Insert the rows that are not there yet, in order of key, and return how many.

    A row that is stored with other content raises `RowChanged`, and nothing is written.
    """
    keys = [column.name for column in table.primary_key]
    offered: dict[tuple[Any, ...], Row] = {}
    for row in rows:
        key = tuple(row[name] for name in keys)
        if offered.setdefault(key, row) != row:
            raise RowChanged(f"{table.name} {key} was offered twice with different content")
    ordered = sorted(offered)
    known = set()
    for start in range(0, len(ordered), _CHUNK):
        part = ordered[start : start + _CHUNK]
        first = table.c[keys[0]]
        found = sa.select(table).where(first.in_(sorted({key[0] for key in part})))
        for stored in database.execute(found).mappings():
            key = tuple(stored[name] for name in keys)
            if key in offered:
                if dict(stored) != offered[key]:
                    raise RowChanged(f"{table.name} {key} is already stored with other content")
                known.add(key)
    new = [offered[key] for key in ordered if key not in known]
    if new:
        database.execute(sa.insert(table), new)
    return len(new)


def write_ledger(database: sa.Engine, result: Run, given: Ledger) -> int:
    """Append one run with its events and counts. Writing the same run again adds nothing.

    Returns the number of new events.
    """
    slates = result.slates
    if given.run_id != result.run_id(given.label_source):
        raise ValueError("the ledger belongs to another run")
    run = {
        "run_id": given.run_id, "policy_id": slates.policy.id, "policy_hash": result.policy_hash,
        "label_source": given.label_source, "lambda": result.lam, "seed": result.seed,
        "input_hash": result.input_hash,
    }  # fmt: skip
    counts = [
        {"run_id": given.run_id, "morning": m, "person_id": p, "stage": stage, "openings": n}
        for m, p, stage, n in given.counts
    ]
    with database.begin() as connection:
        add_rows(connection, RUN, [run])
        add_rows(connection, STAGE_COUNT, counts)
        return add_rows(connection, DECISION_EVENT, map(_event_row, given.events))


def _event_row(event: DecisionEvent) -> Row:
    row = event.row()
    del row["canary"]  # the same on every row, and put back on reading
    return row | {"checks": canonical_json(row["checks"])}


def replace_labels(database: sa.Engine, source: str, rows: Iterable[Row]) -> int:
    """Put these label rows in place of every row of one source. Labels are not a ledger."""
    given = list(rows)
    if any(row["source"] != source for row in given):
        raise ValueError(f"every row must have the source {source!r}")
    with database.begin() as connection:
        connection.execute(sa.delete(LABEL).where(LABEL.c.source == source))
        return add_rows(connection, LABEL, given)


# --------------------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------------------


def _rows(database: sa.Engine, query: sa.Select[Any]) -> Iterator[Row]:
    with database.connect() as connection:
        for row in connection.execute(query).mappings():
            yield dict(row)


def meta(database: sa.Engine) -> dict[str, Any]:
    return {row["key"]: json.loads(row["value"]) for row in _rows(database, sa.select(META))}


def load_corpus(database: sa.Engine, data: Path) -> Corpus:
    """The openings, merged fields and pools. `data` holds `cities.yaml` and `skills.yaml`."""
    about = meta(database)
    joined = sa.select(OPENING, POSTING_VERSION.c.content_hash, POSTING_VERSION.c.captured_at).join(
        POSTING_VERSION, POSTING_VERSION.c.opening_id == OPENING.c.opening_id
    )
    openings = [Opening.model_validate(row) for row in _rows(database, joined)]
    fields: dict[str, list[MergedField]] = {}
    for row in _rows(database, sa.select(FIELD).where(FIELD.c.reader == "merged")):
        value = None if row["value"] is None else json.loads(row["value"])
        merged = MergedField.model_validate(row | {"value": value, "canary": CANARIES["field"]})
        fields.setdefault(merged.content_hash, []).append(merged)
    pools: dict[int, list[str]] = {n: [] for n in range(1, len(about["mornings"]) + 1)}
    for row in _rows(database, sa.select(POOL_DAY)):
        pools[row["morning"]].append(row["opening_id"])
    tables = [(data / name).read_text("utf-8") for name in ("cities.yaml", "skills.yaml")]
    skills = SkillNames(yaml.safe_load(tables[1]))
    return make_corpus(
        openings, fields, about["mornings"], pools, Cities.load(data / "cities.yaml").resolve,
        tidy_skills=skills.tidy, disagree=frozenset(about["readers_disagree"]),
        names_hash=hash_json(tables),
    )  # fmt: skip


def load_people(database: sa.Engine, *splits: Split) -> dict[str, tuple[PrefEvent, ...]]:
    """Each person's preference events, for `world.panel_from_events`. No split means everyone."""
    people = sa.select(PERSON.c.person_id).order_by(PERSON.c.person_id)
    if splits:
        people = people.where(PERSON.c.split.in_(splits))
    found: dict[str, list[PrefEvent]] = {r["person_id"]: [] for r in _rows(database, people)}
    events = sa.select(PREF_EVENT).order_by(PREF_EVENT.c.person_id, PREF_EVENT.c.position)
    for row in _rows(database, events):
        del row["position"]
        if row["person_id"] in found:
            found[row["person_id"]].append(_pref_event(row))
    return {person_id: tuple(events) for person_id, events in found.items()}


def _pref_event(row: Row) -> PrefEvent:
    value = None if row["value"] is None else json.loads(row["value"])
    return PrefEvent.model_validate(row | {"value": value})


def load_labels(database: sa.Engine, source: str) -> dict[tuple[str, str], str]:
    """`good`, `bad` or `cannot_tell` by person and opening, for `replay.label_table`.

    For `code` labels, which have one row per pair.
    """
    found: dict[tuple[str, str], str] = {}
    for row in _rows(database, sa.select(LABEL).where(LABEL.c.source == source)):
        key = (row["person_id"], row["opening_id"])
        if key in found:
            raise ValueError(f"{source} has more than one label for {key}")
        found[key] = "cannot_tell" if row["cannot_tell"] else row["grade"]
    return found


def read_ledger(database: sa.Engine, run_id: str) -> tuple[DecisionEvent, ...]:
    """The events of one run, by morning, person and risk."""
    events = DECISION_EVENT.c
    query = (
        sa.select(DECISION_EVENT)
        .where(events.run_id == run_id)
        .order_by(events.morning, events.person_id, events.risk, events.opening_id)
    )
    return tuple(
        DecisionEvent.model_validate(
            row | {"checks": json.loads(row["checks"]), "canary": CANARIES["decision"]}
        )
        for row in _rows(database, query)
    )


# --------------------------------------------------------------------------------------
# Recorded answers to typed messages
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MessageAnswer:
    """What the model made of one example message, read before the app was built."""

    message_id: str
    text: str
    current_prefs: dict[str, Any]
    """What the model was told the person had said before."""
    action: Literal["apply", "pending", "ask", "none"]
    events: tuple[PrefEvent, ...]
    not_understood: tuple[str, ...]
    reason_dropped: bool


def message_key(text: str) -> str:
    """The hash of a message with case, spacing, quotes and end punctuation set aside."""
    plain = unicodedata.normalize("NFC", text).casefold()
    words = re.sub(r"[^\w\s.+#%-]", "", plain).split()
    return hash_text(" ".join(words).rstrip("."))


def find_message(database: sa.Engine, text: str) -> MessageAnswer | None:
    """The recorded answer to a typed message, or None if this one was not read in advance."""
    query = sa.select(MESSAGE_ANSWER).where(MESSAGE_ANSWER.c.text_key == message_key(text))
    for row in _rows(database, query):
        return MessageAnswer(
            row["message_id"], row["text"], json.loads(row["current_prefs"]), row["action"],
            tuple(PrefEvent.model_validate(event) for event in json.loads(row["events"])),
            tuple(json.loads(row["not_understood"])), row["reason_dropped"],
        )  # fmt: skip
    return None


def example_messages(database: sa.Engine) -> list[str]:
    """The texts that have a recorded answer, in the order of the file."""
    query = sa.select(MESSAGE_ANSWER.c.text).order_by(MESSAGE_ANSWER.c.message_id)
    return [row["text"] for row in _rows(database, query)]
