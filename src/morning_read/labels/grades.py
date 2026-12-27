"""Import of the files that raters send back, into `evals/human/grades.jsonl`.

A rater's file holds what the rater did. The import checks it, then adds from the owner's key
what the rater was not shown: the slot, the sample, the morning and the chance of being drawn.
It refuses what says it is not a person's own grade. It cannot prove that a person typed it.
Nothing here touches a report: `make report` reads the stored files.

Together with the draw in `evals/label_sample.json`, the grades say what was drawn, returned and
lost. A slot without a grade is never filled in and never counted as good: the estimates let the
returned grades stand for it.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from morning_read.capture import removed_ids
from morning_read.config import Settings
from morning_read.labels.packet import (
    Key,
    Question,
    Sample,
    read_key,
    withdraw,
)
from morning_read.model_client import canonical_json, read_jsonl, write_file
from morning_read.schemas import (
    Grade,
    HumanGrade,
    IsoDate,
    Label,
    Record,
    Text,
)

_AGENT: Final = re.compile(r"\bagent(?:[-_ ]|\b)|-run-\d", re.I)


DRAWN: Final = ("sample", "morning", "person_id", "opening_id", "inclusion_prob")
"""What a stored grade repeats from its slot."""


class RaterRow(Record):
    """One line of the file a rater's page saves. The names are those of SCHEMAS section 5."""

    item_id: Text
    rater: Label
    grade: Grade | None
    cannot_tell: bool
    saw_full_text: bool
    consent: bool
    consent_date: IsoDate | None
    synthetic: bool


@dataclass(frozen=True)
class Read:
    rater: str
    pairs: int
    """Pairs graded in the file."""
    asked: int
    """Pairs on this rater's page."""
    removed: int
    """Grades left out because the employer asked for the posting to be removed."""
    rows: list[HumanGrade]


def grades_path(settings: Settings) -> Path:
    return settings.root / "evals" / "human" / "grades.jsonl"


def read_file(
    text: str,
    key: Key,
    today: str,
    *,
    removed: frozenset[str] = frozenset(),
    accept_synthetic: bool = False,
) -> Read:
    """The grades in one rater's file, or an error that names the first bad line.

    `accept_synthetic` exists for tests only. No command passes it, and `store` refuses such rows.
    """
    if key.synthetic and not accept_synthetic:
        raise ValueError("this packet was made from invented people; its grades are never stored")
    questions = {question.item_id: question for question in key.questions}
    found: dict[str, RaterRow] = {}
    for number, line in enumerate(text.removeprefix("\ufeff").splitlines(), 1):
        if not line.strip():
            continue
        where = f"line {number}"
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{where}: not readable; ask the rater to save again") from error
        if not isinstance(raw, dict):
            raise ValueError(f"{where}: not a grade")
        if raw.get("synthetic") is not False and not accept_synthetic:
            raise ValueError(f"{where}: marked synthetic; only a person's grade may be imported")
        if _AGENT.search(str(raw.get("rater"))):
            raise ValueError(f"{where}: rater {raw['rater']!r} is an agent; only people may grade")
        if raw.get("consent") is not True or not raw.get("consent_date"):
            raise ValueError(f"{where}: no consent with a date; nothing was imported")
        try:
            row = RaterRow.model_validate(raw)
        except ValueError as error:
            raise ValueError(f"{where}: {' '.join(str(error).split())}") from error
        _check(row, key, questions, today, where)
        if found and row.rater != next(iter(found.values())).rater:
            raise ValueError(f"{where}: a second rater in one file")
        if row.item_id in found:
            raise ValueError(f"{where}: the same question twice")
        found[row.item_id] = row
    if not found:
        raise ValueError("the file holds no grade")
    rater = next(iter(found.values())).rater
    rows = [grade for row in found.values() for grade in _filled(row, questions[row.item_id])]
    kept = [row for row in rows if row.opening_id not in removed]
    return Read(
        rater=rater,
        pairs=len(found),
        asked=sum(rater in _raters(question) for question in key.questions),
        removed=len(rows) - len(kept),
        rows=sorted(kept, key=_order),
    )


def _raters(question: Question) -> tuple[str, ...]:
    return (question.slots[0].primary, *question.slots[0].others)


def _check(
    row: RaterRow, key: Key, questions: Mapping[str, Question], today: str, where: str
) -> None:
    if row.rater in key.withdrawn:
        raise ValueError(f"{where}: {row.rater} has withdrawn; delete this file")
    if row.rater not in key.raters:
        raise ValueError(
            f"{where}: rater must be one of {', '.join(key.raters)}, not {row.rater!r}"
        )
    question = questions.get(row.item_id)
    if question is None:
        raise ValueError(f"{where}: question {row.item_id} is not in this packet")
    if row.rater not in _raters(question):
        raise ValueError(f"{where}: question {row.item_id} was not given to {row.rater}")
    if row.cannot_tell != (row.grade is None):
        raise ValueError(f"{where}: needs a grade from 0 to 3, or cannot_tell, and not both")
    # Dates here are UTC days, and a rater may live a day ahead.
    tomorrow = dt.date.fromisoformat(today) + dt.timedelta(days=1)
    if row.consent_date is None or dt.date.fromisoformat(row.consent_date) > tomorrow:
        raise ValueError(f"{where}: the consent date is in the future")


def _filled(row: RaterRow, question: Question) -> list[HumanGrade]:
    """One row for each slot the pair fills: two if it was drawn in both samples."""
    given = row.row()
    del given["item_id"]
    return [
        HumanGrade(
            slot_id=slot.slot_id,
            sample=slot.sample,
            morning=slot.morning,
            person_id=slot.person_id,
            opening_id=slot.opening_id,
            inclusion_prob=slot.inclusion_prob,
            is_primary=row.rater == slot.primary,
            **given,
        )
        for slot in question.slots
    ]


def _order(row: HumanGrade) -> tuple[str, str]:
    return row.slot_id, row.rater


def store(settings: Settings, rater: str, rows: Sequence[HumanGrade]) -> list[HumanGrade]:
    """Replace everything stored for `rater` with `rows`, and return all stored grades."""
    if any(row.synthetic for row in rows):
        raise ValueError("synthetic grades are never stored")
    if any(row.rater != rater for row in rows):
        raise ValueError(f"every row must be from {rater}")
    merged = sorted([*(r for r in load(settings) if r.rater != rater), *rows], key=_order)
    path = grades_path(settings)
    if merged:
        write_file(path, "".join(canonical_json(row.row()) + "\n" for row in merged))
    elif path.exists():
        path.unlink()
    return merged


def load(settings: Settings) -> list[HumanGrade]:
    """The stored grades of people. Empty until the owner imports a file.

    A row that does not come from a person stops the caller, so no report can count it.
    """
    rows = [HumanGrade.model_validate(row) for row in read_jsonl(grades_path(settings))]
    for row in rows:
        if row.synthetic or _AGENT.search(row.rater) or not row.consent or not row.consent_date:
            raise ValueError(f"{row.slot_id} in {grades_path(settings)} is not a person's grade")
    return rows


@dataclass(frozen=True)
class Count:
    """What is printed beside every result that uses human grades, for one sample."""

    sample: str
    drawn: int
    returned: int
    mornings_drawn: int
    """H1 only: its results rest on whole mornings."""
    mornings_returned: int
    """H1 only: mornings in which every sent job has its grade."""

    @property
    def lost(self) -> int:
        """Drawn and not back, whatever the reason."""
        return self.drawn - self.returned

    def line(self) -> str:
        text = f"{self.sample}: {self.drawn} drawn, {self.returned} returned, {self.lost} lost"
        if not self.mornings_drawn:
            return text
        lost = self.mornings_drawn - self.mornings_returned
        return (
            f"{text}. A morning with one lost grade is wholly lost: {self.mornings_drawn} mornings "
            f"drawn, {self.mornings_returned} returned, {lost} lost"
        )


def counts(sample: Sample, rows: Sequence[HumanGrade]) -> list[Count]:
    """Drawn, returned and lost, for H1 and for H2. Only a primary grade returns a slot."""
    slots = {slot.slot_id: slot for slot in sample.slots}
    for row in rows:
        slot = slots.get(row.slot_id)
        if slot is None or any(getattr(slot, name) != getattr(row, name) for name in DRAWN):
            raise ValueError(f"the grade for {row.slot_id} belongs to another draw")
    graded = {row.slot_id for row in rows if row.is_primary}
    found = []
    for name in ("H1", "H2"):
        mine = [slot for slot in sample.slots if slot.sample == name]
        mornings = {(slot.person_id, slot.morning) for slot in mine if name == "H1"}
        broken = {(slot.person_id, slot.morning) for slot in mine if slot.slot_id not in graded}
        returned = sum(slot.slot_id in graded for slot in mine)
        found.append(Count(name, len(mine), returned, len(mornings), len(mornings - broken)))
    return found


@dataclass(frozen=True)
class Open:
    """What one rater still has to send back."""

    rater: str
    withdrawn: bool
    main: list[str]
    """Slots whose published grade is theirs."""
    shared: list[str]
    """Slots they grade only to measure agreement. No estimate uses these."""


def still_open(settings: Settings, key: Key) -> list[Open]:
    """Slots without a grade, by rater code."""
    given = {(row.slot_id, row.rater) for row in load(settings)}
    return [
        Open(
            rater,
            rater in key.withdrawn,
            [
                s.slot_id
                for s in key.slots
                if s.primary == rater and (s.slot_id, rater) not in given
            ],
            [s.slot_id for s in key.slots if rater in s.others and (s.slot_id, rater) not in given],
        )
        for rater in key.raters
    ]


def import_file(settings: Settings, path: Path, today: str) -> Read:
    """Check one rater's file and store it. A later file from the same rater replaces it."""
    key = read_key(settings)
    read = read_file(path.read_text("utf-8"), key, today, removed=removed_ids(settings))
    store(settings, read.rater, read.rows)
    return read


def withdraw_rater(settings: Settings, rater: str) -> int:
    """Delete every grade of a rater who withdraws, and close the code. Returns the rows deleted."""
    withdraw(settings, rater)
    before = len(load(settings))
    left = store(settings, rater, [])
    return before - len(left)
