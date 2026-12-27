"""Run the separate, fixed discovery experiment on verified local files, without a network."""

import argparse
import hashlib
import json
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from morning_read.config import load_settings
from morning_read.discovery import experience_probe, remote_probe
from morning_read.discovery.build import FILES, prepare
from morning_read.discovery.holdout import Example, Holdout, select_holdout
from morning_read.discovery.publication import render
from morning_read.discovery.rank import Index, _terms, build_index
from morning_read.discovery.retrieval_metrics import summarize
from morning_read.discovery.sources import source_rows
from morning_read.discovery.task_probe import task_split

type Report = dict[str, Any]
SEED = 17
# Source changes invalidate the numerical experiment. Presentation changes can be rerendered.
_PROTOCOL = (
    "benchmark",
    "build",
    "experience",
    "experience_probe",
    "holdout",
    "matches",
    "rank",
    "remote_probe",
    "retrieval_metrics",
    "sources",
    "task_probe",
)


def fingerprint() -> str:
    h = hashlib.sha256()
    for name in sorted(_PROTOCOL):
        h.update(name.encode() + b"\0")
        h.update(Path(__file__).with_name(f"{name}.py").read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def evaluate(folder: Path, groups: Mapping[str, Holdout]) -> dict[str, Report]:
    """One isolated index per gallery. Query or score metadata is never searchable."""
    gallery = next(iter(groups.values())).gallery
    if any(group.gallery != gallery for group in groups.values()):
        raise ValueError("Each index must cover an identical gallery")
    results: dict[str, Report] = {
        key: {"counts": split.counts, "metrics": None} for key, split in groups.items()
    }
    if not gallery or not any(split.queries for split in groups.values()):
        return results
    labels = frozenset(x.title for x in gallery)
    fixed = [e.title for e in gallery[:5]]
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        db = Path(tmp) / "gallery.sqlite"
        build_index(folder, (("gallery", "", e.duties, str(i)) for i, e in enumerate(gallery)), db)
        index = Index(db)
        cache: dict[str, dict[str, list[str]]] = {}
        for name, split in groups.items():
            if not split.queries:
                continue
            predicted: dict[str, list[list[str]]] = {
                method: [] for method in ("fixed", "bm25", "semantic", "hybrid")
            }
            for example in split.queries:
                if example.duties not in cache:
                    hits = index.compare(example.duties, ("gallery",), limit=5)
                    cache[example.duties] = {
                        key: [gallery[int(hit.requirement)].title for hit in rows]
                        for key, rows in hits.items()
                    }
                predicted["fixed"].append(fixed)
                for method, ranking in cache[example.duties].items():
                    predicted[method].append(ranking)
            results[name]["metrics"] = summarize(
                [q.title for q in split.queries], predicted, labels
            )
            if name != "onet":
                # Sensitivity to fragments left after removing a complete title.
                clean = [
                    i
                    for i, q in enumerate(split.queries)
                    if set(_terms(q.title)).isdisjoint(_terms(q.duties))
                ]
                results[name]["no_title_words"] = (
                    summarize(
                        [split.queries[i].title for i in clean],
                        {k: [v[i] for i in clean] for k, v in predicted.items()},
                        labels,
                    )
                    if clean
                    else None
                )
    return results


def measure(folder: Path) -> Report:
    protocol = fingerprint()
    prepare(folder, benchmark=True)
    raw = list(source_rows(folder, ("roles", "tech"), include_skills=False))
    results = {}
    for query, gallery in (("tech", "roles"), ("roles", "tech")):
        name = f"{query}_to_{gallery}"
        print(f"Checking {name} and its supported subset", file=sys.stderr, flush=True)
        groups = {
            name + suffix: select_holdout(
                raw,
                seed=SEED,
                query_source=query,
                gallery_source=gallery,
                supported_only=bool(suffix),
            )
            for suffix in ("", "_supported")
        }
        results.update(evaluate(folder, groups))
    print("Checking held-out occupational tasks", file=sys.stderr, flush=True)
    split = task_split(folder / "onet.zip")
    count = {**split.counts, "gallery_selected": len(split.gallery)}
    tasks = Holdout(
        tuple(Example(item.code, item.duties) for item in split.queries),
        tuple(Example(item.code, item.duties) for item in split.gallery),
        count,
    )
    results.update(evaluate(folder, {"onet": tasks}))
    print("Checking remote flags and experience boundaries", file=sys.stderr, flush=True)
    remote = remote_probe.probe(folder / "future.zip")
    experience = experience_probe.probe(folder / "tech.zip")
    prepare(folder, benchmark=True)
    if fingerprint() != protocol:
        raise ValueError("Discovery protocol changed during measurement")
    return {
        "protocol": protocol,
        "inputs": {name: item[1] for name, item in FILES.items()},
        "retrieval": results,
        "remote": remote,
        "experience": experience,
    }


def _read(root: Path) -> Report:
    report: Report = json.loads((root / "reports" / "report.json").read_text(encoding="utf8"))
    if report.get("protocol") != fingerprint() or report.get("inputs") != {
        name: item[1] for name, item in FILES.items()
    }:
        raise ValueError("Discovery protocol or input hashes have changed")
    return report


def publish(root: Path, report: Report) -> None:
    target = root / "reports" / "report.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    target.write_text(data, encoding="utf8", newline="\n")
    (root / "RESULTS.md").write_text(render(_read(root)), encoding="utf8", newline="\n")


def check(root: Path) -> None:
    if render(_read(root)) != (root / "RESULTS.md").read_text(encoding="utf8"):
        raise ValueError("RESULTS.md does not match the discovery report")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--run", action="store_true", help="Run on verified inputs and publish")
    choice.add_argument("--check", action="store_true", help="Check publication without datasets")
    choice.add_argument("--render", action="store_true", help="Regenerate text from saved results")
    args = parser.parse_args()
    settings = load_settings()
    root = settings.root / "experiments" / "discovery"
    if args.run:
        publish(root, measure(settings.data / "licensed" / "discovery"))
    elif args.render:
        publish(root, _read(root))
    check(root)
    print("Discovery report and generated results agree.")


if __name__ == "__main__":
    main()
