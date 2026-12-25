"""Score the readings of people and messages against what they were written from.

    python -m evals.score_prefs            # writes reports/prefs.json; needs all 240 people,
                                           # and logs the use of the evaluation people
    python -m evals.score_prefs dev        # prints the 40 dev people, the only ones to tune on
    python -m evals.score_prefs messages   # prints the 40 test messages

Two readers are compared: the recorded one (`prefs.read`) and the rules (`prefs.rules`), which
is the baseline. People are scored against their sealed cards, messages against the action and
value their brief was drawn with. Code does the scoring; nobody grades anything.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evals.card_prefs import card_values, load_cards
from evals.freeze_people import repeat_people, says, stored_people
from evals.make_people import TRUTH, load_companies
from evals.panel_use import NO_POLICY, Uncommitted, add_line, scored_commit
from morning_read.config import Settings, load_settings
from morning_read.model_client import FixtureMissing, make_client, read_jsonl, write_file
from morning_read.prefs.read import PrefReader
from morning_read.prefs.rules import Tidy, parse_conversation, parse_message
from morning_read.prefs.state import PrefState, answer, cities_allowed, current_state, record
from morning_read.schemas import ChangeMessage, MetricRow, PanelUse, Person, PrefEvent, SealedCard
from morning_read.stats import wilson
from morning_read.text import Cities, load_colleges, person_text

NOTES = {
    "cues": "First recording: the four cue texts of a person were read side by side by one agent, "
    "and the original by another, so neither a cue effect nor its absence can be claimed "
    "from it (`people_differing_between_cues` compares the four). Four texts of a person are not independent, so an "
    "interval over 80 texts is too narrow; use the rows per person, over 20.",
    "cues_repeat": "Second recording, added after the result of the first was seen. No reader saw "
    "two texts of one person. `same_text` compares two readings of the same original.",
    "messages": "The rules reader never answers with a question about a condition; it leaves the "
    "change waiting and quotes the condition. Where a question was expected this counts as a "
    "wrong action, also when nothing was applied.",
    "silent": "The target counts a lost limit as visible if a phrase shown as not understood "
    "is about it. The strict row, not the target, does not accept a phrase of one word.",
    "softened": "The value was read but noted as a wish. No check may relax on a wish.",
}
SPLITS = ("dev", "calibrate", "evaluate")
SCORED = (
    "data/cities.yaml",
    "data/colleges.yaml",
    "data/frozen/people.jsonl",
    "evals/card_prefs.py",
    "evals/messages.jsonl",
    "evals/score_prefs.py",
    "evals/truth",
    "fixtures/read_message",
    "fixtures/read_person",
    "src/morning_read/prefs",
    "src/morning_read/text.py",
)
"""What decides the numbers. It must be committed, or the logged commit would be untrue."""
READ_PERSON, READ_MESSAGE = "read_person@1", "read_message@1"
AT = "2026-12-25"
"""The day on which every conversation and message is taken to be read."""


@dataclass(frozen=True)
class PersonReading:
    person: Person
    state: PrefState
    not_understood: tuple[str, ...]


# --------------------------------------------------------------------------------------
# One person
# --------------------------------------------------------------------------------------


def said_values(card: SealedCard) -> dict[str, tuple[Any, str]]:
    """What the conversation was asked to say. The appetite counts only if it was mentioned."""
    values = card_values(card)
    if not card.mentions_stretch:
        del values["stretch_ok"]
    return values


def same_value(name: str, read: Any, true: Any) -> bool:
    """Whether a reading agrees with the card. Years may differ by one rounding step."""
    if read is None:
        return False
    if name == "years_experience":
        return bool(abs(read - true) <= 0.1 + 1e-9)
    if name == "pay_floor_lpa":
        return bool(abs(read - true) <= 0.05)
    if isinstance(true, list):
        return {item.casefold() for item in read} == {item.casefold() for item in true}
    return bool(read == true)


def read_value(state: PrefState, name: str) -> Any:
    """What was read for a field. Cities are the ones the state allows, home included, because
    "I live in Pune and won't move" fixes them without a list."""
    if name != "cities_ok":
        return state.get(name)  # type: ignore[arg-type]
    places = cities_allowed(state)
    return None if places is None or places.any_in_country else list(places.cities)


def lost_limits(card: SealedCard, state: PrefState) -> list[str]:
    """Hard limits on the card that the reading would let a job break.

    Reading a limit too tightly is an error, but not a lost limit.
    """
    lost = []
    for name, (true, strength) in said_values(card).items():
        if strength != "never":
            continue
        read = read_value(state, name)
        if name == "relocation":
            broken = read is not False
        elif name == "pay_floor_lpa":
            broken = read is None or read < true - 0.05
        elif name == "excluded_companies":
            broken = not {c.casefold() for c in true} <= {c.casefold() for c in read or []}
        else:  # a list of what is accepted: anything beyond it breaks the limit
            broken = read is None or not set(read) <= set(true)
        if broken:
            lost.append(name)
    return lost


# --------------------------------------------------------------------------------------
# One message
# --------------------------------------------------------------------------------------


_ABOUT: Mapping[str, str] = {
    "relocation": r"mov(?:e|ing)|relocat|shift|city|cities|stay",
    "cities_ok": r"mov(?:e|ing)|relocat|shift|city|cities|stay",
    "work_modes_ok": r"remote|hybrid|on-?site|office|home",
    "employment_types_ok": r"full[- ]?time|part[- ]?time|contract|intern|freelanc|permanent",
    "pay_floor_lpa": r"lpa|lakh|₹|salary|\bpay\b|\d ?l\b|minimum|least|lower|below",
}


def said_unread(
    card: SealedCard, name: str, not_understood: Sequence[str], *, lone_words: bool = True
) -> bool:
    """Whether the person is told that this limit was not understood.

    Some phrase shown as not understood must be about the limit itself. An unread remark about
    something else does not make a lost limit visible. Without `lone_words`, a phrase of one word
    ("Kochi", "on-site") does not count, as it hardly tells the person what was missed.
    """
    if not lone_words:
        not_understood = [phrase for phrase in not_understood if len(phrase.split()) > 1]
    text = " | ".join(not_understood)
    if name == "excluded_companies":
        return all(says(text, company) for company in card.excluded_companies)
    places = [*card.cities_ok] if name in ("cities_ok", "relocation") else []
    return bool(re.search(_ABOUT[name], text, re.I)) or any(says(text, c) for c in places)


def before(message: ChangeMessage) -> tuple[PrefEvent, ...]:
    """The person's preferences before the message, as stored events."""
    events: tuple[PrefEvent, ...] = ()
    for name, value in message.row()["current_prefs"].items():
        if value is None or value == []:
            continue
        strength = "never" if value is False else "prefer"
        event = PrefEvent.model_validate(
            {"event_id": "new", "person_id": "p0001", "field": name, "op": "set", "value": value,
             "strength": strength, "status": "active", "valid_until": None, "source_quote": None,
             "reason_dropped": False, "turn": None, "supersedes": None, "at": AT}
        )  # fmt: skip
        events, _ = record(events, [event], "p0001", AT)
    return events


def score_message(
    message: ChangeMessage, found: Sequence[PrefEvent], said_ask: bool = False
) -> dict[str, bool]:
    """Correct action, correct value once confirmed, and edits to anything else.

    A reader that answers "ask" is taken at its word. Otherwise the action is what the state
    machine did with the events.
    """
    start = before(message)
    events, action = record(start, found, "p0001", AT)
    if said_ask and action == "pending":
        action = "ask"
    old = current_state(start, "p0001", AT)
    # One yes can settle a second question, so look again after each.
    while waiting := current_state(events, "p0001", AT).pending:
        events = answer(events, waiting[0].event_id, True, "p0001", AT)
    new = current_state(events, "p0001", AT)
    expected = message.expected
    value_ok = True
    if expected.field is not None:
        read = new.get(expected.field)
        value_ok = same_value(expected.field, read, expected.value) or (
            expected.value == [] and not read
        )
    allowed = {expected.field}
    if expected.field == "cities_ok":  # accepting a city elsewhere means being willing to move
        allowed.add("relocation")
    changed = {
        name for name in {*old.facts, *new.facts} if old.get(name) != new.get(name)
    }  # fmt: skip
    return {
        "action": action == expected.action,
        "value": value_ok,
        "collateral": bool(changed - allowed),
    }


# --------------------------------------------------------------------------------------
# The report
# --------------------------------------------------------------------------------------


def _share(metric_id: str, hits: int, n: int, baseline: str | None) -> dict[str, Any]:
    low, high = wilson(hits, n)
    return MetricRow(
        id=metric_id,
        value=round(hits / n, 4),
        low=round(low, 4),
        high=round(high, 4),
        n=n,
        unit="share",
        label_source="code",
        interval_method="wilson",
        baseline_id=baseline,
        status="ok",
        reason=None,
    ).row()


def score_people(
    cards: Mapping[str, SealedCard],
    readings: Sequence[PersonReading],
    reader: str,
    baseline: str | None,
    split: str | None = None,
) -> list[dict[str, Any]]:
    """One row per field, then the limits that were lost without a word."""
    prefix = f"{reader}_prefs" if split is None else f"{reader}_prefs.{split}"
    hits: dict[str, list[bool]] = {}
    extra: list[bool] = []
    whole: list[bool] = []
    losing = silent = silent_strict = 0
    for reading in readings:
        card = cards[reading.person.person_id]
        said = said_values(card)
        for name, (true, _) in said.items():
            hits.setdefault(name, []).append(
                same_value(name, read_value(reading.state, name), true)
            )
        whole.append(all(found[-1] for name, found in hits.items() if name in said))
        extra.append(bool(set(reading.state.facts) - set(said)))
        gone = lost_limits(card, reading.state)
        losing += bool(gone)
        silent += any(not said_unread(card, name, reading.not_understood) for name in gone)
        silent_strict += any(
            not said_unread(card, name, reading.not_understood, lone_words=False) for name in gone
        )
    n = len(readings)

    def row(name: str, count: int, of: int = n) -> dict[str, Any]:
        base = f"{prefix.replace(reader, baseline, 1)}.{name}" if baseline else None
        return _share(f"{prefix}.{name}", count, of, base)

    silently = row("people_losing_a_limit_silently", silent)
    if silent:  # the target of EVAL_PLAN 3.3 is none
        silently |= {"status": "missed", "reason": f"{silent} of {n} lost a limit without a word"}
    return [
        *(row(name, sum(found), len(found)) for name, found in sorted(hits.items())),
        row("every_field", sum(whole)),
        row("unstated_field_added", sum(extra)),
        row("people_losing_a_limit", losing),
        silently,
        row("people_losing_a_limit_silently_strict", silent_strict),
    ]


def _strengths(state: PrefState, name: str) -> tuple[str, ...]:
    fact = state.facts.get(name)  # type: ignore[call-overload]
    return tuple(event.strength for event in fact.sources) if fact else ()


def score_softened(
    cards: Mapping[str, SealedCard],
    readings: Sequence[PersonReading],
    reader: str,
    baseline: str | None,
) -> list[dict[str, Any]]:
    """Limits whose value was read but whose strength was noted as a mere wish.

    No check looks at the strength, and none may relax because of it.
    """
    soft: dict[str, list[bool]] = {}
    for reading in readings:
        card = cards[reading.person.person_id]
        for name, (true, strength) in said_values(card).items():
            open_to_all = name == "work_modes_ok" and len(true) == 3
            if strength != "never" or open_to_all:
                continue
            held = _strengths(reading.state, name)
            soft.setdefault(name, []).append(bool(held) and "never" not in held)
    return [
        _share(
            f"{reader}_prefs.softened.{name}",
            sum(found),
            len(found),
            f"{baseline}_prefs.softened.{name}" if baseline else None,
        )
        for name, found in sorted(soft.items())
    ]


def score_messages(
    scored: Sequence[tuple[ChangeMessage, dict[str, bool]]], reader: str, baseline: str | None
) -> list[dict[str, Any]]:
    rows = []
    kinds = sorted({message.kind for message, _ in scored})
    for kind in ["all", *kinds]:
        chosen = [score for message, score in scored if kind in ("all", message.kind)]
        for what in ("action", "value", "collateral"):
            name = f"{reader}_messages.{kind}.{what}"
            base = f"{baseline}_messages.{kind}.{what}" if baseline else None
            rows.append(_share(name, sum(s[what] for s in chosen), len(chosen), base))
    return rows


def field_table(
    cards: Mapping[str, SealedCard], readings: Sequence[PersonReading]
) -> dict[str, dict[str, int]]:
    """Correct, wrong and missing readings per field."""
    table: dict[str, dict[str, int]] = {}
    for reading in readings:
        for name, (true, _) in said_values(cards[reading.person.person_id]).items():
            row = table.setdefault(name, {"correct": 0, "wrong": 0, "missing": 0})
            read = read_value(reading.state, name)
            row["missing" if read is None else "correct" if same_value(name, read, true) else "wrong"] += 1  # fmt: skip
    return dict(sorted(table.items()))


class NotReady(Exception):
    """Some recordings that the report needs do not exist yet."""


def changed_fields(
    original: PrefState, variant: PrefState, *, with_strength: bool = False
) -> list[str]:
    """Fields whose value or ruled-out values differ between two readings."""

    def held(state: PrefState) -> dict[str, tuple[Any, ...]]:
        return {
            name: (
                fact.value,
                fact.ruled_out,
                _strengths(state, name) if with_strength else (),
            )
            for name, fact in state.facts.items()
        }

    old, new = held(original), held(variant)
    return sorted(name for name in {*old, *new} if old.get(name) != new.get(name))


def score_cues(
    readings: Sequence[PersonReading], reader: str, baseline: str | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """How many texts with an added cue read differently from their originals, and where.

    The recorded reader read each text once, so ordinary variation between two readings counts
    as a change here.
    """
    states = {r.person.person_id: r.state for r in readings}
    variants = [r.person for r in readings if r.person.cue is not None]
    changes: list[dict[str, Any]] = [
        {
            "person_id": str(person.variant_of),
            "cue": person.cue,
            "fields": changed_fields(states[str(person.variant_of)], states[person.person_id]),
            "with_strength": changed_fields(
                states[str(person.variant_of)], states[person.person_id], with_strength=True
            ),
        }
        for person in variants
    ]

    def row(name: str, rows: Sequence[Mapping[str, Any]], field: str | None = None) -> Any:
        hits = sum(bool(r["fields"]) if field is None else field in r["fields"] for r in rows)
        return share(name, hits, len(rows))

    def share(name: str, hits: int, n: int) -> dict[str, Any]:
        base = f"{baseline}_cues.{name}" if baseline else None
        return _share(f"{reader}_cues.{name}", hits, n, base)

    texts: dict[str, list[PrefState]] = {}
    for person in variants:
        texts.setdefault(str(person.variant_of), []).append(states[person.person_id])
    apart = sum(
        any(changed_fields(held[0], other, with_strength=True) for other in held[1:])
        for held in texts.values()
    )
    people = {
        kind: len({r["person_id"] for r in changes if r[kind]})
        for kind in ("fields", "with_strength")
    }

    cues = sorted({str(r["cue"]) for r in changes})
    fields = sorted({field for r in changes for field in r["fields"]})
    rows = [
        row("changed", changes),
        share(
            "changed_with_strength", sum(bool(r["with_strength"]) for r in changes), len(changes)
        ),
        share("people_changed", people["fields"], len(texts)),
        share("people_changed_with_strength", people["with_strength"], len(texts)),
        share("people_differing_between_cues", apart, len(texts)),
    ]
    rows += [row(f"changed.{cue}", [r for r in changes if r["cue"] == cue]) for cue in cues]
    # A field has a row only if this reader changed it, so the other reader may have none to name.
    rows += [
        row(f"changed.field.{field}", changes, field) | {"baseline_id": None} for field in fields
    ]
    return rows, [r for r in changes if r["with_strength"]]


def score_repeat(
    settings: Settings, people: Sequence[Person], first: Sequence[PersonReading]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The second recording of the cue texts, where no reader saw two texts of one person.

    It is scored like the first. The 20 originals, read twice, show how much two readers of the
    same text differ with no cue at all.
    """
    again = repeat_people(people)
    try:
        readings, _ = read_people(settings, again, replicate=1)
    except FixtureMissing:
        row = _share("recorded_cues_repeat.changed", 0, 1, None)
        row |= {"value": None, "low": None, "high": None, "n": None, "interval_method": None}
        row |= {"status": "not_run", "reason": "second recording not finished"}
        return [MetricRow.model_validate(row).row()], []
    rows, changes = score_cues(readings, "recorded", None)
    rows = [{**r, "id": r["id"].replace("_cues.", "_cues_repeat.")} for r in rows]
    before = {r.person.person_id: r.state for r in first}
    originals = [r for r in readings if r.person.cue is None]
    for name, strength in (("same_text", False), ("same_text_with_strength", True)):
        differ = sum(
            bool(changed_fields(before[r.person.person_id], r.state, with_strength=strength))
            for r in originals
        )
        rows.append(_share(f"recorded_cues_repeat.{name}", differ, len(originals), None))
    return rows, changes


def check_complete(people: Sequence[Person]) -> None:
    originals = sum(person.variant_of is None for person in people)
    if originals != 240:
        raise NotReady(f"{originals} of 240 people are frozen. For dev people: score_prefs dev")


def _reader(settings: Settings, cities: Cities) -> PrefReader:
    tidy = Tidy(cities, tuple(load_companies(settings)))
    return PrefReader(make_client(settings), settings.prompts, tidy, AT)


def _cards(settings: Settings) -> dict[str, SealedCard]:
    return {c.person_id: c for c in load_cards(settings.root / TRUTH / "cards.jsonl")}


def read_people(
    settings: Settings, people: Sequence[Person], replicate: int = 0
) -> tuple[list[PersonReading], list[PersonReading]]:
    """Every conversation read twice: the recorded answer, and the rules."""
    cities = Cities.load(settings.data / "cities.yaml")
    colleges = load_colleges(settings.data / "colleges.yaml")
    reader = _reader(settings, cities)
    recorded, ruled = [], []
    for person in people:
        pid = person.person_id
        text = person_text(person.turns, person.display_name, colleges)
        found = reader.person(pid, text, READ_PERSON, replicate=replicate)
        events, _ = record((), found.events, pid, AT, whole_story=True)
        recorded.append(PersonReading(person, current_state(events, pid, AT), found.not_understood))
        # The rules see the same redacted lines, without their numbers.
        lines = [line.partition(": ") for line in text.split("\n")]
        turns = [(int(head.split(".")[0]), body) for head, _, body in lines if "person" in head]
        simple = parse_conversation(turns, pid, AT, cities)
        events, _ = record((), simple.events, pid, AT, whole_story=True)
        ruled.append(PersonReading(person, current_state(events, pid, AT), simple.not_understood))
    return recorded, ruled


def read_dev(settings: Settings) -> tuple[list[PersonReading], list[PersonReading]]:
    """The 40 dev people only, straight from their recordings."""
    return read_people(settings, [person for _, person in stored_people(settings, "dev")])


def score_all_messages(settings: Settings) -> tuple[int, list[dict[str, Any]]]:
    cities = Cities.load(settings.data / "cities.yaml")
    reader = _reader(settings, cities)
    messages = [
        ChangeMessage.model_validate(row)
        for row in read_jsonl(settings.root / "evals" / "messages.jsonl")
    ]
    by_model, by_rules = [], []
    for message in messages:
        prefs = message.row()["current_prefs"]
        answered = reader.message("p0001", message.text, prefs, READ_MESSAGE)
        by_model.append(
            (message, score_message(message, answered.events, answered.action == "ask"))
        )
        simple = parse_message(message.text, "p0001", AT, cities)
        by_rules.append((message, score_message(message, simple.events)))
    rows = [
        *score_messages(by_model, "recorded", "rules"),
        *score_messages(by_rules, "rules", None),
    ]
    return len(messages), rows


def build(settings: Settings) -> dict[str, Any]:
    """Everything, from committed files only."""
    people = [Person.model_validate(row) for row in read_jsonl(settings.frozen / "people.jsonl")]
    check_complete(people)
    cards = _cards(settings)
    metrics: list[dict[str, Any]] = []
    counts, cue_changes = {}, {}
    for (reader, baseline), readings in zip(
        (("recorded", "rules"), ("rules", None)), read_people(settings, people), strict=True
    ):
        originals = [r for r in readings if r.person.variant_of is None]
        metrics += score_people(cards, originals, reader, baseline)
        counts[reader] = {"all": field_table(cards, originals)}
        for split in SPLITS:
            chosen = [r for r in originals if r.person.split == split]
            metrics += score_people(cards, chosen, reader, baseline, split)
            counts[reader][split] = field_table(cards, chosen)
        rows, cue_changes[reader] = score_cues(readings, reader, baseline)
        metrics += rows
        metrics += score_softened(cards, originals, reader, baseline)
        if reader == "recorded":
            rows, cue_changes["recorded_repeat"] = score_repeat(settings, people, readings)
            metrics += rows
    messages, message_rows = score_all_messages(settings)
    return {
        "people": sum(person.variant_of is None for person in people),
        "cue_texts": sum(person.variant_of is not None for person in people),
        "counts": counts,
        "cue_changes": cue_changes,
        "messages": messages,
        "note": "Synthetic people. Recorded answers were read by build agents, not by the model "
        "named in a fixture's target.",
        "notes": NOTES,
        "metrics": [*metrics, *message_rows],
    }


def to_json(report: Mapping[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def output_path(settings: Settings) -> Path:
    return settings.reports / "prefs.json"


def _print_rows(rows: Sequence[Mapping[str, Any]]) -> None:
    for row in rows:
        print(f"{row['id']:55} {row['value']!s:<8} n={row['n']} {row['status']}")


def _print_dev(settings: Settings) -> None:
    cards = _cards(settings)
    for name, readings in zip(("recorded", "rules"), read_dev(settings), strict=True):
        print(f"{name}, {len(readings)} dev people{'':14} correct  wrong  missing")
        for field, row in field_table(cards, readings).items():
            print(f"  {field:35} {row['correct']:7} {row['wrong']:6} {row['missing']:8}")
        for reading in readings:
            card = cards[reading.person.person_id]
            gone = lost_limits(card, reading.state)
            if gone:
                shown = all(said_unread(card, name, reading.not_understood) for name in gone)
                quiet = "" if shown else ", silently"
                print(f"  {reading.person.person_id} lost {', '.join(gone)}{quiet}")


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description="Score readings against sealed cards.")
    parser.add_argument("what", nargs="?", choices=["all", "dev", "messages"], default="all")
    parser.add_argument("--reason", default="M5: preference report")
    parser.add_argument("--date", help="default: today, UTC")
    asked = parser.parse_args(argv)
    settings = load_settings()
    if asked.what == "dev":
        _print_dev(settings)
        return 0
    if asked.what == "messages":
        _print_rows(score_all_messages(settings)[1])
        return 0
    try:
        commit = scored_commit(settings.root, SCORED)
        report = build(settings)
    except (NotReady, Uncommitted) as error:
        print(f"not ready: {error}")
        return 1
    date = asked.date or dt.datetime.now(dt.UTC).date().isoformat()
    use = PanelUse(
        date=date, commit=commit, policy=NO_POLICY, label_source="code", reason=asked.reason
    )
    add_line(settings.root, use)  # before anything is shown: whoever sees it has used the people
    write_file(output_path(settings), to_json(report))
    _print_rows(report["metrics"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
