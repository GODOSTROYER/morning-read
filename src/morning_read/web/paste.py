"""A posting that a visitor pastes: read by rules, put beside the jobs of one morning, forgotten.

The text is data. It is read for seven facts and has no other way to reach a decision, so words in
it that give orders do nothing. No link in it is followed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Final

import numpy as np

from morning_read.fields.rules import merge, to_rows
from morning_read.hashing import hash_text
from morning_read.schemas import MergedField, Opening
from morning_read.text import canonical_text
from morning_read.web import trace, words
from morning_read.web.demo import Demo, Week

LIMIT: Final = 20_000
TITLE: Final = "Your pasted posting"
NO_COMPANY: Final = "not read from pasted text"
"""Stands where a company's name would. Nobody leaves out a company of that name."""
OPENING_ID: Final = "invented:pasted:0"
_TAG: Final = re.compile(r"</?[a-zA-Z][^>]*>")


@dataclass(frozen=True)
class Pasted:
    trace: trace.Trace
    week: Week
    morning: int
    had_markup: bool


def problem(raw: str) -> str | None:
    """What stops this text from being read, in plain words."""
    if not raw.strip():
        return "Paste some text first."
    if len(raw) > LIMIT:
        return (
            f"That is {len(raw):,} characters. Paste at most {LIMIT:,} characters of the posting."
        )
    if not re.search(r"\w", canonical_text(raw)):
        return "There are no words in that text. Paste the text of a posting."
    return None


def read(demo: Demo, person_id: str, raw: str) -> Pasted:
    """The trace of the text for one person, on the last of the five mornings."""
    text = canonical_text(raw)
    digest = hash_text(text)
    fields = merge(digest, to_rows(digest, "rules", demo.reader.read(text)), text)
    morning = len(demo.corpus.dates)
    week = demo.week_from(
        person_id, demo.preferences.events(person_id), _beside(demo, digest, fields)
    )
    opening = week.scene.corpus.index_of[OPENING_ID]
    return Pasted(trace.build(week, opening, morning), week, morning, bool(_TAG.search(raw)))


def _beside(demo: Demo, digest: str, fields: list[MergedField]) -> Any:
    """The corpus with this posting open on the last morning. Nothing keeps it but the caller."""
    corpus, today = demo.corpus, demo.capture_date
    opening = Opening.model_construct(
        opening_id=OPENING_ID, ats="invented", board="pasted", company=NO_COMPANY, title=TITLE,
        location_text="", url="", published_at=today, published_is_last=False, captured_at=today,
        last_seen_live_at=today, content_hash=digest, synthetic=False,
    )  # fmt: skip
    live = np.zeros((len(corpus.dates), 1), dtype=np.bool_)
    live[-1] = True
    return replace(
        corpus,
        openings=(*corpus.openings, opening),
        fields=(*corpus.fields, {field.name: field for field in fields}),
        live=np.hstack([corpus.live, live]),
        disagree=np.append(corpus.disagree, 0.0),
    )


def as_json(found: Pasted) -> dict[str, Any]:
    shown = found.trace
    return {
        "read_by": words.RULES_ONLY,
        "person": found.week.person.name,
        "morning": found.morning,
        "headline": shown.headline,
        "checks": [
            {"check": row.name, "posting": row.posting, "person": list(row.person_quotes),
             "results": dict(zip((o.rule for o in shown.outcomes), row.results, strict=True))}
            for row in shown.rows
        ],
        "decisions": [
            {"rule": o.rule, "action": o.action, "reason": o.reason, "check_this": o.check_this,
             "question": o.question}
            for o in shown.outcomes
        ],
    }  # fmt: skip
