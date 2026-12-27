"""Prepare the offline discovery index explicitly. Nothing downloads on a web request."""

import argparse
import hashlib
import json
import stat
import tempfile
from collections.abc import Iterator
from itertools import chain
from pathlib import Path

import httpx

from morning_read.config import load_settings
from morning_read.discovery.sources import source_rows

_KAGGLE = "https://www.kaggle.com/api/v1/datasets/download/"
_MODEL = "https://huggingface.co/minishlab/potion-base-8M/resolve/bf8b056651a2c21b8d2565580b8569da283cab23/"
FILES = {
    "roles.bin": (
        _KAGGLE
        + "smailcemahin/synthetic-job-descriptions-65k-roles/train.parquet?datasetVersionNumber=1",
        "b3e4c9198935ab223430d8175fb73eacbf6c480e3f9f9ebefb276cc836a7748c",
    ),
    "tech.zip": (
        _KAGGLE
        + "adityarajsrv/job-descriptions-2025-tech-and-non-tech-roles?datasetVersionNumber=1",
        "6184f2b645f32ed71e16a860b9045cf6160f12675a2c2fc7690a484d1207576c",
    ),
    "future.zip": (
        _KAGGLE + "ahsanneural/future-jobs-and-skills-demand-2025?datasetVersionNumber=1",
        "4d8d6c77bc602ea023de99e9fbfeec8c6415b0d4c0ae2fde7ea7df3262c9b6a9",
    ),
    "onet.zip": (
        "https://www.onetcenter.org/dl_files/database/db_31_1_csv.zip",
        "34cc83255d3b112094f404470b2b122dee955261c56fed4a5fc7271ec3edb9cf",
    ),
    "tokenizer.json": (
        _MODEL + "tokenizer.json",
        "e67e803f624fb4d67dea1c730d06e1067e1b14d830e2c2202569e3ef0f70bb50",
    ),
    "model.safetensors": (
        _MODEL + "model.safetensors",
        "f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2",
    ),
}
_KAGGLE_FILES = ("roles.bin", "tech.zip")
_INDEX_FILES = (*_KAGGLE_FILES, "onet.zip", "tokenizer.json", "model.safetensors")
_MAX_BYTES = 64_000_000


def _check_path(path: Path) -> None:
    """Keep local inputs and outputs on their intended paths, including on Windows."""
    path = path.absolute()
    if ".." in path.parts or any(
        part.is_symlink() or part.is_junction() for part in (*reversed(path.parents), path)
    ):
        raise ValueError(f"Unexpected discovery path for {path.name}")


def verify(path: Path, expected: str) -> None:
    """Require a regular local file with the expected SHA-256 hex digest."""
    _check_path(path)
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"Expected a regular file for {path.name}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected contents of {path.name}. Check the source version.")


def prepare(
    folder: Path, fetch: bool = False, *, kaggle_only: bool = False, benchmark: bool = False
) -> None:
    """Verify cached files first. Only an explicit fetch can populate the licensed cache."""
    if not all(isinstance(flag, bool) for flag in (fetch, kaggle_only, benchmark)):
        raise ValueError("Preparation options must be boolean")
    if kaggle_only and benchmark:
        raise ValueError("Choose either Kaggle-only or benchmark preparation")
    _check_path(folder)
    expected = load_settings().data / "licensed" / "discovery"
    if folder.absolute() != expected.absolute():
        raise ValueError("Expected data/licensed/discovery under the configured root")
    missing = []
    names = _KAGGLE_FILES if kaggle_only else _INDEX_FILES
    for name in FILES if benchmark else names:
        path = folder / name
        try:
            verify(path, FILES[name][1])
        except FileNotFoundError as exc:
            if not fetch:
                raise FileNotFoundError(
                    f"Missing {name}. Run the preparation command with --fetch."
                ) from exc
            missing.append(name)

    for name in missing:
        url, digest = FILES[name]
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            partial = Path(tmp) / name
            with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as response:
                response.raise_for_status()
                with partial.open("xb") as output:
                    for block in response.iter_bytes():
                        if output.tell() + len(block) > _MAX_BYTES:
                            raise ValueError(f"Unexpected file size for {name}")
                        output.write(block)
            verify(partial, digest)
            partial.replace(folder / name)


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("Expected nonblank snapshot text")
    return value


def snapshot(folder: Path) -> Iterator[tuple[str, str, str, str]]:
    """Only published titles and skill names. The hash joins to the current demo at display time."""
    lock = folder / "LOCK.json"
    _check_path(lock)
    files = json.loads(lock.read_text(encoding="utf8"))["files"]
    for name in ("fields.jsonl", "openings.jsonl"):
        digest = files.get(name)
        if not isinstance(digest, str) or not digest.startswith("sha256:"):
            raise ValueError(f"Missing SHA-256 for {name} in LOCK.json")
        verify(folder / name, digest.removeprefix("sha256:"))
    skills = {}
    with (folder / "fields.jsonl").open(encoding="utf8") as f:
        for field in map(json.loads, f):
            if not isinstance(field, dict):
                raise ValueError("Expected a snapshot field")
            if field.get("name") == "skills" and field.get("state") == "stated":
                values = field.get("value")
                if not isinstance(values, list) or not values:
                    raise ValueError("Expected a nonempty list of stated skills")
                skills[_text(field.get("content_hash"))] = ", ".join(map(_text, values))
    found = False
    with (folder / "openings.jsonl").open(encoding="utf8") as f:
        for opening in map(json.loads, f):
            if not isinstance(opening, dict):
                raise ValueError("Expected a snapshot opening")
            key = _text(opening.get("content_hash"))
            found = True
            yield "snapshot", _text(opening.get("title")), skills.get(key, ""), key
    if not found:
        raise ValueError("Missing snapshot openings")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--fetch", action="store_true", help="Download missing pinned files")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--kaggle-only",
        action="store_true",
        help="Prepare the two title-transfer datasets (roles.bin and tech.zip) without indexing",
    )
    mode.add_argument(
        "--benchmark",
        action="store_true",
        help="Prepare all six benchmark inputs and exit without creating an index",
    )
    args = parser.parse_args()
    data = load_settings().data
    folder = data / "licensed" / "discovery"
    prepare(folder, args.fetch, kaggle_only=args.kaggle_only, benchmark=args.benchmark)
    if args.kaggle_only or args.benchmark:
        return

    from morning_read.discovery.rank import Index, build_index

    target = data / "build" / "discovery.sqlite"
    _check_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        new = Path(tmp) / target.name
        build_index(folder, chain(source_rows(folder), snapshot(data / "frozen")), new)
        counts = Index(new).counts
        # A long index build can overlap a change to the local cache.
        prepare(folder)
        _check_path(target)
        new.replace(target)
        print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
