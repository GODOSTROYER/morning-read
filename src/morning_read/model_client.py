"""The only path to a model.

`make_client(settings).complete(...)` answers from committed fixtures by default. A missing
fixture is an error and never becomes a live call. Live mode is for the owner's machine: it
writes to `work/live/` and leaves the committed fixtures alone.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol, cast

from pydantic import BaseModel, ValidationError

from morning_read.config import SEED, Settings, load_settings
from morning_read.schemas import (
    CANARY_PATTERN,
    AdjudicateAnswer,
    AdjudicateStored,
    AnswerFile,
    Fixture,
    JudgeGrade,
    JudgeGradeStored,
    LiveFixture,
    ManifestRow,
    MessageEventStored,
    Pack,
    PackItem,
    PersonEventStored,
    PrefEvent,
    PromptLockFile,
    ReaderField,
    ReadMessageAnswer,
    ReadMessageStored,
    ReadPersonAnswer,
    ReadPersonStored,
    ReadPostingAnswer,
    ReadPostingStored,
    Record,
    ReferenceReadAnswer,
    ReferenceReadStored,
    Role,
    Task,
    Usage,
    WriteMessageAnswer,
    WritePersonAnswer,
    WritePlantedAnswer,
)

# `packs` may import only this module and `text`, so the shared names it needs are listed here.
__all__ = [
    "CANARY_PATTERN",
    "SEED",
    "TASKS",
    "AnswerFile",
    "DuplicateKey",
    "Fixture",
    "FixtureMissing",
    "FixtureStore",
    "InputChanged",
    "LiveFailure",
    "LiveInputs",
    "ManifestRow",
    "MessageEventStored",
    "ModeError",
    "ModelClient",
    "ModelResult",
    "Pack",
    "PackItem",
    "PersonEventStored",
    "PrefEvent",
    "PromptChanged",
    "ReadMessageStored",
    "ReadPersonStored",
    "ReaderField",
    "Record",
    "Role",
    "Settings",
    "Task",
    "TaskSpec",
    "WrongBlocks",
    "WrongRefs",
    "canonical_json",
    "check_blocks",
    "fixture_key",
    "hash_text",
    "load_prompt",
    "load_settings",
    "lock_prompt",
    "make_client",
    "prompt_problems",
    "read_jsonl",
    "render_prompt",
    "write_file",
]


# --------------------------------------------------------------------------------------
# Tasks
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskSpec:
    """What one task may see, who answers it, and in what shape."""

    role: Role
    blocks: tuple[str, ...]
    """Exactly these named blocks go into a request."""
    shared: tuple[str, ...]
    """Blocks that every item in a pack has in common."""
    quote_block: str | None
    """The block that quotes must come from."""
    answer_model: type[Record]
    """What the model returns for one item, with quotes."""
    stored_model: type[Record]
    """What a fixture holds, with quote references."""
    items_per_pack: int
    target_model: str | None = None
    effort: str | None = None
    cap: int | None = None
    mix_groups: bool = False
    """Whether items of different priority groups may share a pack."""
    schema_version: int = 1
    quote_words: int = 1
    """The fewest whole words a quote may have (docs/DATA.md section 7)."""

    @property
    def model_role(self) -> str:
        return self.role


_HAIKU, _SONNET, _OPUS = "claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"

TASKS: Final[Mapping[str, TaskSpec]] = {
    "write_person": TaskSpec(
        role="writer",
        blocks=("card", "style"),
        shared=(),
        quote_block=None,
        answer_model=WritePersonAnswer,
        stored_model=WritePersonAnswer,
        items_per_pack=10,
    ),
    "read_person": TaskSpec(
        role="system-reader",
        blocks=("person_text",),
        shared=(),
        quote_block="person_text",
        answer_model=ReadPersonAnswer,
        stored_model=ReadPersonStored,
        items_per_pack=20,
        target_model=_SONNET,
        effort="low",
    ),
    "write_message": TaskSpec(
        role="writer",
        blocks=("message_brief",),
        shared=(),
        quote_block=None,
        answer_model=WriteMessageAnswer,
        stored_model=WriteMessageAnswer,
        items_per_pack=20,
    ),
    "read_message": TaskSpec(
        role="system-reader",
        blocks=("current_prefs", "message_text"),
        shared=(),
        quote_block="message_text",
        answer_model=ReadMessageAnswer,
        stored_model=ReadMessageStored,
        items_per_pack=20,
        target_model=_SONNET,
        effort="low",
    ),
    "read_posting": TaskSpec(
        role="system-reader",
        blocks=("field_guide", "posting_text"),
        shared=("field_guide",),
        quote_block="posting_text",
        answer_model=ReadPostingAnswer,
        stored_model=ReadPostingStored,
        items_per_pack=10,
        target_model=_HAIKU,
        effort="low",
    ),
    "reference_read": TaskSpec(
        role="reference-reader",
        blocks=("field_guide", "posting_text"),
        shared=("field_guide",),
        quote_block="posting_text",
        answer_model=ReferenceReadAnswer,
        stored_model=ReferenceReadStored,
        items_per_pack=10,
        target_model=_OPUS,
        effort="medium",
    ),
    "adjudicate": TaskSpec(
        role="adjudicator",
        blocks=("field_guide", "posting_text", "read_a", "read_b"),
        shared=("field_guide",),
        quote_block="posting_text",
        answer_model=AdjudicateAnswer,
        stored_model=AdjudicateStored,
        items_per_pack=20,
        target_model=_OPUS,
        effort="medium",
    ),
    "write_planted": TaskSpec(
        role="planted-writer",
        blocks=("planted_brief",),
        shared=(),
        quote_block=None,
        answer_model=WritePlantedAnswer,
        stored_model=WritePlantedAnswer,
        items_per_pack=20,
        schema_version=2,
    ),
    "judge_fit": TaskSpec(
        role="judge",
        blocks=("fit_policy", "person_text", "posting_text"),
        shared=("fit_policy", "person_text"),
        quote_block="posting_text",
        answer_model=JudgeGrade,
        stored_model=JudgeGradeStored,
        items_per_pack=15,
        target_model=_OPUS,
        effort="medium",
        cap=4000,
        mix_groups=True,
        quote_words=3,
    ),
}


class WrongBlocks(ValueError):
    """A request does not hold exactly the blocks its task may see."""


class WrongRefs(ValueError):
    """A block's text matches none of the request's hashes, so an old answer could replay for it."""


def check_blocks(task: str, blocks: Mapping[str, str], input_refs: Mapping[str, str]) -> None:
    """Refuse a request unless it holds its task's blocks and each one is part of its key."""
    allowed = TASKS[task].blocks
    if set(blocks) != set(allowed):
        raise WrongBlocks(f"{task} takes {sorted(allowed)}, got {sorted(blocks)}")
    refs = set(input_refs.values())
    for name, text in sorted(blocks.items()):
        if hash_text(text) not in refs:
            raise WrongRefs(f"{task}: input_refs has no hash of the block {name}")


# --------------------------------------------------------------------------------------
# Hashes, keys and files
# --------------------------------------------------------------------------------------

_HASH: Final = re.compile(r"sha256:[0-9a-f]{64}")


def canonical_json(value: Any) -> str:
    """Sorted keys, no spaces, no escaping of non-ASCII text."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def hash_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def fixture_key(
    task: str, prompt_version: str, input_refs: Mapping[str, str], replicate: int = 0
) -> str:
    """The key of one request. It is built from hashes, so it needs no raw text.

    Every block of the request needs a hash in `input_refs`, or an old answer would replay for a
    new question. `check_blocks` sees to that when an answer is recorded or asked for live.
    """
    spec = TASKS[task]
    return _key(task, prompt_version, spec.schema_version, spec.model_role, input_refs, replicate)


def _key(
    task: str,
    prompt_version: str,
    schema_version: int,
    model_role: str,
    input_refs: Mapping[str, str],
    replicate: int,
) -> str:
    for name, ref in input_refs.items():
        if not _HASH.fullmatch(ref):
            raise ValueError(f"input_refs[{name!r}] must be a sha256: hash, never raw text")
    if not input_refs:
        raise ValueError("input_refs is empty")
    request = {
        "task": task,
        "prompt_version": prompt_version,
        "schema_version": schema_version,
        "model_role": model_role,
        "input_refs": dict(input_refs),
        "replicate": replicate,
    }
    return hash_text(canonical_json(request)).removeprefix("sha256:")


def read_jsonl(path: Path) -> list[Any]:
    if not path.exists():
        return []
    # Not splitlines(): it also breaks on characters that JSON leaves unescaped inside strings.
    return [json.loads(line) for line in path.read_text("utf-8").split("\n") if line]


def write_file(path: Path, text: str) -> None:
    """Replace a file in one step, so an interrupted run never leaves half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    os.replace(part, path)


# --------------------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------------------


class FixtureMissing(LookupError):
    def __init__(self, task: str, key: str) -> None:
        super().__init__(f"no recorded answer for task {task}, key {key}")
        self.task, self.key = task, key


class DuplicateKey(ValueError):
    """The same request already has a different answer."""


def _check_key(row: Fixture) -> None:
    # From the version and role in the row: a task's version may have moved on since.
    expected = _key(
        row.task,
        row.prompt_version,
        row.schema_version,
        row.model_role,
        row.input_refs,
        row.replicate,
    )
    if row.key != expected:
        raise ValueError(f"key {row.key} does not match its inputs ({expected})")


class FixtureStore:
    """Recorded answers under one folder: `{task}/{first hex digit of the key}.jsonl`."""

    def __init__(self, root: Path, kind: type[Fixture] = Fixture) -> None:
        self.root = root
        self._kind = kind
        self._files: dict[Path, dict[str, Fixture]] = {}

    def _path(self, task: str, key: str) -> Path:
        return self.root / task / f"{key[0]}.jsonl"

    def _load(self, path: Path) -> dict[str, Fixture]:
        """One file, checked: every key fits its inputs, its file, and only one answer."""
        if path not in self._files:
            found: dict[str, Fixture] = {}
            for line in read_jsonl(path):
                row = self._kind.model_validate(line)
                _check_key(row)
                if self._path(row.task, row.key) != path:
                    raise ValueError(f"key {row.key} of {row.task} is in the wrong file: {path}")
                if row.key in found:
                    raise DuplicateKey(f"key {row.key} appears twice in {path}")
                found[row.key] = row
            self._files[path] = found
        return self._files[path]

    def rows(self, task: str) -> list[Fixture]:
        """Every recorded answer of a task, in key order."""
        paths = sorted((self.root / task).glob("*.jsonl"))
        found = [row for path in paths for row in self._load(path).values()]
        return sorted(found, key=lambda row: row.key)

    def find(self, task: str, key: str) -> Fixture | None:
        return self._load(self._path(task, key)).get(key)

    def get(self, task: str, key: str) -> Fixture:
        found = self.find(task, key)
        if found is None:
            raise FixtureMissing(task, key)
        return found

    def add(self, fixtures: Iterable[Fixture]) -> None:
        """Add answers. Nothing is written if any key already has a different response."""
        new: dict[Path, dict[str, Fixture]] = {}
        for row in fixtures:
            _check_key(row)
            path = self._path(row.task, row.key)
            batch = new.setdefault(path, {})
            existing = batch.get(row.key) or self._load(path).get(row.key)
            if existing is None:
                batch[row.key] = row
            elif canonical_json(existing.response) != canonical_json(row.response):
                raise DuplicateKey(f"key {row.key} already has a different response")
        for path, batch in new.items():
            if batch:
                merged = {**self._load(path), **batch}
                lines = [canonical_json(merged[key].row()) + "\n" for key in sorted(merged)]
                write_file(path, "".join(lines))
                self._files[path] = merged

    def drop(self, task: str, key: str) -> None:
        """Take one answer out. Only live mode does this, never a committed fixture."""
        path = self._path(task, key)
        kept = {k: row for k, row in self._load(path).items() if k != key}
        write_file(path, "".join(canonical_json(kept[k].row()) + "\n" for k in sorted(kept)))
        self._files[path] = kept


# --------------------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------------------


class PromptChanged(ValueError):
    """A template differs from the hash recorded for its version."""


def _read_lock(prompts: Path) -> dict[str, str]:
    path = prompts / "LOCK.json"
    versions = json.loads(path.read_text("utf-8")) if path.exists() else {}
    return dict(PromptLockFile(versions=versions).versions)


def prompt_problems(prompts: Path) -> list[str]:
    """Every way the templates and `LOCK.json` disagree. Empty when all is well."""
    lock = _read_lock(prompts)
    templates = {path.stem: path for path in prompts.glob("*@*.md")}
    problems = []
    for version in sorted(lock.keys() | templates.keys()):
        if version not in templates:
            problems.append(f"{version}: template is missing")
        elif version not in lock:
            problems.append(f"{version}: not in LOCK.json")
        elif hash_text(templates[version].read_text("utf-8")) != lock[version]:
            problems.append(f"{version}: template changed; add a new version")
    return problems


def lock_prompt(prompts: Path, version: str) -> None:
    """Record a new template. The hash of a version already in the lock never changes."""
    if version.partition("@")[0] not in TASKS:
        raise ValueError(f"no task called {version.partition('@')[0]!r}")
    lock = _read_lock(prompts)
    digest = hash_text((prompts / f"{version}.md").read_text("utf-8"))
    if lock.get(version, digest) != digest:
        raise PromptChanged(f"{version} is locked; save the new text as a new version")
    lock = PromptLockFile(versions={**lock, version: digest}).versions
    write_file(prompts / "LOCK.json", json.dumps(lock, indent=2, sort_keys=True) + "\n")


def load_prompt(prompts: Path, version: str) -> str:
    """The template of a locked version, or an error if it changed since."""
    locked = _read_lock(prompts).get(version)
    path = prompts / f"{version}.md"
    if locked is None or not path.exists():
        raise PromptChanged(f"{version} is not a locked prompt")
    text = path.read_text("utf-8")
    if hash_text(text) != locked:
        raise PromptChanged(f"{version}: template changed; add a new version")
    return text


def render_prompt(template: str, blocks: Mapping[str, str]) -> str:
    """One prompt for the API: the template, then each named block in tags."""
    parts = [f"<{name}>\n{blocks[name]}\n</{name}>" for name in sorted(blocks)]
    return "\n\n".join([template.strip(), *parts])


# --------------------------------------------------------------------------------------
# Clients
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelResult:
    key: str
    response: BaseModel
    """An instance of the task's `stored_model`, the same in every mode."""
    fixture: Fixture


class ModelClient(Protocol):
    def complete(
        self,
        task: str,
        prompt_version: str,
        input_refs: Mapping[str, str],
        schema: type[BaseModel],
        render: Callable[[], str],
        replicate: int = 0,
    ) -> ModelResult:
        """Answer one request. `schema` is the task's `answer_model`; `render` builds the
        prompt and is called only when a model is really asked."""
        ...


class ModeError(RuntimeError):
    """The request is not allowed in this mode."""


class InputChanged(ValueError):
    """Raw text no longer matches the hash it was frozen under."""


class LiveFailure(RuntimeError):
    """A live call gave no usable answer. It is recorded and not retried."""


def _spec(task: str, prompt_version: str, schema: type[BaseModel]) -> TaskSpec:
    spec = TASKS[task]
    if prompt_version.partition("@")[0] != task:
        raise ValueError(f"{prompt_version} is not a prompt for {task}")
    if schema is not spec.answer_model:
        raise ValueError(f"{task} answers with {spec.answer_model.__name__}, not {schema.__name__}")
    return spec


def _result(spec: TaskSpec, fixture: Fixture) -> ModelResult:
    return ModelResult(fixture.key, spec.stored_model.model_validate(fixture.response), fixture)


class ReplayClient:
    """Reads recorded answers. Needs no key, no network and no raw text."""

    def __init__(self, store: FixtureStore) -> None:
        self._store = store

    def complete(
        self,
        task: str,
        prompt_version: str,
        input_refs: Mapping[str, str],
        schema: type[BaseModel],
        render: Callable[[], str],
        replicate: int = 0,
    ) -> ModelResult:
        spec = _spec(task, prompt_version, schema)
        key = fixture_key(task, prompt_version, input_refs, replicate)
        return _result(spec, self._store.get(task, key))


@dataclass(frozen=True)
class LiveInputs:
    """What live mode needs to know about the raw text behind a request."""

    blocks: Mapping[str, str]
    """The exact text of every block of the request, by name. Each must be part of the key."""
    hashes: Mapping[str, str]
    """Hashes recomputed now from the raw text, under the names used in `input_refs`."""
    quote_text: str | None
    """The text that quotes must be found in."""


LoadInputs = Callable[[str, Mapping[str, str]], LiveInputs]
ToStored = Callable[[str, Any, str | None], Record]


class LiveClient:
    """Calls the API. Never used in the build, in tests or by the web pages."""

    MAX_TOKENS: Final = 16000

    def __init__(
        self, settings: Settings, load_inputs: LoadInputs, to_stored: ToStored, today: str
    ) -> None:
        if not settings.has_api_key:
            raise ModeError("live mode needs ANTHROPIC_API_KEY")
        self._settings = settings
        self._load_inputs = load_inputs
        self._to_stored = to_stored
        self._today = today
        self._store = FixtureStore(settings.live, LiveFixture)

    def complete(
        self,
        task: str,
        prompt_version: str,
        input_refs: Mapping[str, str],
        schema: type[BaseModel],
        render: Callable[[], str],
        replicate: int = 0,
    ) -> ModelResult:
        spec = _spec(task, prompt_version, schema)
        if spec.target_model is None or spec.effort is None:
            raise ModeError(f"{task} runs only when fixtures are recorded")
        load_prompt(self._settings.prompts, prompt_version)
        key = fixture_key(task, prompt_version, input_refs, replicate)
        inputs = self._load_inputs(task, input_refs)
        for name, ref in input_refs.items():
            if inputs.hashes.get(name) != ref:
                raise InputChanged(f"raw text for {name} does not match {ref}")
        check_blocks(task, inputs.blocks, input_refs)
        done = self._store.find(task, key)
        if done is not None:
            asked = (done.target_model, cast(LiveFixture, done).effort)
            if asked == (spec.target_model, spec.effort):
                return _result(spec, done)

        answer, usage = self._ask(spec, schema, render(), task, key)
        try:
            stored = self._to_stored(task, answer, inputs.quote_text)
        except ValueError as error:
            raise self._failure(spec, task, key, "invalid_answer", usage) from error
        fixture = LiveFixture(
            key=key,
            task=cast(Task, task),
            prompt_version=prompt_version,
            schema_version=spec.schema_version,
            model_role=spec.role,
            replicate=replicate,
            input_refs=dict(input_refs),
            target_model=spec.target_model,
            recorded_by="anthropic-api",
            recorded_at=self._today,
            pack_id=None,
            response=stored.row(),
            usage=usage,
            effort=spec.effort,
        )
        if done is not None:  # by another model or effort; it was paid for, so it is kept aside
            self._append("replaced.jsonl", done.row())
            self._store.drop(task, key)
        self._store.add([fixture])
        return _result(spec, fixture)

    def _ask(
        self, spec: TaskSpec, schema: type[BaseModel], prompt: str, task: str, key: str
    ) -> tuple[BaseModel, Usage]:
        # Optional extra, imported here so that nothing else ever needs it.
        import anthropic

        # `messages.parse` raises on text that is not the wanted JSON before it shows the stop
        # reason, so the reply is also kept as it arrived.
        arrived: list[Any] = []

        def keep(response: Any) -> None:
            response.read()
            arrived.append(response)

        http_client = anthropic.DefaultHttpxClient(event_hooks={"response": [keep]})
        # No temperature, no prefill, no `thinking` setting: effort is the only control.
        try:
            reply = anthropic.Anthropic(http_client=http_client).messages.parse(
                model=cast(Any, spec.target_model),
                max_tokens=self.MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": cast(Any, spec.effort)},
                output_format=schema,
            )
        except ValidationError as error:
            body = arrived[-1].json() if arrived else {}
            stop = body.get("stop_reason")
            reason = "invalid_answer" if stop in (None, "end_turn") else str(stop)
            raise self._failure(spec, task, key, reason, _usage(body.get("usage"))) from error
        usage = Usage(
            input_tokens=reply.usage.input_tokens, output_tokens=reply.usage.output_tokens
        )
        if reply.stop_reason != "end_turn":
            raise self._failure(spec, task, key, str(reply.stop_reason), usage)
        if reply.parsed_output is None:
            raise self._failure(spec, task, key, "empty_answer", usage)
        return reply.parsed_output, usage

    def _failure(
        self, spec: TaskSpec, task: str, key: str, reason: str, usage: Usage | None
    ) -> LiveFailure:
        """Record a call that gave no usable answer. It is paid for all the same."""
        row = {
            "at": self._today,
            "effort": spec.effort,
            "key": key,
            "reason": reason,
            "target_model": spec.target_model,
            "task": task,
            "usage": usage.row() if usage else None,
        }
        self._append("failures.jsonl", row)
        return LiveFailure(f"{task} {key}: {reason}")

    def _append(self, name: str, row: Mapping[str, Any]) -> None:
        path = self._settings.live / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(canonical_json(row) + "\n")


def _usage(raw: Any) -> Usage | None:
    """The token counts of a raw reply, or None if it holds none."""
    if not isinstance(raw, Mapping):
        return None
    try:
        return Usage(input_tokens=raw["input_tokens"], output_tokens=raw["output_tokens"])
    except (KeyError, ValidationError):
        return None


def make_client(
    settings: Settings,
    *,
    load_inputs: LoadInputs | None = None,
    to_stored: ToStored | None = None,
    today: str | None = None,
) -> ModelClient:
    """The client for the current mode. Live mode also needs the three keyword arguments;
    `packs.to_stored` is the converter to pass."""
    if settings.mode == "replay":
        return ReplayClient(FixtureStore(settings.fixtures))
    if settings.mode == "record":
        raise ModeError("record mode is used only by `mr packs`; it has no client")
    if load_inputs is None or to_stored is None or today is None:
        raise ModeError("live mode needs load_inputs, to_stored and today")
    return LiveClient(settings, load_inputs, to_stored, today)
