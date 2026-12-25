"""The in-memory index and the query subset of docs/ARCHITECTURE.md section 7."""

from __future__ import annotations

import math

import numpy as np
import pytest

from morning_read.search import Document, MemoryIndex, SearchIndex, tokens

DOCS = [
    Document("a", "Backend Engineer", "software", ("python", "kafka"), "Acme", "2026-12-01"),
    Document(
        "b", "Data Scientist", "data_ml", ("python", "machine learning"), "Bolt", "2026-12-10"
    ),
    Document("c", "Account Executive", "gtm", (), "Acme", "2026-12-20"),
]
INDEX: SearchIndex = MemoryIndex(DOCS)


def ids(query: dict[str, object], size: int = 10) -> list[str]:
    return [hit.opening_id for hit in INDEX.search(query, size)]


def match(**clause: str) -> dict[str, object]:
    return {"bool": {"must": {"match": clause}}}


def test_match_ranks_and_leaves_out_what_does_not_match() -> None:
    assert ids(match(skills="python kafka")) == ["a", "b"]
    assert ids(match(skills="python kafka"), size=1) == ["a"]
    assert ids(match(title="scientist")) == ["b"]
    assert ids(match(title="python")) == []
    both = [{"match": {"skills": "python"}}, {"match": {"title": "data"}}]
    assert ids({"bool": {"must": both}}) == ["b"]


def test_filters() -> None:
    def only(*clauses: object) -> list[str]:
        return ids({"bool": {"filter": list(clauses)}})

    acme = {"term": {"company": "Acme"}}
    assert only(acme) == ["a", "c"]
    assert only({"terms": {"role_family": ["gtm", "data_ml"]}}) == ["b", "c"]
    assert only({"term": {"skills": "machine learning"}}) == ["b"]
    assert only({"range": {"published_at": {"gte": "2026-12-10", "lt": "2026-12-20"}}}) == ["b"]
    assert only(acme, {"range": {"published_at": {"gt": "2026-12-01"}}}) == ["c"]


@pytest.mark.parametrize(
    "query",
    [
        {},
        {"match": {"title": "x"}},
        {"bool": {"should": []}},
        {"bool": {"must": {"match_phrase": {"title": "x"}}}},
        {"bool": {"must": {"match": {"title": {"query": "x"}}}}},
        {"bool": {"must": {"match": {"company": "x"}}}},
        {"bool": {"filter": {"range": {"published_at": {"around": "x"}}}}},
        {"bool": {"filter": {"exists": {"field": "title"}}}},
        {"bool": {"filter": {"term": {"salary": 3}}}},
    ],
)
def test_anything_outside_the_subset_is_refused(query: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        INDEX.search(query, 3)


def test_the_score_is_bm25() -> None:
    hit = INDEX.search(match(skills="kafka"), 1)[0]
    lengths = [len(tokens(" ".join(d.skills))) for d in DOCS]
    average = sum(lengths) / 3
    idf = math.log(1 + (3 - 1 + 0.5) / (1 + 0.5))
    expected = idf * 2.2 / (1 + 1.2 * (0.25 + 0.75 * lengths[0] / average))
    assert hit.score == pytest.approx(expected)


def test_scores_do_not_depend_on_who_else_is_scored() -> None:
    index = MemoryIndex(DOCS)
    both = index.scores([["python", "software"], ["gtm"]])
    assert np.array_equal(both[1:], index.scores([["gtm"]]))
    assert both[0].argmax() == 0 and both[0, 2] == 0


def test_an_empty_index() -> None:
    assert MemoryIndex([]).search(match(title="x"), 3) == []
