"""The decision records of docs/ARCHITECTURE.md section 11: eight, one page each, all indexed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from morning_read import risk

FOLDER = Path(__file__).resolve().parents[3] / "docs" / "decisions"
EXPECTED = (
    "0001-slate-before-gate.md",
    "0002-fixture-keys-from-content-hashes.md",
    "0003-sqlite-now.md",
    "0004-one-risk-unit-by-morning.md",
    "0005-fixed-comparison-sets-the-verdict.md",
    "0006-no-model-call-in-the-live-path.md",
    "0007-rejected-alternatives.md",
    "0008-margins-and-power.md",
)
HEADINGS = ["The usual approach", "What was chosen", "Why", "Where it still fails"]
MOST_WORDS = 480
"""One page, headings and code names included."""


def test_there_are_exactly_eight_records_and_an_index() -> None:
    found = {path.relative_to(FOLDER).as_posix() for path in FOLDER.rglob("*") if path.is_file()}
    assert found == {*EXPECTED, "README.md"}


@pytest.mark.parametrize("name", EXPECTED)
def test_a_record_answers_the_four_questions_on_one_page(name: str) -> None:
    text = (FOLDER / name).read_text("utf-8")
    assert re.findall(r"^# (\d{4})\. ", text, re.M) == [name[:4]]
    assert re.findall(r"^## (.+)$", text, re.M) == HEADINGS
    parts = re.split(r"^## .+$", text, flags=re.M)[1:]
    assert all(part.strip() for part in parts)
    assert 250 <= len(text.split()) <= MOST_WORDS


def test_the_index_lists_every_record_once_in_order() -> None:
    index = (FOLDER / "README.md").read_text("utf-8")
    assert re.findall(r"\]\(([^)]+)\)", index) == list(EXPECTED)


def test_record_4_lists_the_risk_features_exactly() -> None:
    """`m6a/test_risk_model.py` guards the allowlist itself. This keeps the record's copy true."""
    text = (FOLDER / EXPECTED[3]).read_text("utf-8")
    listed = text.split("eleven features:")[1].split(". A test fails")[0]
    assert tuple(re.findall(r"`([^`]+)`", listed)) == risk.FEATURES
