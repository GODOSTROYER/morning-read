"""Replay both judge recorders without changing the sealed core's Claude fixture schema.

The older shards stay byte-identical. The same key can be answered by only one recorder.
Both sets are inside the same scored input tree and posting-removal and licence scans.
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator

from morning_read.model_client import DuplicateKey, FixtureStore
from morning_read.schemas import Fixture, JudgeGradeStored, Text


class AstraFixture(Fixture):
    """Only the recorder changes. Keep the locked task, role, schema and key."""

    task: Literal["judge_fit"]
    model_role: Literal["judge"]
    target_model: Literal["gpt-6.3-astra"]
    # This frozen sibling format has a different discriminator from the original two.
    recorded_by: Literal["codex-subagent"]  # type: ignore[assignment]
    effort: Literal["high"]
    pack_id: Text
    usage: None

    @model_validator(mode="after")
    def _grade(self) -> Self:
        JudgeGradeStored.model_validate(self.response)
        return self


class _AstraStore(FixtureStore):
    def _path(self, task: str, key: str) -> Path:
        return self.root / task / "astra" / f"{key[0]}.jsonl"

    def rows(self, task: str) -> list[Fixture]:
        paths = sorted((self.root / task / "astra").glob("*.jsonl"))
        return [row for path in paths for row in self._load(path).values()]


class RecordingStore(FixtureStore):
    """The judge reads both formats. Other tasks keep their original store."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self._astra = _AstraStore(root, AstraFixture)

    def find(self, task: str, key: str) -> Fixture | None:
        old = super().find(task, key)
        if task != "judge_fit":
            return old
        new = self._astra.find(task, key)
        if old and new:
            raise DuplicateKey(f"both recorders answered {key}")
        return new or old

    def rows(self, task: str) -> list[Fixture]:
        rows = super().rows(task)
        if task == "judge_fit":
            rows.extend(self._astra.rows(task))
            if len({row.key for row in rows}) != len(rows):
                raise DuplicateKey("both recorders answered the same question")
            rows.sort(key=lambda row: row.key)
        return rows

    def add(self, fixtures: Iterable[Fixture]) -> None:
        rows = list(fixtures)
        if not rows:
            return
        astra = isinstance(rows[0], AstraFixture)
        for row in rows:
            if isinstance(row, AstraFixture) != astra:
                raise ValueError("import one recorder at a time")
            other = super().find if astra else self._astra.find
            if row.task == "judge_fit" and other(row.task, row.key):
                raise DuplicateKey(f"both recorders answered {row.key}")
        if astra:
            self._astra.add(rows)
        else:
            super().add(rows)
