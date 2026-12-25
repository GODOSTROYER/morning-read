"""Fixture keys, replay, the prompt lock, modes, and live mode without any network."""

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
from morning_read.config import Settings, load_settings
from morning_read.schemas import Fixture, JudgeGrade, JudgeGradeStored, ReadPostingAnswer

REPO = Path(__file__).resolve().parents[3]
PERSON, POSTING = "I want hybrid work in Bengaluru.", "A hybrid role in Bengaluru."
REFS = {"person": mc.hash_text(PERSON), "posting": mc.hash_text(POSTING)}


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


def test_same_key_and_answer_with_and_without_raw_text_on_disk(tmp_path: Path) -> None:
    config = settings(tmp_path)
    raw = tmp_path / "data" / "raw" / "posting.txt"
    raw.parent.mkdir(parents=True)
    raw.write_text(POSTING)
    mc.FixtureStore(config.fixtures).add([fixture()])

    def ask() -> mc.ModelResult:
        client = mc.make_client(settings(tmp_path))
        return client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, never)

    with_text = ask()
    raw.unlink()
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
    """Records the request and returns what the test asked for. Never opens a socket."""

    def __init__(self, stop_reason: str = "end_turn", parsed: Any = None, error: Any = None):
        self.calls: list[dict[str, Any]] = []
        self.stop_reason, self.parsed, self.error = stop_reason, parsed, error

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def parse(**request: Any) -> Any:
            self.calls.append(request)
            if self.error:
                raise self.error
            return types.SimpleNamespace(
                stop_reason=self.stop_reason,
                parsed_output=self.parsed,
                usage=types.SimpleNamespace(input_tokens=900, output_tokens=60),
            )

        client = types.SimpleNamespace(messages=types.SimpleNamespace(parse=parse))
        module = types.ModuleType("anthropic")
        module.Anthropic = lambda **_: client  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "anthropic", module)


GRADE = JudgeGrade(grade=2, cannot_tell=False, quote="hybrid", why="It suits.")


def live(root: Path, key: bool = True, hashes: Mapping[str, str] = REFS) -> mc.ModelClient:
    write_prompt(root / "prompts", "judge_fit@1", "Grade.")
    mc.lock_prompt(root / "prompts", "judge_fit@1")
    write_prompt(root / "prompts", "write_person@1", "Write.")
    mc.lock_prompt(root / "prompts", "write_person@1")
    env = {"MR_MODEL_MODE": "live"} | ({"ANTHROPIC_API_KEY": "not-a-real-key"} if key else {})

    def to_stored(task: str, answer: Any, text: str | None) -> JudgeGradeStored:
        assert (task, text) == ("judge_fit", POSTING)
        ref = fixture().response["quote_ref"]
        row = answer.row()
        del row["quote"]
        return JudgeGradeStored.model_validate({**row, "quote_ref": ref})

    return mc.make_client(
        settings(root, **env),
        load_inputs=lambda task, refs: mc.LiveInputs(hashes=hashes, quote_text=POSTING),
        to_stored=to_stored,
        today="2026-12-26",
    )


def test_live_request_follows_the_rules_and_writes_only_to_work_live(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk(parsed=GRADE)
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


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_a_stopped_reply_is_recorded_once_and_not_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop: str
) -> None:
    sdk = FakeSdk(stop_reason=stop)
    sdk.install(monkeypatch)
    client = live(tmp_path)
    with pytest.raises(mc.LiveFailure, match=stop):
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    assert len(sdk.calls) == 1
    [row] = (settings(tmp_path).live / "failures.jsonl").read_text().splitlines()
    assert json.loads(row)["reason"] == stop
    assert json.loads(row)["key"] == fixture().key


def test_cut_short_json_is_a_recorded_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError) as broken:
        JudgeGrade.model_validate_json('{"grade": 2')
    sdk = FakeSdk(error=broken.value)
    sdk.install(monkeypatch)
    client = live(tmp_path)
    with pytest.raises(mc.LiveFailure, match="invalid_answer"):
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    assert len(sdk.calls) == 1


def test_live_mode_refuses_changed_raw_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk(parsed=GRADE)
    sdk.install(monkeypatch)
    client = live(tmp_path, hashes={**REFS, "posting": mc.hash_text("edited")})
    with pytest.raises(mc.InputChanged, match="posting"):
        client.complete("judge_fit", "judge_fit@1", REFS, JudgeGrade, lambda: "PROMPT")
    assert sdk.calls == []


def test_live_mode_refuses_write_tasks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = FakeSdk()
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
