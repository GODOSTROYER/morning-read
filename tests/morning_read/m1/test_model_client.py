"""Fixture keys, replay, the prompt lock, modes, and live mode without any network."""

import dataclasses
import json
import sys
import types
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from morning_read import model_client as mc
from morning_read import packs
from morning_read.config import Settings, load_settings
from morning_read.schemas import (
    RECORDED_FAMILY,
    Fixture,
    JudgeGrade,
    JudgeGradeStored,
    ReadPostingAnswer,
)

REPO = Path(__file__).resolve().parents[3]
PERSON, POSTING = "I want hybrid work in Bengaluru.", "A hybrid role in Bengaluru."
POLICY = "Grade as a careful friend would."
BLOCKS = {"person_text": PERSON, "posting_text": POSTING, "fit_policy": POLICY}
REFS = {
    "person": mc.hash_text(PERSON),
    "posting": mc.hash_text(POSTING),
    "fit_policy": mc.hash_text(POLICY),
}


def never() -> str:
    raise AssertionError("replay must not render the prompt")


def fixture(replicate: int = 0, why: str = "The city suits.", **changes: Any) -> Fixture:
    key = mc.fixture_key("judge_fit", "judge_fit@1", REFS, replicate)
    row: dict[str, Any] = {
        "key": key,
        "task": "judge_fit",
        "prompt_version": "judge_fit@1",
        "schema_version": 1,
        "model_role": "judge",
        "replicate": replicate,
        "input_refs": dict(REFS),
        "target_model": "claude-opus-5-6",
        "recorded_by": "claude-code-subagent",
        "recorded_at": "2026-12-26",
        "pack_id": "judge-0001",
        "response": {"grade": 2, "cannot_tell": False, "why": why, "quote_ref": None},
        "usage": None,
    }
    row["response"]["quote_ref"] = {
        "start": 2,
        "end": 8,
        "span_hash": mc.hash_text("hybrid"),
        "multiple": False,
    }
    return Fixture.model_validate({**row, **changes})


def settings(root: Path, **env: str) -> Settings:
    return load_settings({"MR_ROOT": str(root), **env})


# --- keys -----------------------------------------------------------------------------


def test_key_is_the_documented_hash() -> None:
    import hashlib

    text = json.dumps(
        {
            "task": "judge_fit",
            "prompt_version": "judge_fit@1",
            "schema_version": 1,
            "model_role": "judge",
            "input_refs": REFS,
            "replicate": 0,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert mc.fixture_key("judge_fit", "judge_fit@1", REFS) == expected


_opened: list[str] = []
_watching = False


def _watch(event: str, args: tuple[Any, ...]) -> None:
    if _watching and event == "open":
        _opened.append(str(args[0]))


sys.addaudithook(_watch)  # a hook cannot be removed, so it listens only while asked to


def test_same_key_and_answer_with_and_without_raw_text_on_disk(tmp_path: Path) -> None:
    global _watching
    config = settings(tmp_path)
    raw = [tmp_path / "data" / "raw" / "x.json", tmp_path / "work" / "packs" / "judge-0001.json"]
    for path in raw:
        path.parent.mkdir(parents=True)
        path.write_text(POSTING)
    mc.FixtureStore(config.fixtures).add([fixture()])

    def ask() -> mc.ModelResult:
        client = mc.make_client(settings(tmp_path))
        return client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, never)

    _opened.clear()
    _watching = True
    try:
        with_text = ask()
    finally:
        _watching = False
    ours = [name for name in _opened if name.startswith(str(tmp_path))]
    assert ours == [str(config.fixtures / "judge_fit" / f"{fixture().key[0]}.jsonl")]

    for path in raw:
        path.unlink()
    without_text = ask()
    assert with_text.key == without_text.key == fixture().key
    assert with_text == without_text


@given(st.dictionaries(st.text(min_size=1), st.integers() | st.text(), max_size=5))
def test_canonical_json_ignores_key_order(value: dict[str, Any]) -> None:
    backwards = dict(reversed(value.items()))
    assert mc.canonical_json(value) == mc.canonical_json(backwards)
    assert json.loads(mc.canonical_json(value)) == value


def test_canonical_json_is_compact_utf8() -> None:
    assert mc.canonical_json({"b": 1, "a": "é"}) == '{"a":"é","b":1}'


def test_a_key_cannot_be_built_from_raw_text() -> None:
    with pytest.raises(ValueError, match="hash"):
        mc.fixture_key("judge_fit", "judge_fit@1", {"posting": POSTING})


def test_every_part_changes_the_key() -> None:
    base = mc.fixture_key("read_posting", "read_posting@1", REFS)
    others = {
        mc.fixture_key("reference_read", "read_posting@1", REFS),
        mc.fixture_key("read_posting", "read_posting@2", REFS),
        mc.fixture_key("read_posting", "read_posting@1", {"posting": REFS["posting"]}),
        mc.fixture_key("read_posting", "read_posting@1", REFS, 1),
    }
    assert len(others | {base}) == 5


# --- replay ---------------------------------------------------------------------------


def test_missing_fixture_names_the_task_and_key(tmp_path: Path) -> None:
    client = mc.make_client(settings(tmp_path))
    with pytest.raises(mc.FixtureMissing) as caught:
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, never)
    assert caught.value.task == "judge_fit"
    assert caught.value.key == mc.fixture_key("judge_fit", "judge_fit@1", REFS)
    assert caught.value.key in str(caught.value) and "judge_fit" in str(caught.value)


def test_two_replicates_have_two_keys_and_both_replay(tmp_path: Path) -> None:
    config = settings(tmp_path)
    mc.FixtureStore(config.fixtures).add([fixture(0, "First."), fixture(1, "Second.")])
    client = mc.make_client(config)
    results = [
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, never, replicate)
        for replicate in (0, 1)
    ]
    assert results[0].key != results[1].key
    assert [r.response.model_dump()["why"] for r in results] == ["First.", "Second."]
    assert isinstance(results[0].response, JudgeGradeStored)


def test_duplicate_key_with_another_response_is_rejected(tmp_path: Path) -> None:
    store = mc.FixtureStore(tmp_path)
    store.add([fixture()])
    before = {path: path.read_bytes() for path in tmp_path.rglob("*.jsonl")}
    store.add([fixture()])  # the same answer again is harmless
    with pytest.raises(mc.DuplicateKey, match=fixture().key):
        store.add([fixture(why="Another answer.")])
    with pytest.raises(mc.DuplicateKey):
        mc.FixtureStore(tmp_path / "new").add([fixture(), fixture(why="Another answer.")])
    assert {path: path.read_bytes() for path in tmp_path.rglob("*.jsonl")} == before


def test_a_fixture_whose_key_does_not_match_its_inputs_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="key"):
        mc.FixtureStore(tmp_path).add([fixture(replicate=0).model_copy(update={"replicate": 1})])


def damaged(tmp_path: Path, *rows: dict[str, Any]) -> mc.FixtureStore:
    path = tmp_path / "judge_fit" / f"{fixture().key[0]}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(mc.canonical_json(row) + "\n" for row in rows))
    return mc.FixtureStore(tmp_path)


def test_a_committed_file_with_one_key_twice_is_refused(tmp_path: Path) -> None:
    store = damaged(tmp_path, fixture().row(), fixture(why="Another answer.").row())
    with pytest.raises(mc.DuplicateKey, match=fixture().key):
        store.get("judge_fit", fixture().key)


def test_a_committed_row_edited_by_hand_is_refused(tmp_path: Path) -> None:
    store = damaged(tmp_path, {**fixture().row(), "prompt_version": "judge_fit@2"})
    with pytest.raises(ValueError, match="does not match its inputs"):
        store.get("judge_fit", fixture().key)


def test_old_answers_stay_readable_after_the_schema_version_moves_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = fixture()
    mc.FixtureStore(tmp_path).add([old])
    newer = dataclasses.replace(mc.TASKS["judge_fit"], schema_version=2)
    monkeypatch.setitem(mc.TASKS, "judge_fit", newer)  # type: ignore[arg-type]
    store = mc.FixtureStore(tmp_path)
    assert store.rows("judge_fit") == [old]
    now = mc.fixture_key("judge_fit", "judge_fit@1", REFS)
    assert now != old.key and store.find("judge_fit", now) is None
    store.add([fixture(key=now, schema_version=2, why="The new form.")])
    assert len(mc.FixtureStore(tmp_path).rows("judge_fit")) == 2


@pytest.mark.parametrize("change", [{"schema_version": 2}, {"model_role": "adjudicator"}])
def test_a_row_with_another_version_or_role_is_refused(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    store = damaged(tmp_path, {**fixture().row(), **change})
    with pytest.raises(ValueError, match="does not match its inputs"):
        store.get("judge_fit", fixture().key)


@pytest.mark.parametrize(
    "change",
    [
        {"usage": {"input_tokens": 1, "output_tokens": 1}},
        {"target_model": "claude-haiku-5-5"},
        {"target_model": None},
    ],
)
def test_a_subagents_answer_claims_no_usage_and_no_other_model(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"usage is null|not the model|needs its target_model"):
        fixture(**change)


def test_a_writers_answer_names_no_model() -> None:
    row = {**fixture().row(), "task": "write_person", "model_role": "writer"}
    with pytest.raises(ValueError, match="not the model"):
        Fixture.model_validate(row)
    Fixture.model_validate({**row, "target_model": None})


def test_the_recorded_model_families_are_those_of_the_registry() -> None:
    assert RECORDED_FAMILY.keys() == mc.TASKS.keys()
    for task, spec in mc.TASKS.items():
        family = RECORDED_FAMILY[task]  # type: ignore[index]
        assert (spec.target_model or "").startswith(f"claude-{family}-" if family else "")
        assert (family is None) == (spec.target_model is None)


def test_a_committed_row_in_the_wrong_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "judge_fit" / ("0.jsonl" if fixture().key[0] != "0" else "1.jsonl")
    path.parent.mkdir(parents=True)
    path.write_text(mc.canonical_json(fixture().row()) + "\n")
    with pytest.raises(ValueError, match="wrong file"):
        mc.FixtureStore(tmp_path).rows("judge_fit")


def test_every_committed_fixture_loads_and_answers_in_its_stored_shape() -> None:
    store = mc.FixtureStore(REPO / "fixtures")
    folders = {path.name for path in (REPO / "fixtures").glob("*") if path.is_dir()}
    assert folders <= set(mc.TASKS)
    for task, spec in mc.TASKS.items():
        for row in store.rows(task):
            spec.stored_model.model_validate(row.response)


def test_two_replays_of_a_task_are_byte_identical(tmp_path: Path) -> None:
    config = settings(tmp_path)
    mc.FixtureStore(config.fixtures).add([fixture(1), fixture(0)])

    def replay() -> bytes:
        client = mc.make_client(settings(tmp_path))
        rows = [
            client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, never, n).response
            for n in (0, 1)
        ]
        return "\n".join(mc.canonical_json(row.model_dump(mode="json")) for row in rows).encode()

    assert replay() == replay()


def test_fixture_files_are_sorted_and_split_by_first_digit(tmp_path: Path) -> None:
    rows = [fixture(replicate) for replicate in range(12)]
    mc.FixtureStore(tmp_path / "a").add(rows)
    mc.FixtureStore(tmp_path / "b").add(rows[::-1])
    files = sorted((tmp_path / "a" / "judge_fit").iterdir())
    for path in files:
        keys = [json.loads(line)["key"] for line in path.read_text().splitlines()]
        assert keys == sorted(keys)
        assert {key[0] for key in keys} == {path.stem}
        assert path.read_bytes() == (tmp_path / "b" / "judge_fit" / path.name).read_bytes()
    assert sum(len(path.read_text().splitlines()) for path in files) == 12


def test_the_wrong_answer_schema_is_refused(tmp_path: Path) -> None:
    client = mc.make_client(settings(tmp_path))
    with pytest.raises(ValueError, match="JudgeGrade"):
        client.complete("judge_fit", "judge_fit@1", REFS, ReadPostingAnswer, never)


# --- prompt lock ----------------------------------------------------------------------


def write_prompt(prompts: Path, version: str, text: str) -> None:
    prompts.mkdir(parents=True, exist_ok=True)
    (prompts / f"{version}.md").write_text(text)


def test_changing_a_template_without_a_new_version_fails(tmp_path: Path) -> None:
    write_prompt(tmp_path, "judge_fit@1", "Read, then grade.")
    mc.lock_prompt(tmp_path, "judge_fit@1")
    assert mc.prompt_problems(tmp_path) == []
    assert mc.load_prompt(tmp_path, "judge_fit@1") == "Read, then grade."

    write_prompt(tmp_path, "judge_fit@1", "Read, then grade strictly.")
    assert mc.prompt_problems(tmp_path) == ["judge_fit@1: template changed; add a new version"]
    with pytest.raises(mc.PromptChanged):
        mc.load_prompt(tmp_path, "judge_fit@1")
    locked = (tmp_path / "LOCK.json").read_bytes()
    with pytest.raises(mc.PromptChanged):
        mc.lock_prompt(tmp_path, "judge_fit@1")
    assert (tmp_path / "LOCK.json").read_bytes() == locked

    write_prompt(tmp_path, "judge_fit@1", "Read, then grade.")
    write_prompt(tmp_path, "judge_fit@2", "Read, then grade strictly.")
    assert mc.prompt_problems(tmp_path) == ["judge_fit@2: not in LOCK.json"]
    mc.lock_prompt(tmp_path, "judge_fit@2")
    assert mc.prompt_problems(tmp_path) == []


def test_a_locked_template_may_not_disappear_and_a_version_needs_a_known_task(
    tmp_path: Path,
) -> None:
    write_prompt(tmp_path, "judge_fit@1", "x")
    mc.lock_prompt(tmp_path, "judge_fit@1")
    (tmp_path / "judge_fit@1.md").unlink()
    assert mc.prompt_problems(tmp_path) == ["judge_fit@1: template is missing"]
    write_prompt(tmp_path, "guess@1", "x")
    with pytest.raises(ValueError, match="guess"):
        mc.lock_prompt(tmp_path, "guess@1")


def test_the_committed_prompts_match_their_lock() -> None:
    assert (REPO / "prompts" / "LOCK.json").is_file()
    assert mc.prompt_problems(REPO / "prompts") == []


# --- modes ----------------------------------------------------------------------------


def test_replay_is_the_default_and_other_words_are_refused(tmp_path: Path) -> None:
    assert load_settings({}).mode == "replay"
    assert load_settings({}).root == REPO
    with pytest.raises(ValueError, match="MR_MODEL_MODE"):
        settings(tmp_path, MR_MODEL_MODE="auto")


def test_record_mode_has_no_client(tmp_path: Path) -> None:
    with pytest.raises(mc.ModeError, match="mr packs"):
        mc.make_client(settings(tmp_path, MR_MODEL_MODE="record"))


def test_live_mode_needs_a_key(tmp_path: Path) -> None:
    with pytest.raises(mc.ModeError, match="ANTHROPIC_API_KEY"):
        live(tmp_path, key=False)


# --- live mode, against a stand-in for the SDK -----------------------------------------


class FakeSdk:
    """Answers like the SDK, which parses the text before anyone can see the stop reason."""

    def __init__(self, text: str | None, stop_reason: str = "end_turn") -> None:
        self.calls: list[dict[str, Any]] = []
        self.text, self.stop_reason = text, stop_reason
        self.body_is_json = True

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        module = types.ModuleType("anthropic")

        def http_client(event_hooks: dict[str, list[Any]]) -> Any:
            return types.SimpleNamespace(event_hooks=event_hooks)

        def client(http_client: Any) -> Any:
            def parse(**request: Any) -> Any:
                self.calls.append(request)
                usage = {"input_tokens": 900, "output_tokens": 60}
                body = json.dumps({"stop_reason": self.stop_reason, "usage": usage})
                text = body if self.body_is_json else "<html>"
                reply = types.SimpleNamespace(read=lambda: b"", json=lambda: json.loads(text))
                for hook in http_client.event_hooks["response"]:
                    hook(reply)
                parsed = None
                if self.text is not None:
                    parsed = request["output_format"].model_validate_json(self.text)
                return types.SimpleNamespace(
                    stop_reason=self.stop_reason,
                    parsed_output=parsed,
                    usage=types.SimpleNamespace(**usage),
                )

            return types.SimpleNamespace(messages=types.SimpleNamespace(parse=parse))

        module.Anthropic = client  # type: ignore[attr-defined]
        module.DefaultHttpxClient = http_client  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "anthropic", module)


GOOD = JudgeGrade(
    grade=2, cannot_tell=False, quote="A hybrid role", why="It suits."
).model_dump_json()


def live(
    root: Path,
    key: bool = True,
    hashes: Mapping[str, str] = REFS,
    blocks: Mapping[str, str] = BLOCKS,
) -> mc.ModelClient:
    write_prompt(root / "prompts", "judge_fit@1", "Grade.")
    mc.lock_prompt(root / "prompts", "judge_fit@1")
    write_prompt(root / "prompts", "write_person@1", "Write.")
    mc.lock_prompt(root / "prompts", "write_person@1")
    env = {"MR_MODEL_MODE": "live"} | ({"ANTHROPIC_API_KEY": "not-a-real-key"} if key else {})

    return mc.make_client(
        settings(root, **env),
        load_inputs=lambda task, refs: mc.LiveInputs(
            blocks=blocks, hashes=hashes, quote_text=POSTING
        ),
        to_stored=packs.to_stored,
        today="2026-12-26",
    )


def test_live_request_follows_the_rules_and_writes_only_to_work_live(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk(GOOD)
    sdk.install(monkeypatch)
    config = settings(tmp_path)
    mc.FixtureStore(config.fixtures).add([fixture(why="Committed answer.")])
    committed = {path: path.read_bytes() for path in config.fixtures.rglob("*.jsonl")}

    client = live(tmp_path)
    result = client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")

    [request] = sdk.calls
    assert request["model"] == "claude-opus-5-6"
    assert request["output_config"] == {"effort": "medium"}
    assert request["output_format"] is JudgeGrade
    assert request["messages"] == [{"role": "user", "content": "PROMPT"}]
    assert set(request) == {"model", "max_tokens", "messages", "output_config", "output_format"}
    assert result.fixture.recorded_by == "anthropic-api"
    assert result.fixture.usage is not None and result.fixture.usage.input_tokens == 900
    assert {path: path.read_bytes() for path in config.fixtures.rglob("*.jsonl")} == committed
    assert [path.parent.parent for path in config.live.rglob("*.jsonl")] == [config.live]


@pytest.mark.parametrize(
    ("text", "stop", "reason"),
    [
        ("I can't help with that.", "refusal", "refusal"),
        (None, "refusal", "refusal"),
        (GOOD[:12], "max_tokens", "max_tokens"),
        (GOOD, "max_tokens", "max_tokens"),
        (GOOD[:12], "schema_enforcement_failed", "schema_enforcement_failed"),
        (GOOD[:12], "end_turn", "invalid_answer"),
        (None, "end_turn", "empty_answer"),
    ],
)
def test_an_unusable_reply_is_recorded_once_under_its_real_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str | None, stop: str, reason: str
) -> None:
    sdk = FakeSdk(text, stop)
    sdk.install(monkeypatch)
    client = live(tmp_path)
    with pytest.raises(mc.LiveFailure, match=reason):
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    assert len(sdk.calls) == 1
    assert failures(tmp_path) == [(fixture().key, reason)]


@pytest.mark.parametrize(
    ("text", "stop"),
    [
        (GOOD[:12], "max_tokens"),
        (GOOD, "max_tokens"),
        (None, "end_turn"),
        (GOOD.replace("A hybrid role", "not in the text"), "end_turn"),
    ],
)
def test_a_failed_call_keeps_what_it_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str | None, stop: str
) -> None:
    FakeSdk(text, stop).install(monkeypatch)
    with pytest.raises(mc.LiveFailure):
        live(tmp_path).complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    [row] = mc.read_jsonl(settings(tmp_path).live / "failures.jsonl")
    assert row["usage"] == {"input_tokens": 900, "output_tokens": 60}
    assert (row["target_model"], row["effort"]) == ("claude-opus-5-6", "medium")


@pytest.mark.parametrize("change", [{"target_model": "claude-opus-6"}, {"effort": "high"}, {}])
def test_a_stored_answer_is_reused_only_for_the_same_model_and_effort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: dict[str, str]
) -> None:
    sdk = FakeSdk(GOOD)
    sdk.install(monkeypatch)

    def ask() -> mc.ModelResult:
        client = live(tmp_path)
        return client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")

    first = ask()
    monkeypatch.setitem(
        mc.TASKS,  # type: ignore[arg-type]
        "judge_fit",
        dataclasses.replace(mc.TASKS["judge_fit"], **change),  # type: ignore[arg-type]
    )
    sdk.text = GOOD.replace("It suits.", "Another answer.")
    second = ask()
    assert second.key == first.key
    assert len(sdk.calls) == (2 if change else 1)
    assert (second.response != first.response) is bool(change)
    assert ask().response == second.response  # the newer answer is the stored one now
    assert len(sdk.calls) == (2 if change else 1)
    kept = mc.read_jsonl(settings(tmp_path).live / "replaced.jsonl")
    assert kept == ([first.fixture.row()] if change else [])


def test_live_mode_refuses_a_request_whose_policy_is_not_in_its_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise the old answer would come back after the policy changed."""
    sdk = FakeSdk(GOOD)
    sdk.install(monkeypatch)
    live(tmp_path).complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    without = {name: ref for name, ref in REFS.items() if name != "fit_policy"}
    changed = {**BLOCKS, "fit_policy": "Grade harder."}
    for refs in (REFS, without):
        with pytest.raises(mc.WrongRefs, match="fit_policy"):
            live(tmp_path, blocks=changed).complete(
                "judge_fit", "judge_fit@1", refs, JudgeGrade, lambda: "PROMPT"
            )
    missing = {name: text for name, text in BLOCKS.items() if name != "fit_policy"}
    with pytest.raises(mc.WrongBlocks, match="fit_policy"):
        live(tmp_path, blocks=missing).complete(
            "judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT"
        )
    assert len(sdk.calls) == 1


def failures(root: Path) -> list[tuple[str, str]]:
    rows = mc.read_jsonl(settings(root).live / "failures.jsonl")
    return [(row["key"], row["reason"]) for row in rows]


def test_a_reply_that_is_not_json_is_left_for_the_sdk_to_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk(GOOD)
    sdk.body_is_json = False
    sdk.install(monkeypatch)
    client = live(tmp_path)
    assert client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")


def test_an_answer_that_may_not_be_stored_is_a_recorded_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeSdk(GOOD.replace("A hybrid role", "not in the text")).install(monkeypatch)
    client = live(tmp_path)
    with pytest.raises(mc.LiveFailure, match="invalid_answer"):
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    assert failures(tmp_path) == [(fixture().key, "invalid_answer")]


def test_live_mode_refuses_a_template_that_changed_after_it_was_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk(GOOD)
    sdk.install(monkeypatch)
    client = live(tmp_path)
    write_prompt(tmp_path / "prompts", "judge_fit@1", "Grade harder.")
    with pytest.raises(mc.PromptChanged):
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    assert sdk.calls == []


def test_live_mode_refuses_changed_raw_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk(GOOD)
    sdk.install(monkeypatch)
    client = live(tmp_path, hashes={**REFS, "posting": mc.hash_text("edited")})
    with pytest.raises(mc.InputChanged, match="posting"):
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    assert sdk.calls == []


def test_live_mode_refuses_write_tasks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = FakeSdk(GOOD)
    sdk.install(monkeypatch)
    client = live(tmp_path)
    schema = mc.TASKS["write_person"].answer_model
    with pytest.raises(mc.ModeError, match="write_person"):
        client.complete("write_person", "write_person@1", REFS, schema, lambda: "PROMPT")
    assert sdk.calls == []


# --- registry and prices --------------------------------------------------------------


def test_the_registry_agrees_with_prices_yaml() -> None:
    prices = yaml.safe_load((REPO / "prices.yaml").read_text())
    assert prices["read_on"] == "2026-12-25"
    assert prices["rechecked"]
    for name, spec in mc.TASKS.items():
        if name.startswith("write_"):
            assert spec.target_model is None and spec.effort is None
        else:
            model = prices["models"][spec.target_model]
            assert model["effort"] == spec.effort
            assert name in model["tasks"]
    numbers = {
        name: (
            *row["usd_per_million_tokens"].values(),
            *row["batch_usd_per_million_tokens"].values(),
        )
        for name, row in prices["models"].items()
    }
    assert numbers == {
        "claude-haiku-5-5": (0.10, 0.50, 0.05, 0.25),
        "claude-sonnet-5-6": (2.00, 10.00, 1.00, 5.00),
        "claude-opus-5-6": (4.00, 20.00, 2.00, 10.00),
    }
