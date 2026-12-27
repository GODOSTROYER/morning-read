"""Independent source and title isolation checks with invented rows."""

from pathlib import Path

import numpy as np
import pytest

from morning_read.discovery import rank


@pytest.fixture
def fake_vectors(monkeypatch: pytest.MonkeyPatch) -> None:
    def embed(word: str) -> rank.Vector:
        axis = {"crane": 1, "lift": 1, "ground": -1}.get(word, 0)
        return np.array([axis, int(axis == 0)], dtype=np.float32)

    monkeypatch.setattr(rank, "_embedder", lambda folder: embed)


def test_filter_before_component_ranks_and_fuse_before_limit(
    fake_vectors: None, tmp_path: Path
) -> None:
    target = tmp_path / "review.sqlite"
    rows = [
        ("Shop", "", "crane", "excluded"),
        ("shop", "", "crane ground", "literal"),
        ("shop\0", "", "crane", "excluded"),
        ("yard", "", "lift", "related"),
        ("shop", "", "crane bolt bolt", "both"),
    ]
    rank.build_index(tmp_path, rows, target)
    index = rank.Index(target)
    sources = ("yard", "shop")
    # Neither component winner is the hybrid winner.
    expected = {
        "bm25": [rank.Hit("shop", "", "crane ground", "literal", 1, None)],
        "semantic": [rank.Hit("yard", "", "lift", "related", None, 1)],
        "hybrid": [rank.Hit("shop", "", "crane bolt bolt", "both", 2, 2)],
    }
    assert index.compare("crane", sources, 1) == expected
    for method, hits in expected.items():
        assert index.search("crane", method, sources, 1) == hits


def test_gallery_only_lookup_keys_do_not_enter_either_ranking(
    fake_vectors: None, tmp_path: Path
) -> None:
    target = tmp_path / "gallery.sqlite"
    # Deliberately collide lookup keys with the other row's duties.
    rows = [("lift", "", "ground", "crane"), ("lift", "", "crane", "ground")]
    rank.build_index(tmp_path, rows, target)
    index = rank.Index(target)
    labels = {"crane": "Inspector", "ground": "Rigger"}
    sources = ("lift",)
    for method, hits in index.compare("crane", sources).items():
        assert hits == [rank.Hit("lift", "", "crane", "ground", 1, 1)]
        assert labels[hits[0].requirement] == "Rigger"
        assert index.search("crane", method, sources) == hits
    # "lift" has the same vector as "crane" but occurs only as a source.
    assert index.compare("lift", sources) == {"bm25": [], "semantic": [], "hybrid": []}
