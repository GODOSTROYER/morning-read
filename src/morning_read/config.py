"""Paths, seeds and environment. Everything is relative to one root folder."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, cast, get_args

SEED: Final = 20261225
Mode = Literal["replay", "record", "live"]


@dataclass(frozen=True)
class Settings:
    """Where things are, and which model mode is on. Build one with `load_settings`."""

    root: Path
    mode: Mode = "replay"
    has_api_key: bool = False

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def raw(self) -> Path:
        return self.data / "raw"

    @property
    def frozen(self) -> Path:
        return self.data / "frozen"

    @property
    def database(self) -> Path:
        return self.data / "build" / "morning.sqlite"

    @property
    def fixtures(self) -> Path:
        return self.root / "fixtures"

    @property
    def manifest(self) -> Path:
        return self.fixtures / "packs_manifest.jsonl"

    @property
    def prompts(self) -> Path:
        return self.root / "prompts"

    @property
    def policies(self) -> Path:
        return self.root / "policies"

    @property
    def reports(self) -> Path:
        return self.root / "reports"

    @property
    def prices(self) -> Path:
        return self.root / "prices.yaml"

    @property
    def work(self) -> Path:
        return self.root / "work"

    @property
    def work_items(self) -> Path:
        return self.work / "items"

    @property
    def packs(self) -> Path:
        return self.work / "packs"

    @property
    def answers(self) -> Path:
        return self.work / "answers"

    @property
    def pack_state(self) -> Path:
        return self.work / "pack_state.json"

    @property
    def live(self) -> Path:
        return self.work / "live"


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read `MR_ROOT`, `MR_MODEL_MODE` and whether a key is present, never its value."""
    env = os.environ if env is None else env
    mode = env.get("MR_MODEL_MODE") or "replay"
    if mode not in get_args(Mode):
        raise ValueError(f"MR_MODEL_MODE must be one of {', '.join(get_args(Mode))}, not {mode!r}")
    root = Path(env.get("MR_ROOT") or Path(__file__).resolve().parents[2])
    return Settings(root, cast(Mode, mode), bool(env.get("ANTHROPIC_API_KEY")))
