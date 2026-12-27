"""Offline preparation with tiny invented files and no external requests."""

import hashlib
import json
import re
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from morning_read.discovery import build


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["build"])
    monkeypatch.setattr(build.httpx, "stream", Mock(side_effect=AssertionError("network")))
    for name in build.FILES:
        digest = hashlib.sha256(name.encode()).hexdigest()
        monkeypatch.setitem(build.FILES, name, (f"https://example.invalid/{name}", digest))
    path = tmp_path / "data" / "licensed" / "discovery"
    path.mkdir(parents=True)
    return path


def test_kaggle_only_does_not_open_other_inputs_or_build(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "morning_read.discovery.rank", None)
    sys.argv.append("--kaggle-only")
    for name in ("roles.bin", "tech.zip"):
        with pytest.raises(FileNotFoundError, match=re.escape(name)):
            build.main()
        (folder / name).write_bytes(name.encode())
    (folder / "onet.zip").write_bytes(b"unused")
    build.main()
    assert not (folder.parents[1] / "build").exists()
    (folder / "tech.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match=r"tech\.zip"):
        build.main()


def test_no_implicit_fetch_or_abbreviated_flag(folder: Path) -> None:
    with pytest.raises(FileNotFoundError, match=r"roles\.bin"):
        build.prepare(folder)
    sys.argv.append("--fe")
    with pytest.raises(SystemExit) as exc:
        build.main()
    assert exc.value.code == 2


@pytest.mark.parametrize("flag", ["false", 1])
def test_fetch_requires_an_explicit_boolean(folder: Path, flag: object) -> None:
    with pytest.raises(ValueError, match="boolean"):
        build.prepare(folder, fetch=flag)  # type: ignore[arg-type]


def test_existing_bad_input_stops_before_fetch(folder: Path) -> None:
    bad = folder / "tech.zip"
    bad.write_bytes(b"wrong")
    with pytest.raises(ValueError, match=r"tech\.zip"):
        build.prepare(folder, fetch=True)
    assert bad.read_bytes() == b"wrong"


def test_fetch_publishes_only_verified_files(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def response(method: str, url: str, **options: object) -> httpx.Response:
        assert method == "GET"
        payload = b"roles.bin" if url.endswith("/roles.bin") else b"bad"
        return httpx.Response(200, request=httpx.Request(method, url), content=payload)

    monkeypatch.setattr(build.httpx, "stream", lambda *a, **kw: nullcontext(response(*a, **kw)))
    with pytest.raises(ValueError, match=r"tech\.zip"):
        build.prepare(folder, fetch=True, kaggle_only=True)
    assert list(folder.iterdir()) == [folder / "roles.bin"]
    assert (folder / "roles.bin").read_bytes() == b"roles.bin"


def test_excess_download_is_discarded(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "_MAX_BYTES", 3)
    request = httpx.Request("GET", build.FILES["roles.bin"][0])
    response = httpx.Response(200, request=request, content=b"roles.bin")
    monkeypatch.setattr(build.httpx, "stream", Mock(return_value=nullcontext(response)))
    with pytest.raises(ValueError, match="file size"):
        build.prepare(folder, fetch=True, kaggle_only=True)
    assert not list(folder.iterdir())


def test_reject_wrong_output_and_redirected_paths(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrong = folder.parents[1] / "public" / "discovery"
    with pytest.raises(ValueError):
        build.prepare(wrong, fetch=True)
    assert not wrong.exists()
    lookalike = folder.parents[2] / "public" / "data" / "licensed" / "discovery"
    with pytest.raises(ValueError):
        build.prepare(lookalike, fetch=True)
    assert not lookalike.exists()
    # Simulate a directory link even on Windows accounts without link privileges.
    monkeypatch.setattr(Path, "is_symlink", lambda p: p == folder.parent)
    with pytest.raises(ValueError):
        build.prepare(folder, fetch=True)


def test_full_build_checks_snapshot_before_replacing_index(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in build.FILES:
        (folder / name).write_bytes(name.encode())
    data = folder.parents[1]
    frozen = data / "frozen"
    frozen.mkdir()
    files = {
        "fields.jsonl": dict(content_hash="key", name="skills", state="stated", value=["Maps"]),
        "openings.jsonl": dict(content_hash="key", title="Cartographer"),
    }
    pins = {}
    for name, row in files.items():
        content = json.dumps(row).encode()
        (frozen / name).write_bytes(content)
        pins[name] = "sha256:" + hashlib.sha256(content).hexdigest()
    (frozen / "LOCK.json").write_text(json.dumps({"files": pins}))
    target = data / "build" / "discovery.sqlite"

    def index(source, rows, path):
        assert source == folder
        assert list(rows) == [("snapshot", "Cartographer", "Maps", "key")]
        path.write_bytes(b"built")

    fake_rank = SimpleNamespace(build_index=index, Index=lambda p: SimpleNamespace(counts={}))
    monkeypatch.setitem(sys.modules, "morning_read.discovery.rank", fake_rank)
    monkeypatch.setattr(build, "source_rows", lambda p: iter(()))
    build.main()
    assert target.read_bytes() == b"built"
    (frozen / "fields.jsonl").write_text("")
    with pytest.raises(ValueError, match=r"fields\.jsonl"):
        build.main()
    assert target.read_bytes() == b"built"


def test_benchmark_prepares_all_six_without_index(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "morning_read.discovery.rank", None)
    sys.argv.append("--benchmark")
    for name in ("roles.bin", "tech.zip", "onet.zip", "tokenizer.json", "model.safetensors"):
        (folder / name).write_bytes(name.encode())
    with pytest.raises(FileNotFoundError, match=r"future\.zip"):
        build.main()
    (folder / "future.zip").write_bytes(b"future.zip")
    build.main()
    assert not (folder.parents[1] / "build").exists()
    (folder / "model.safetensors").write_bytes(b"bad")
    with pytest.raises(ValueError, match=r"model\.safetensors"):
        build.main()


def test_full_preparation_requires_only_the_original_five(folder: Path) -> None:
    for name in ("roles.bin", "tech.zip", "onet.zip", "tokenizer.json", "model.safetensors"):
        (folder / name).write_bytes(name.encode())
    build.prepare(folder)
