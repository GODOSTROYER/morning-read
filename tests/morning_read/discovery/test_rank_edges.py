"""Offline ranking checks with invented terms and tiny, fixed vectors."""

import sys
from pathlib import Path

import numpy as np
import pytest

from morning_read.discovery import rank


@pytest.mark.parametrize("missing", ["tokenizers", "safetensors.numpy"])
def test_builder_checks_optional_packages_before_loading_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setitem(sys.modules, missing, None)
    with pytest.raises(RuntimeError, match="Install tokenizers and safetensors"):
        rank.build_index(tmp_path, [], tmp_path / "index.sqlite")


@pytest.fixture
def index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> rank.Index:
    def embed(term: str) -> rank.Vector:
        return np.array([float(term in {"rivet", "bolt"}), 0], dtype=np.float32)

    monkeypatch.setattr(rank, "_embedder", lambda folder: embed)
    target = tmp_path / "index.sqlite"
    rows = [
        ("other", "", "rivet", "excluded"),
        ("shop", "", "bolt", "first"),
        ("shop", "", "bolt", "second"),
        ("shop", "", "inert", "rivet"),
    ]
    rank.build_index(tmp_path, rows, target)
    return rank.Index(target)


@pytest.mark.parametrize(
    ("text", "sources", "limit"),
    [
        ("bolt inert", ("shop", "other"), 3),
        ("bolt", ("shop", "shop", "absent"), 1),
        ("bolt", (), 2),
        ("bolt", ("shop",), 0),
        ("absent", ("shop",), 1),
    ],
)
def test_compare_matches_individual_searches(
    index: rank.Index, text: str, sources: tuple[str, ...], limit: int
) -> None:
    assert index.compare(text, sources, limit) == {
        method: index.search(text, method, sources, limit)
        for method in ("bm25", "semantic", "hybrid")
    }


def test_zero_lexical_hits_preserve_semantic_ties(index: rank.Index) -> None:
    results = index.compare("rivet", ("shop",))
    assert results["bm25"] == []
    assert (
        results["semantic"]
        == results["hybrid"]
        == [
            rank.Hit("shop", "", "bolt", "first", None, 1),
            rank.Hit("shop", "", "bolt", "second", None, 2),
        ]
    )


def test_zero_vector_only_contributes_a_literal_match(index: rank.Index) -> None:
    results = index.compare("inert", ("shop",))
    assert results["semantic"] == []
    assert results["hybrid"] == results["bm25"] == [rank.Hit("shop", "", "inert", "rivet", 1, None)]


def test_fusion_tie_across_methods_uses_input_order_even_at_limit(index: rank.Index) -> None:
    # Bolt ranks first only semantically. Inert ranks first only lexically.
    query = "inert rivet"
    hits = index.search(query, "hybrid", ("shop",))
    assert [h.requirement for h in hits] == ["first", "rivet", "second"]
    assert index.compare(query, ("shop",), 1)["hybrid"] == hits[:1]


def test_unknown_sources_must_not_alias_existing_sources(index: rank.Index) -> None:
    assert index.search("bolt", "hybrid", ("shop\0",)) == []
    assert index.search("first", "hybrid", ("shop",)) == []


def test_replaced_database_cannot_reuse_stale_source_filter(
    tmp_path: Path, index: rank.Index
) -> None:
    replacement = tmp_path / "replacement.sqlite"
    rank.build_index(tmp_path, [("other", "", "bolt", "")] * 4, replacement)
    replacement.replace(tmp_path / "index.sqlite")
    with pytest.raises(RuntimeError, match="reopen"):
        index.search("bolt", "hybrid", ("shop",))
