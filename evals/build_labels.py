"""Code labels for people with a sealed card: `python -m evals.build_labels`.

Run it after `mr build-db`. It scores every person in the database with every opening and puts
the rows into `label` with source `code` (docs/ARCHITECTURE.md section 2), where they replace
older ones. It prints how many rows it wrote and nothing about how the labels fall. Evaluation
people are left out until `evals/GATE_FROZEN.json` exists.

The wide panel has no rows in the database. `evals.pipeline.load_wide` labels it in memory with
the same function.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Final

import sqlalchemy as sa

from evals.card_prefs import load_cards
from evals.score import LabelTable, Rules, label_all, postings
from morning_read import db
from morning_read.config import Settings, load_settings
from morning_read.corpus import read_openings
from morning_read.model_client import read_jsonl
from morning_read.schemas import ReaderField, SealedCard

CARDS: Final = Path("evals") / "truth" / "cards.jsonl"
WIDE: Final = Path("evals") / "truth" / "wide.jsonl"
FROZEN: Final = Path("evals") / "GATE_FROZEN.json"
RATER: Final = "code"


def code_labels(settings: Settings, cards: Sequence[SealedCard]) -> LabelTable:
    """These people with every frozen opening, from the committed reference fields."""
    rows = read_jsonl(settings.frozen / "reader_fields.jsonl")
    reference = [ReaderField.model_validate(row) for row in rows if row["reader"] == "reference"]
    jobs = postings(read_openings(settings), reference)
    return label_all(cards, jobs, Rules.load(settings.data))


def label_rows(table: LabelTable) -> Iterator[db.Row]:
    """Rows of the `label` table, one per pair."""
    for person_id, of_person in zip(table.person_ids, table.bad.tolist(), strict=True):
        for opening_id, bad in zip(table.opening_ids, of_person, strict=True):
            yield {
                "person_id": person_id, "opening_id": opening_id, "source": "code",
                "rater": RATER, "replicate": 0, "grade": "bad" if bad else "good",
                "cannot_tell": False, "quote_ref": None, "pack_id": None, "inclusion_prob": None,
            }  # fmt: skip


def build(settings: Settings, path: Path | None = None, frozen: Path | None = None) -> int:
    """Label the people in the database at `path`. Returns the number of rows written.

    `frozen` is the file whose presence opens the evaluation people.
    """
    path = path or settings.database
    closed = () if (frozen or settings.root / FROZEN).is_file() else ("evaluate",)
    if not path.is_file():
        raise FileNotFoundError(f"{path} does not exist. Run `mr build-db` first")
    database = db.connect(path)
    try:
        with database.connect() as connection:
            wanted = sa.select(db.PERSON.c.person_id).where(db.PERSON.c.split.not_in(closed))
            people = set(connection.execute(wanted).scalars())
            openings = set(connection.execute(sa.select(db.OPENING.c.opening_id)).scalars())
        cards = [c for c in load_cards(settings.root / CARDS) if c.person_id in people]
        table = code_labels(settings, cards)
        if set(table.person_ids) != people or set(table.opening_ids) != openings:
            raise ValueError(f"{path} is older than the committed files. Run `mr build-db` again")
        return db.replace_labels(database, "code", label_rows(table))
    finally:
        database.dispose()


def main() -> None:
    print(f"code labels written: {build(load_settings())}")


if __name__ == "__main__":
    main()
