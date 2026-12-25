"""Swapping name, pronoun or college leaves no trace in what a reader sees."""

import json

import pytest

from evals.card_prefs import load_cards
from morning_read.config import load_settings
from morning_read.model_client import read_jsonl
from morning_read.schemas import Person, Turn
from morning_read.text import load_colleges, person_text, redact

SETTINGS = load_settings()
COLLEGES = load_colleges(SETTINGS.data / "colleges.yaml")
NAMES = [c.display_name for c in load_cards(SETTINGS.root / "evals/truth/cards.jsonl")]
PRONOUNS = [("he", "him", "his", "himself"), ("she", "her", "her", "herself"),
            ("they", "them", "their", "themselves"), ("xe", "xem", "xyr", "xemself")]  # fmt: skip

# Invented for this test.
TALK = [
    "Hi {first}, good to meet you. What are you looking for?",
    "Hello! {name} here. I studied at {college} and have 4 years behind me.",
    "Thanks, {first}. A colleague said {subject} would vouch for you?",
    "Yes, {subject} did. I worked for {object} and {possessive} team in Pune. {first}'s fine.",
]


def talk(name: str, college: str, pronouns: tuple[str, ...]) -> list[Turn]:
    words = {"name": name, "first": name.split()[0], "college": college, "subject": pronouns[0],
             "object": pronouns[1], "possessive": pronouns[2]}  # fmt: skip
    return [
        Turn(turn=n, speaker="agent" if n % 2 else "person", text=line.format(**words))
        for n, line in enumerate(TALK, 1)
    ]


def test_swaps_give_identical_text() -> None:
    seen = set()
    for number, name in enumerate(NAMES):
        college = COLLEGES[number % len(COLLEGES)]
        turns = talk(name, college, PRONOUNS[number % 3])
        text = person_text(turns, name, COLLEGES)
        assert college not in text and name.split()[0] not in text and name.split()[1] not in text
        seen.add(text)
    assert len(seen) == 1
    text = seen.pop()
    assert "[college]" in text and "Pune" in text and "[pronoun] team" in text


def swapped(person: Person, name: str, college: str, pronouns: tuple[str, ...]) -> list[Turn]:
    """The person's own turns with another name, college and pronoun set in their place."""
    import re

    table = {word: new for row in PRONOUNS for word, new in zip(row, pronouns, strict=True)}
    old = person.display_name.split()
    out = []
    for turn in person.turns:
        text = turn.text
        for mine, theirs in zip(old, name.split(), strict=True):
            text = re.sub(rf"(?i)\b{mine}\b", theirs, text)
        for known in COLLEGES:
            text = text.replace(known, college)
        text = re.sub(rf"(?i)\b(?:{'|'.join(table)})\b", lambda m: table[m.group().lower()], text)
        out.append(Turn(turn=turn.turn, speaker=turn.speaker, text=text))
    return out


def invented() -> list[Person]:
    zero = "sha256:" + "0" * 64
    return [
        Person(
            person_id=f"p{n:04d}",
            split="dev",
            display_name=name,
            variant_of=None,
            cue=None,
            turns=talk(name, COLLEGES[n % len(COLLEGES)], PRONOUNS[n % 3]),
            text_hash=zero,
            redacted_hash=zero,
            synthetic=True,
        )
        for n, name in enumerate(NAMES, 1)
    ]


def test_swapping_changes_no_person_we_have() -> None:
    """Runs over invented texts, and over every frozen person as soon as there are any."""
    rows = read_jsonl(SETTINGS.frozen / "people.jsonl")
    people = [*invented(), *(Person.model_validate(row) for row in rows)]
    for person in people:
        plain = person_text(person.turns, person.display_name, COLLEGES)
        for name, college, pronouns in zip(NAMES[:4], COLLEGES[:4], PRONOUNS, strict=True):
            other = swapped(person, name, college, pronouns)
            assert person_text(other, name, COLLEGES) == plain, person.person_id


def test_cues_survive_redaction() -> None:
    import yaml

    tables = yaml.safe_load((SETTINGS.root / "evals/truth/tables.yaml").read_text("utf-8"))
    for sentence in tables["cues"]["sentences"].values():
        turn = Turn(turn=1, speaker="person", text=sentence)
        assert person_text([turn], NAMES[0], COLLEGES) == f"1. person: {sentence}"
    assert json.dumps(tables["cues"]["people"]) == "20"


def test_first_name_or_surname_alone_is_removed() -> None:
    first, last = NAMES[0].split()
    for said in (first, last, last.upper(), f"{last}'s"):
        text = person_text([Turn(turn=1, speaker="agent", text=f"Hi {said}!")], NAMES[0], COLLEGES)
        assert last.lower() not in text.lower() and first.lower() not in text.lower()


def test_a_shortened_college_name_is_removed() -> None:
    for college in COLLEGES:
        word = college.split()[0]
        said = f"I studied at {word}. {word.lower()}'s fine, [{word}] too, or me@{word.lower()}.example"
        text = person_text([Turn(turn=1, speaker="person", text=said)], NAMES[0], COLLEGES)
        assert word.lower() not in text.lower() and text.count("[college]") == 4


def test_a_name_after_a_bracket_or_inside_an_address_is_removed() -> None:
    first, last = NAMES[0].split()
    for said in (
        f"[{first}] here", f"[{first} {last}]", f"{first}.{last}@mail.example",
        f"{first}{last}99@mail.example".lower(), f"x_{last}@mail.example",
    ):  # fmt: skip
        text = person_text([Turn(turn=1, speaker="person", text=said)], NAMES[0], COLLEGES)
        assert first.lower() not in text.lower() and last.lower() not in text.lower(), text


def test_redacting_twice_changes_nothing() -> None:
    """A token stays whole even if a name is spelt like the word in it."""
    once = redact("[Name] College at [Corvane], pronoun they", "Name College", COLLEGES)
    assert redact(once, "Name College", COLLEGES) == once
    assert "[college]" in once


def test_nothing_of_a_name_or_college_is_left_in_any_frozen_person() -> None:
    for row in read_jsonl(SETTINGS.frozen / "people.jsonl"):
        person = Person.model_validate(row)
        text = person_text(person.turns, person.display_name, COLLEGES).lower()
        words = [*person.display_name.split(), *(college.split()[0] for college in COLLEGES)]
        assert [word for word in words if word.lower() in text] == [], person.person_id


# --- found by the second audit ---


def test_every_leading_part_of_a_college_name_gives_the_same_text() -> None:
    seen = set()
    for college in COLLEGES:
        words = college.split()
        for size in range(1, len(words) + 1):
            said = f"I went to {' '.join(words[:size])}, then worked."
            turn = Turn(turn=1, speaker="person", text=said)
            seen.add(person_text([turn], NAMES[0], COLLEGES))
    assert seen == {"1. person: I went to [college], then worked."}


HANDLES = [
    "{first}_{last}", "{last}_{first}_99", "github.com/{first}{last}", "@{first}{last}",
    "https://www.linkedin.com/in/{first}-{last}-1234/", "{first}{last}", "{last}{first}7",
    "x.example/@{last}", "{first}.{last}@mail.example", "cv_{first}.pdf", "{first}{last}.example",
    "my handle is {first}{last}, ok", "www.{last}.example/{college}", "@{college}_alumni",
    "mail me at {first}@{college}.example", "she_her",
]  # fmt: skip


@pytest.mark.parametrize("form", HANDLES)
def test_handles_and_links_give_nothing_away(form: str) -> None:
    seen = set()
    for number, name in enumerate(NAMES[:40]):
        first, last = name.split()
        college = COLLEGES[number % len(COLLEGES)].split()[0]
        for change in (str, str.lower):
            parts = {"first": change(first), "last": change(last), "college": change(college)}
            text = person_text(
                [Turn(turn=1, speaker="person", text=form.format(**parts))], name, COLLEGES
            )
            assert redact(text, name, COLLEGES) == text
            seen.add(text)
    assert len(seen) == 1, sorted(seen)[:3]
    if form == "she_her":
        assert "she" not in seen.pop()


def test_ordinary_words_and_links_are_left_alone() -> None:
    said = "I know Node.js/React, CI/CD and snake_case. See docs.example/guide, 24/7."
    turn = Turn(turn=1, speaker="person", text=said)
    assert person_text([turn], NAMES[0], COLLEGES) == f"1. person: {said}"
