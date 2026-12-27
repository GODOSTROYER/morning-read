"""Recorded readings become events, in replay mode, with the same rules about quotes."""

import ast
import json
from pathlib import Path

import pytest

from evals import score_prefs
from evals.make_people import load_companies
from evals.panel_use import NO_POLICY, PANEL_USE
from morning_read.config import Settings, load_settings
from morning_read.model_client import (
    TASKS,
    Fixture,
    FixtureMissing,
    FixtureStore,
    fixture_key,
    hash_text,
    make_client,
    read_jsonl,
)
from morning_read.packs import AnswerRejected, to_stored
from morning_read.prefs.read import PrefReader, message_refs, person_refs, prefs_text
from morning_read.prefs.rules import Tidy
from morning_read.schemas import PanelUse, Person, ReadMessageAnswer, ReadPersonAnswer
from morning_read.text import Cities, find_quote, load_colleges, person_text, person_turn

SETTINGS = load_settings()
CITIES = Cities.load(SETTINGS.data / "cities.yaml")
TALK = (
    "1. agent: Hi [name]. So you want remote work?\n"
    "2. person: Yes. My mother is ill, so only remote. I live in Bangalore and know Python.\n"
    "3. agent: Anything to avoid?\n"
    "4. person: Not paytm, please. And a dog-friendly office."
)
PREFS = {"home_city": "Bengaluru", "relocation": False}


def wish(field: str, value: object, quote: str, turn: int | None = None) -> dict[str, object]:
    row = {"field": field, "op": "set", "value": value, "strength": "prefer", "quote": quote}
    return row if turn is None else {**row, "turn": turn}


def reader(
    tmp_path: Path, task: str, refs: dict[str, str], answer: object, text: str
) -> PrefReader:
    """A reader whose one recorded answer is invented for the test."""
    model = {"read_person": ReadPersonAnswer, "read_message": ReadMessageAnswer}[task]
    answer = model.model_validate(answer).row()
    # Stored as it stands: replay must cope with a quote that import would refuse today.
    for event in answer["events"]:
        ref = find_quote(text, event.pop("quote"))
        assert ref is not None
        event["quote_ref"] = ref.row()
    stored = TASKS[task].stored_model.model_validate(answer)
    settings = Settings(tmp_path)
    FixtureStore(settings.fixtures).add([
        Fixture(
            key=fixture_key(task, f"{task}@1", refs), task=task, prompt_version=f"{task}@1",  # type: ignore[arg-type]
            schema_version=1, model_role=TASKS[task].role, replicate=0, input_refs=refs,
            target_model=TASKS[task].target_model, recorded_by="claude-code-subagent", recorded_at="2026-12-25",
            pack_id=None, response=stored.row(), usage=None,
        )
    ])  # fmt: skip
    tidy = Tidy(CITIES, tuple(load_companies(SETTINGS)))
    return PrefReader(make_client(settings), SETTINGS.prompts, tidy, "2026-12-25")


def test_a_conversation_becomes_events(tmp_path: Path) -> None:
    answer = {
        "task": "read_person",
        "events": [
            wish("work_modes_ok", ["remote"], "My mother is ill, so only remote", 2),
            wish("home_city", "Bangalore", "I live in Bangalore", 4),
            wish("skills", ["Python"], "know Python", 2),
            wish("excluded_companies", ["paytm"], "Not paytm, please", 4),
            wish("relocation", True, "remote work?", 1),
        ],
        "not_understood": ["a dog-friendly office", "mother is ill"],
    }
    found = reader(tmp_path, "read_person", person_refs(TALK), answer, TALK).person(
        "p0001", TALK, "read_person@1"
    )
    modes, home, skills, company, agent = found.events
    assert (modes.source_quote, modes.reason_dropped) == ("only remote", True)
    assert (home.value, home.source_quote, home.turn) == ("Bengaluru", "live in Bangalore", 2)
    assert skills.value == ["python"] and company.value == ["Paytm"]
    assert agent.source_quote is None  # the agent's words are never the person's source
    assert found.not_understood == ("a dog-friendly office",) and found.reason_dropped
    assert {event.status for event in found.events} == {"active"}


@pytest.mark.parametrize(
    ("action", "status"), [("apply", "active"), ("pending", "pending"), ("ask", "pending")]
)
def test_a_message_waits_unless_it_is_clear(tmp_path: Path, action: str, status: str) -> None:
    text = "My father is unwell, so I'm back in Jaipur for now."
    answer = {
        "task": "read_message", "action": action, "question": None, "not_understood": [],
        "events": [wish("home_city", "Jaipur", "My father is unwell, so I'm back in Jaipur for now")],
    }  # fmt: skip
    refs = message_refs(text, prefs_text(PREFS))
    found = reader(tmp_path, "read_message", refs, answer, text).message(
        "p0001", text, PREFS, "read_message@1"
    )
    (event,) = found.events
    assert (event.status, event.source_quote) == (status, "back in Jaipur for now")
    assert event.reason_dropped and found.action == action


def test_nothing_recorded_is_an_error(tmp_path: Path) -> None:
    tidy = Tidy(CITIES, ())
    client = make_client(Settings(tmp_path))
    with pytest.raises(FixtureMissing):
        PrefReader(client, SETTINGS.prompts, tidy, "2026-12-25").person(
            "p0001", TALK, "read_person@1"
        )


def test_modules_import_only_what_the_table_allows() -> None:
    """ARCHITECTURE section 2. `private` is a helper of `rules`."""
    allowed = {
        "state": {"schemas"},
        "private": {"text"},
        "rules": {"schemas", "text", "prefs.private"},
        "read": {"model_client"},
    }
    for name, may in allowed.items():
        path = SETTINGS.root / "src/morning_read/prefs" / f"{name}.py"
        used = {
            node.module.removeprefix("morning_read.")
            for node in ast.walk(ast.parse(path.read_text("utf-8")))
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("morning_read")
            and node.module
        }  # fmt: skip
        assert used <= may, name


# --- the report ---


def test_the_preference_report_is_written_against_sealed_cards() -> None:
    path = score_prefs.output_path(SETTINGS)
    report = score_prefs.build(SETTINGS)
    assert path.read_text("utf-8") == score_prefs.to_json(report)
    assert (report["people"], report["cue_texts"], report["messages"]) == (240, 80, 40)
    uses = [PanelUse.model_validate(row) for row in read_jsonl(SETTINGS.root / PANEL_USE)]
    assert any(use.policy == NO_POLICY and use.label_source == "code" for use in uses)
    ids = {row["id"] for row in report["metrics"]}
    for reader_name in ("recorded", "rules"):
        for name in ("home_city", "pay_floor_lpa", "people_losing_a_limit_silently"):
            assert f"{reader_name}_prefs.{name}" in ids
            for split in score_prefs.SPLITS:
                assert f"{reader_name}_prefs.{split}.{name}" in ids
        assert f"{reader_name}_cues.changed" in ids
        for kind in ("all", "clear_change", "not_a_change"):
            assert f"{reader_name}_messages.{kind}.action" in ids


def test_every_baseline_in_the_preference_report_is_a_row_of_it() -> None:
    rows = json.loads(score_prefs.output_path(SETTINGS).read_text("utf-8"))["metrics"]
    ids = {row["id"] for row in rows}
    named = {row["id"]: row["baseline_id"] for row in rows if row["baseline_id"] is not None}
    assert named and {name: base for name, base in named.items() if base not in ids} == {}


# --- a preference rests on the person's own words ---

ASKED = (
    "1. agent: Would you take onsite in Pune?\n2. person: No. Remote only.\n"
    "3. agent: Remote only, noted.\n4. person: Pune is home."
)


def stored_quote(quote: str, turn: int) -> tuple[int, int]:
    answer = ReadPersonAnswer.model_validate(
        {
            "task": "read_person",
            "events": [
                {"field": "home_city", "op": "set", "value": "Pune", "strength": "prefer",
                 "quote": quote, "turn": turn}
            ],
            "not_understood": [],
        }
    )  # fmt: skip
    stored = to_stored("read_person", answer, ASKED).row()
    ref = stored["events"][0]["quote_ref"]
    return ref["start"], ref["end"]


@pytest.mark.parametrize(
    ("quote", "turn"),
    [
        ("onsite in Pune", 1),  # the agent's words
        ("onsite in Pune", 2),  # not in that turn
        ("Remote only", 3),  # the agent repeats the person
        ("Remote only", 99),  # no such turn
        ("Remote only. 3. agent: Remote only", 2),  # runs into the next turn
        ("person: No", 2),  # the label is not speech
    ],
)
def test_a_quote_must_stand_in_the_persons_named_turn(quote: str, turn: int) -> None:
    with pytest.raises(AnswerRejected):
        stored_quote(quote, turn)


def test_a_repeated_quote_points_at_the_named_turn() -> None:
    for quote, turn in (("Remote only", 2), ("Pune", 4)):
        start, end = stored_quote(quote, turn)
        assert ASKED[start:end] == quote
        assert ASKED.count("\n", 0, start) == turn - 1


def test_every_recorded_quote_is_the_persons_own() -> None:
    colleges = load_colleges(SETTINGS.data / "colleges.yaml")
    texts = {}
    for row in read_jsonl(SETTINGS.frozen / "people.jsonl"):
        person = Person.model_validate(row)
        text = person_text(person.turns, person.display_name, colleges)
        texts[hash_text(text)] = text
    quotes, wrong = 0, []
    for path in sorted((SETTINGS.fixtures / "read_person").glob("*.jsonl")):
        for fixture in read_jsonl(path):
            text = texts[fixture["input_refs"]["person_text"]]
            for event in fixture["response"]["events"]:
                quotes += 1
                said = person_turn(text, event["turn"])
                ref = event["quote_ref"]
                if said is None or not said[0] <= ref["start"] < ref["end"] <= said[1]:
                    wrong.append(fixture["key"])
    assert quotes > 3000 and wrong == []
    messages = {hash_text(row["text"]): row["text"] for name in
                (SETTINGS.root / "evals/messages.jsonl", SETTINGS.data / "demo_messages.jsonl")
                for row in read_jsonl(name)}  # fmt: skip
    for path in sorted((SETTINGS.fixtures / "read_message").glob("*.jsonl")):
        for fixture in read_jsonl(path):
            text = messages[fixture["input_refs"]["message_text"]]
            for event in fixture["response"]["events"]:  # a message is the person's words only
                ref = event["quote_ref"]
                assert hash_text(text[ref["start"] : ref["end"]]) == ref["span_hash"]


# --- found by the second audit ---


@pytest.mark.parametrize("asked", [True, False])
def test_a_reason_outside_the_quote_is_still_reported(tmp_path: Path, asked: bool) -> None:
    """The reader quoted only the wish. The message also held a reason, and the person is told."""
    text = "My father is unwell, so I'm back in Jaipur." if asked else "I'm back in Jaipur."
    answer = {
        "task": "read_message", "action": "pending", "question": None, "not_understood": [],
        "events": [wish("home_city", "Jaipur", "I'm back in Jaipur")],
    }  # fmt: skip
    found = reader(tmp_path, "read_message", message_refs(text, prefs_text(PREFS)), answer, text)
    read = found.message("p0001", text, PREFS, "read_message@1")
    assert read.reason_dropped is asked
    assert "father" not in repr(read) and "unwell" not in repr(read)


def test_the_recorded_message_about_an_ill_father_says_a_reason_was_left_out() -> None:
    prefs = PrefReader(make_client(SETTINGS), SETTINGS.prompts, Tidy(CITIES, ()), "2026-12-25")
    rows = [r for r in read_jsonl(SETTINGS.data / "demo_messages.jsonl") if "father" in r["text"]]
    assert rows
    for row in rows:
        read = prefs.message("p0001", row["text"], row["current_prefs"], "read_message@1")
        assert read.reason_dropped and "father" not in repr(read)
