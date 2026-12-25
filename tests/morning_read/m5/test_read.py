"""Recorded readings become events, in replay mode, with the same rules about quotes."""

import ast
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
    make_client,
    read_jsonl,
)
from morning_read.packs import to_stored
from morning_read.prefs.read import PrefReader, message_refs, person_refs, prefs_text
from morning_read.prefs.rules import Tidy
from morning_read.schemas import PanelUse, ReadMessageAnswer, ReadPersonAnswer
from morning_read.text import Cities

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
    stored = to_stored(task, model.model_validate(answer), text)
    settings = Settings(tmp_path)
    FixtureStore(settings.fixtures).add([
        Fixture(
            key=fixture_key(task, f"{task}@1", refs), task=task, prompt_version=f"{task}@1",  # type: ignore[arg-type]
            schema_version=1, model_role=TASKS[task].role, replicate=0, input_refs=refs,
            target_model=None, recorded_by="claude-code-subagent", recorded_at="2026-12-25",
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
