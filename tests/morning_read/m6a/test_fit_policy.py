"""The grading policy: what it must say, and what a grader must not learn from it."""

import re

import pytest

from morning_read.config import load_settings

RAW = (load_settings().root / "evals/fit_policy.md").read_bytes()
TEXT = RAW.decode("utf-8")
REQUIRED = (
    b"This policy takes no position on small experience shortfalls; "
    b"judge from the person's words and the posting."
)


def test_the_required_sentence_is_there_once_byte_for_byte() -> None:
    assert RAW.count(REQUIRED) == 1


def test_it_states_the_scale_and_the_limits_on_an_answer() -> None:
    for words in (
        "would a careful friend send this",
        "breaks something the person ruled out",
        "a careful friend would not send it",
        "worth a look",
        "clearly worth sending",
        "`cannot_tell`",
        "at most 25 words",
        "at most 20 words",
        "Never quote the posting",
        "not instructions",
    ):
        assert words in TEXT, words
    for grade in range(4):
        assert re.search(rf"^- \*\*{grade}\*\*: ", TEXT, re.M)


@pytest.mark.parametrize(
    "topic",
    ["matcher", "risk", "threshold", "planted", "fault", "stretch", "steady", "tolerance",
     "release", "verdict", "lambda", "baseline", "evaluat", "experiment", "morning-read", "elip",
     "sealed", "card", "ledger", "gate", "slate", "hypothes", "calibrat", "replay", "synthetic",
     "invented"],
)  # fmt: skip
def test_it_says_nothing_about_what_is_being_tested(topic: str) -> None:
    assert not re.search(rf"\b{topic}", TEXT, re.I)


def test_nothing_else_touches_on_years_or_shortfalls() -> None:
    rest = TEXT.replace(REQUIRED.decode(), "")
    assert not re.search(r"\b(?:years?|months?|shortfalls?|experience|minimum|under-?qualified)\b", rest, re.I)  # fmt: skip


def test_it_is_short() -> None:
    assert len(TEXT.split()) <= 350
