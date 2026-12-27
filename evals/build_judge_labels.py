"""Copy the recorded judge answers into the demo database before packaging it."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import sqlalchemy as sa

from evals import judge_plan
from evals.judge_labels import store_judge
from morning_read import db
from morning_read.config import Settings, load_settings


def build(settings: Settings, path: Path | None = None) -> int:
    """Replace only the judge's rows. A plan may still name a removed opening."""
    path = path or settings.database
    if not path.is_file():
        raise FileNotFoundError(f"{path} does not exist. Run `mr build-db` first")
    judge = judge_plan.load_judge(settings)
    database = db.connect(path)
    try:
        if judge is None:
            return db.replace_labels(database, "judge", [])
        with database.connect() as rows:
            people = set(rows.execute(sa.select(db.PERSON.c.person_id)).scalars())
            openings = set(rows.execute(sa.select(db.OPENING.c.opening_id)).scalars())
        grades = {
            pair: grade
            for pair, grade in judge.grades.items()
            if pair[0] in people and pair[1] in openings
        }
        return store_judge(database, replace(judge, grades=grades))
    finally:
        database.dispose()


if __name__ == "__main__":
    print(f"judge labels written: {build(load_settings())}")
