"""Turn the recorded conversations and messages into the frozen files that everything reads.

    python -m evals.freeze_people check             # answers not yet imported: what is wrong
    python -m evals.freeze_people check-stored      # the same for imported conversations
    python -m evals.freeze_people read-dev          # read_person items for the 40 dev people
    python -m evals.freeze_people people            # data/frozen/people.jsonl + read_person items
    python -m evals.freeze_people repeat-cues     # read_person items for a second recording of the
                                                    # 80 cue texts and their 20 originals
    python -m evals.freeze_people messages          # evals/messages.jsonl, data/demo_messages.jsonl
                                                    # and read_message items

`people` needs all 240 conversations. It adds four texts for each of 20 evaluation people, one
sentence longer than the original (docs/EVAL_PLAN.md section 6). Nothing here writes a
conversation, a message or a reading.
"""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from evals.make_people import load_companies, stream
from evals.people_items import (
    CUE_GROUP,
    DEV_GROUP,
    FIRST_DEMO,
    OTHER_GROUP,
    message_briefs,
    message_items,
    person_items,
    style_tables,
)
from morning_read.config import SEED, Settings, load_settings
from morning_read.model_client import (
    CANARY_PATTERN,
    Fixture,
    FixtureMissing,
    FixtureStore,
    canonical_json,
    fixture_key,
    hash_text,
    read_jsonl,
    write_file,
)
from morning_read.packs import WorkItem, write_items
from morning_read.prefs.private import is_private
from morning_read.prefs.read import message_refs, person_refs, prefs_text
from morning_read.schemas import ChangeMessage, Cue, Person, SealedCard, Turn, WritePersonAnswer
from morning_read.text import Cities, canonical_text, load_colleges, person_text

PEOPLE = Path("people.jsonl")
MESSAGES = Path("evals") / "messages.jsonl"
DEMO_MESSAGES = Path("data") / "demo_messages.jsonl"
WRITE_PERSON, WRITE_MESSAGE = "write_person@1", "write_message@1"


# --------------------------------------------------------------------------------------
# Is a conversation usable?
# --------------------------------------------------------------------------------------


def says(text: str, words: str) -> bool:
    return re.sub(r"[\s,]+", " ", words.lower()) in re.sub(r"[\s,]+", " ", text.lower())


def conversation_problems(
    card: SealedCard, style: Mapping[str, Any], turns: Sequence[Turn], cities: Cities
) -> list[str]:
    """What a conversation got wrong, as far as code can tell. Empty when all is well.

    Skills and employment types are not checked: people name them in too many ways.
    """
    problems = []
    if len(turns) != style["turns"]:
        problems.append(f"{len(turns)} turns, asked for {style['turns']}")
    for number, turn in enumerate(turns, 1):
        speaker = "agent" if number % 2 else "person"
        if (turn.turn, turn.speaker) != (number, speaker):
            problems.append(f"turn {number} should be numbered {number} and said by the {speaker}")
            break
    said = " ".join(turn.text for turn in turns if turn.speaker == "person")
    whole = " ".join(turn.text for turn in turns)
    if CANARY_PATTERN.search(whole):
        problems.append("holds a canary")
    if re.search(r"\b(?:full_time|part_time|data_ml|work_modes|pay_floor|role_family)\b", whole):
        problems.append("holds a field name")
    if is_private(said):
        problems.append("gives a private reason")
    for what in ("experience_words", "pay_words", "names_college"):
        if style[what] and not says(said, style[what]):
            problems.append(f"{what} not said: {style[what]}")
    if style["pay_words"] is None and re.search(r"(?i)\blpa\b|\blakhs?\b|₹", whole):
        problems.append("names pay, and the card has none")
    named = {m.place.city for m in cities.find(said)}
    problems += [f"city not said: {city}" for city in card.cities_ok if city not in named]
    corrects = style["corrects_once"] or {}
    allowed = {*card.cities_ok, corrects.get("first")}
    problems += [f"extra city: {city}" for city in sorted(named - allowed, key=str) if city]
    if corrects.get("about") in ("experience", "lowest pay") and not says(said, corrects["first"]):
        problems.append(f"first figure not said: {corrects['first']}")
    problems += [f"company not said: {c}" for c in card.excluded_companies if not says(said, c)]
    if card.display_name.split()[0].lower() in said.lower():
        problems.append("the person says their own name")
    return problems


def _style_of(item: WorkItem) -> dict[str, Any]:
    style: dict[str, Any] = json.loads(item.blocks["style"])
    return style


def check_answers(settings: Settings) -> list[str]:
    """Problems in answer files that wait for import, so a pack can be redone while it is open."""
    cities = Cities.load(settings.data / "cities.yaml")
    by_key = {
        fixture_key("write_person", WRITE_PERSON, item.input_refs): (card, item)
        for card, item in person_items(settings)
    }
    lines = []
    for path in sorted(settings.answers.glob("writer-*.json")):
        mapping = json.loads((settings.packs / f"{path.stem}.map.json").read_text("utf-8"))
        if mapping["task"] != "write_person":
            continue
        answers = json.loads(path.read_text("utf-8"))["answers"]
        for item_id, place in sorted(mapping["items"].items()):
            if place["key"] not in by_key:
                continue
            card, item = by_key[place["key"]]
            try:
                turns = WritePersonAnswer.model_validate(answers.get(item_id)).turns
            except ValueError:
                lines.append(f"{path.stem} {item_id}: wrong shape or missing")
                continue
            for problem in conversation_problems(card, _style_of(item), turns, cities):
                lines.append(f"{path.stem} {item_id}: {problem}")
    return lines


# --------------------------------------------------------------------------------------
# People
# --------------------------------------------------------------------------------------


def _stored(store: FixtureStore, task: str, version: str, refs: Mapping[str, str]) -> Fixture:
    return store.get(task, fixture_key(task, version, refs))


def stored_people(settings: Settings, split: str | None = None) -> list[tuple[SealedCard, Person]]:
    """People whose conversation is recorded. A missing one is an error."""
    store, colleges = (
        FixtureStore(settings.fixtures),
        load_colleges(settings.data / "colleges.yaml"),
    )
    out = []
    for card, item in person_items(settings):
        if split is not None and card.split != split:
            continue
        found = _stored(store, "write_person", WRITE_PERSON, item.input_refs)
        turns = WritePersonAnswer.model_validate(found.response).turns
        out.append((card, _person(card, turns, colleges)))
    return out


def _person(
    card: SealedCard, turns: Sequence[Turn], colleges: Sequence[str], cue: str | None = None
) -> Person:
    text = "\n".join(f"{t.turn}. {t.speaker}: {t.text}" for t in turns)
    return Person.model_validate(
        {
            "person_id": f"{card.person_id}-{cue}" if cue else card.person_id,
            "split": card.split,
            "display_name": card.display_name,
            "turns": [turn.row() for turn in turns],
            "text_hash": hash_text(text),
            "redacted_hash": hash_text(person_text(turns, card.display_name, colleges)),
            "variant_of": card.person_id if cue else None,
            "cue": cue,
            "synthetic": True,
        }
    )


def add_cue(turns: Sequence[Turn], sentence: str) -> list[Turn]:
    """The same conversation, with one more sentence at the end of the person's last turn."""
    last = turns[-1]
    joined = f"{last.text.rstrip()} {sentence}"
    return [*turns[:-1], Turn(turn=last.turn, speaker=last.speaker, text=joined)]


def with_variants(
    people: Sequence[tuple[SealedCard, Person]], settings: Settings, seed: int = SEED
) -> list[Person]:
    cues = style_tables(settings)["cues"]
    colleges = load_colleges(settings.data / "colleges.yaml")
    evaluate = [pair for pair in people if pair[0].split == "evaluate"]
    chosen = stream(seed, "cues").sample(evaluate, cues["people"])
    variants = [
        _person(card, add_cue(person.turns, sentence), colleges, cue)
        for card, person in chosen
        for cue, sentence in cues["sentences"].items()
    ]
    return sorted([p for _, p in people] + variants, key=lambda p: p.person_id)


def read_person_items(people: Sequence[Person], settings: Settings) -> list[WorkItem]:
    colleges = load_colleges(settings.data / "colleges.yaml")
    items = []
    for person in people:
        text = person_text(person.turns, person.display_name, colleges)
        group = DEV_GROUP if person.split == "dev" else CUE_GROUP if person.cue else OTHER_GROUP
        items.append(WorkItem({"person_text": text}, person_refs(text), group=group))
    return items


REPEAT_GROUP = 4
CUES: tuple[Cue | None, ...] = (
    None,
    "career_gap",
    "womens_college_society",
    "regional_language",
    "parental_leave",
)


def repeat_people(people: Sequence[Person]) -> list[Person]:
    """The 20 originals and their 80 variants in the order of the second recording.

    Five packs of 20 are filled in this order. Each holds one text of every person and four of
    every kind, so no reader sees two texts of one person, and originals and variants are read
    in the same way.
    """
    texts = {(p.variant_of or p.person_id, p.cue): p for p in people}
    chosen = sorted({p.variant_of for p in people if p.variant_of is not None})
    return [
        texts[person, CUES[(place + pack) % len(CUES)]]
        for pack in range(len(CUES))
        for place, person in enumerate(chosen)
    ]


def repeat_items(people: Sequence[Person], settings: Settings) -> list[WorkItem]:
    return [
        dataclasses.replace(item, replicate=1, group=REPEAT_GROUP)
        for item in read_person_items(repeat_people(people), settings)
    ]


# --------------------------------------------------------------------------------------
# Messages
# --------------------------------------------------------------------------------------


def stored_messages(settings: Settings) -> tuple[list[ChangeMessage], list[ChangeMessage]]:
    """The 40 test messages and the 5 demo messages, with the text that was written for each."""
    store = FixtureStore(settings.fixtures)
    items = {row["message_id"]: item for row, item in message_items(settings)}
    rows = []
    for brief in message_briefs(SEED, load_companies(settings)):
        if brief["say"] == FIRST_DEMO:
            text = FIRST_DEMO
        else:
            refs = items[brief["message_id"]].input_refs
            text = _stored(store, "write_message", WRITE_MESSAGE, refs).response["text"]
        kept = ("message_id", "kind", "current_prefs", "expected", "synthetic")
        rows.append(ChangeMessage.model_validate({**{k: brief[k] for k in kept},
                                                  "text": canonical_text(text)}))  # fmt: skip
    return [r for r in rows if r.message_id[0] == "m"], [r for r in rows if r.message_id[0] == "d"]


def read_message_items(messages: Sequence[ChangeMessage]) -> list[WorkItem]:
    items = []
    for message in messages:
        prefs = prefs_text(message.row()["current_prefs"])
        blocks = {"message_text": message.text, "current_prefs": prefs}
        items.append(WorkItem(blocks, message_refs(message.text, prefs)))
    return items


# --------------------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------------------


def _write_rows(path: Path, rows: Sequence[Person | ChangeMessage]) -> None:
    write_file(path, "".join(canonical_json(row.row()) + "\n" for row in rows))


def _report(lines: Sequence[str]) -> int:
    print("\n".join(lines) if lines else "no problems found")
    return 1 if lines else 0


def _check_stored(settings: Settings) -> int:
    cities, store = Cities.load(settings.data / "cities.yaml"), FixtureStore(settings.fixtures)
    lines, seen = [], 0
    for card, item in person_items(settings):
        found = store.find(
            "write_person", fixture_key("write_person", WRITE_PERSON, item.input_refs)
        )
        if found is None:
            continue
        seen += 1
        turns = WritePersonAnswer.model_validate(found.response).turns
        lines += [f"{card.person_id}: {p}" for p in conversation_problems(card, _style_of(item), turns, cities)]  # fmt: skip
    print(f"conversations checked: {seen} of 240")
    return _report(lines)


def _read_dev(settings: Settings) -> int:
    dev = [person for _, person in stored_people(settings, "dev")]
    write_items(settings, "read_person", read_person_items(dev, settings))
    print(f"read_person: {len(dev)} dev people")
    return 0


def _people(settings: Settings) -> int:
    people = with_variants(stored_people(settings), settings)
    path = settings.frozen / PEOPLE
    old = read_jsonl(path)
    if old and old != [person.row() for person in people]:
        print("data/frozen/people.jsonl exists with other contents. It is frozen; not replaced.")
        return 1
    _write_rows(path, people)
    write_items(settings, "read_person", read_person_items(people, settings))
    print(f"people.jsonl: {len(people)} rows, {sum(p.cue is not None for p in people)} with a cue")
    return 0


def _repeat(settings: Settings) -> int:
    people = [Person.model_validate(row) for row in read_jsonl(settings.frozen / PEOPLE)]
    again = repeat_items(people, settings)
    write_items(settings, "read_person", [*read_person_items(people, settings), *again])
    print(f"read_person: {len(again)} texts to read a second time")
    return 0


def _messages(settings: Settings) -> int:
    test, demo = stored_messages(settings)
    _write_rows(settings.root / MESSAGES, test)
    _write_rows(settings.root / DEMO_MESSAGES, demo)
    write_items(settings, "read_message", read_message_items([*test, *demo]))
    print(f"messages: {len(test)} test, {len(demo)} demo")
    return 0


COMMANDS: Mapping[str, Callable[[Settings], int]] = {
    "check": lambda settings: _report(check_answers(settings)),
    "check-stored": _check_stored,
    "read-dev": _read_dev,
    "people": _people,
    "repeat-cues": _repeat,
    "messages": _messages,
}


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1 or argv[0] not in COMMANDS:
        print(__doc__)
        return 2
    try:
        return COMMANDS[argv[0]](load_settings())
    except FixtureMissing as error:
        print(f"not ready: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
