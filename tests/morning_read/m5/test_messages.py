"""The 40 test messages and the 5 demo messages."""

import json
from collections import Counter

import pytest

from evals import freeze_people, people_items
from evals.make_people import load_companies
from evals.score_prefs import before
from morning_read.config import SEED, load_settings
from morning_read.model_client import hash_text, read_jsonl
from morning_read.prefs.state import current_state
from morning_read.schemas import ChangeMessage

SETTINGS = load_settings()
ROWS = people_items.message_briefs(SEED, load_companies(SETTINGS))
MESSAGES = SETTINGS.root / "evals" / "messages.jsonl"
DEMO = SETTINGS.root / "data" / "demo_messages.jsonl"


def as_message(row: dict[str, object]) -> ChangeMessage:
    kept = ("message_id", "kind", "current_prefs", "expected", "synthetic")
    return ChangeMessage.model_validate({**{k: row[k] for k in kept}, "text": "invented"})


def test_ten_of_each_kind_and_five_for_the_demo() -> None:
    test = [row for row in ROWS if row["message_id"].startswith("m")]
    assert set(Counter(row["kind"] for row in test).values()) == {10} and len(test) == 40
    demo = [row for row in ROWS if row["message_id"].startswith("d")]
    assert len(demo) == 5
    assert demo[0]["say"] == "My father is unwell, so I'm back in Jaipur for now."
    action = {"clear_change": "apply", "possible_change": "pending", "not_a_change": "none",
              "scoped_or_conflicting": "ask"}  # fmt: skip
    assert all(row["expected"]["action"] == action[row["kind"]] for row in ROWS)


def test_every_expected_change_really_changes_something() -> None:
    for row in ROWS:
        message = as_message(row)
        state = current_state(before(message), "p0001", "2026-12-25")
        field = message.expected.field
        if field is None:
            assert message.expected.value is None
        else:
            assert (state.get(field) or []) != message.expected.value, row["message_id"]


def test_the_committed_briefs_come_from_the_seed() -> None:
    assert read_jsonl(SETTINGS.root / people_items.BRIEFS) == ROWS


def test_the_first_demo_message_is_not_sent_to_a_writer() -> None:
    items = people_items.message_items(SETTINGS)
    assert len(items) == 44 and "d01" not in {row["message_id"] for row, _ in items}
    for row, item in items:
        brief = json.loads(item.blocks["message_brief"])
        assert set(brief) == {"situation", "say", "voice"}  # the expected action is not given away
        assert item.input_refs == {"message_brief": hash_text(item.blocks["message_brief"])}
        assert row["message_id"] not in item.blocks["message_brief"]


def test_the_message_files_match_the_recordings() -> None:
    if not MESSAGES.exists():
        pytest.skip("evals/messages.jsonl does not exist yet: messages not recorded")
    test, demo = freeze_people.stored_messages(SETTINGS)
    assert read_jsonl(MESSAGES) == [m.row() for m in test] and len(test) == 40
    assert read_jsonl(DEMO) == [m.row() for m in demo] and len(demo) == 5
    assert demo[0].text == people_items.FIRST_DEMO
