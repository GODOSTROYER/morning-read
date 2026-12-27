from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from morning_read.discovery import rank


@pytest.fixture
def index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> rank.Index:
    def vector(word: str) -> rank.Vector:
        return np.array(
            {"python": (1, 0), "scripting": (1, 0), "analytics": (1, 1)}.get(word, (0, 1)),
            dtype=np.float32,
        )

    monkeypatch.setattr(rank, "_embedder", lambda folder: vector)
    target = tmp_path / "jobs.sqlite"
    rows = [
        ("onet", "Python", "", ""),
        ("tech", "Scripting", "", ""),
        ("tech", "Python", "Develop software", "2 years"),
        ("tech", "Python", "Develop software", "3 years"),
        ("roles", "Engineer", "Maintain C++", "python"),
        ("roles", "Engineer", "Maintain C#", ""),
    ]
    rank.build_index(tmp_path, iter(rows), target)
    assert list(tmp_path.iterdir()) == [target]
    return rank.Index(target)


def test_rank_within_sources_and_preserve_duplicate_text(index: rank.Index) -> None:
    assert index.counts == {"tech": 3, "onet": 1, "roles": 2}
    lexical = index.search("PYTHON", "bm25", ("tech",))
    assert [(h.requirement, h.lexical_rank) for h in lexical] == [("2 years", 1), ("3 years", 2)]
    semantic = index.search("python", "semantic", ("tech",))
    assert semantic[0] == rank.Hit("tech", "Scripting", "", "", None, 1)
    assert [h.semantic_rank for h in semantic] == [1, 2, 3]
    # The first exact match ranks second semantically and beats the semantic-only hit.
    assert index.search("python", "hybrid", ("tech",), 1) == lexical[:1]
    assert index.search("python", "bm25", ("tech", "onet"))[0].source == "onet"
    assert not index.search("python", "bm25", ("roles",))


def test_fts_syntax_is_literal_and_skills_stay_distinct(index: rank.Index) -> None:
    for skill in ("C#", "C++"):
        hits = index.search(f'"*) OR NOT (title:{skill}', "bm25", ("roles",))
        assert [h.duties for h in hits] == [f"Maintain {skill}"]
    assert not index.search("python", "hybrid", ("tech' OR 1=1",))


@pytest.mark.parametrize("method", ["bm25", "semantic", "hybrid"])
def test_no_results(index: rank.Index, method: str) -> None:
    for query in ("", "*()", "qzxv", "x" * 10_000):
        assert index.search(query, method, ("tech",)) == []
    assert index.search("python", method, ()) == []
    assert index.search("python", method, ("tech",), 0) == []


def test_concurrent_readers(index: rank.Index) -> None:
    def find(source: str) -> str:
        return index.search("python", "hybrid", (source,))[0].source

    sources = ["tech", "onet"] * 5
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(find, sources)) == sources
