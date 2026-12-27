"""A matching checksum alone does not make snapshot fields safe to index."""

import hashlib
import json
import sys
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from morning_read.discovery import build, rank


@pytest.mark.parametrize(
    ("skills", "opening"),
    [
        ({"other_column": False}, {}),
        ("mix", {}),
        ([], {}),
        ([" "], {}),
        ([12], {}),
        (["mix"], {"content_hash": ""}),
        (["mix"], {"title": {"other_column": True}}),
        (["mix"], {"title": " "}),
        (["mix"], None),
    ],
)
def test_reject_malformed_pinned_snapshot(
    tmp_path: Path, skills: object, opening: dict[str, object] | None
) -> None:
    field = dict(content_hash="key", name="skills", state="stated", value=skills)
    role = dict(content_hash="key", title="Painter")
    rows = {
        "fields.jsonl": json.dumps(field),
        "openings.jsonl": "" if opening is None else json.dumps(role | opening),
    }
    pins = {}
    for name, row in rows.items():
        payload = row.encode()
        (tmp_path / name).write_bytes(payload)
        pins[name] = "sha256:" + hashlib.sha256(payload).hexdigest()
    (tmp_path / "LOCK.json").write_text(json.dumps({"files": pins}), encoding="utf8")
    with pytest.raises(ValueError) as error:
        list(build.snapshot(tmp_path))
    assert "other_column" not in str(error.value)


def test_cache_change_during_build_preserves_installed_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["build"])
    folder = tmp_path / "data" / "licensed" / "discovery"
    folder.mkdir(parents=True)
    for name in build.FILES:
        (folder / name).write_bytes(name.encode())
        monkeypatch.setitem(
            build.FILES, name, ("offline", hashlib.sha256(name.encode()).hexdigest())
        )
    target = tmp_path / "data" / "build" / "discovery.sqlite"
    target.parent.mkdir()
    target.write_bytes(b"previous")

    def rows(path: Path) -> Iterator[tuple[str, str, str, str]]:
        yield "roles", "Painter", "Mix paints", ""
        tech = path / "tech.zip"
        tech.write_bytes(b"changed")
        yield "tech", "Designer", tech.read_text(encoding="utf8"), ""

    monkeypatch.setattr(build, "source_rows", rows)
    monkeypatch.setattr(build, "snapshot", lambda p: iter(()))
    monkeypatch.setattr(rank, "_embedder", lambda p: lambda term: np.ones(2, dtype=np.float32))
    with pytest.raises(ValueError, match=r"tech\.zip"):
        build.main()
    assert target.read_bytes() == b"previous"
    assert list(target.parent.iterdir()) == [target]
