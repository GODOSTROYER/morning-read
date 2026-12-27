"""End-to-end transfer on invented inputs, with access to the exact rows the index receives."""

import json

import numpy as np
import pytest

from morning_read.discovery import benchmark, rank
from morning_read.discovery.holdout import Example, Holdout


def test_only_gallery_duties_reach_index_and_only_aggregates_leave(tmp_path, monkeypatch):
    gallery = (Example("hidden title", "join steel"), Example("other", "plant maize"))
    query = (Example("hidden title", "join red"), Example("missing", "void"))
    seen = []
    calls = []
    original = rank.build_index

    def watch(folder, rows, target):
        items = list(rows)
        seen.extend(items)
        assert target.parent.parent == tmp_path
        original(folder, items, target)

    def fake_embed(folder):
        def embed(word):
            calls.append(word)
            return np.array([float(word == "join"), float(word != "join")], dtype=np.float32)

        return embed

    monkeypatch.setattr(rank, "_embedder", fake_embed)
    monkeypatch.setattr(benchmark, "build_index", watch)
    split = Holdout(query, gallery, {"query_selected": 2})
    supported = Holdout(query[:1], gallery, {"query_selected": 1})
    scored = benchmark.evaluate(tmp_path, {"all": split, "supported": supported})
    assert [item[2] for item in seen] == ["join steel", "plant maize"]
    assert all(not item[1] and item[3].isdigit() for item in seen)
    assert not {"red", "hidden", "title", "other", "missing"} & set(calls)
    assert not list(tmp_path.iterdir())
    stage = scored["all"]
    assert stage["counts"] == split.counts
    assert stage["metrics"]["queries"] == 2
    assert stage["metrics"]["supported_queries"] == 1
    assert stage["metrics"]["methods"]["fixed"]["hit_at_5"] == 0.5
    assert stage["metrics"]["methods"]["fixed"]["empty_queries"] == 0
    for method in ("bm25", "semantic", "hybrid"):
        assert stage["metrics"]["methods"][method]["hit_at_5"] == 0.5
        assert stage["metrics"]["methods"][method]["empty_queries"] == 1
        assert scored["supported"]["metrics"]["methods"][method]["hit_at_5"] == 1
    encoded = json.dumps(scored)
    for forbidden in ("hidden title", "join steel", "plant maize", "join red", "void"):
        assert forbidden not in encoded


def test_empty_sample_is_reported_without_making_up_a_zero(tmp_path):
    assert benchmark.evaluate(tmp_path, {"all": Holdout((), (), {})}) == {
        "all": {"counts": {}, "metrics": None}
    }


def test_title_fragment_check_uses_the_same_rankings_and_keeps_unsupported(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "_embedder", lambda _: lambda word: np.ones(2, dtype=np.float32))
    queries = (
        Example("data lead", "data reports"),
        Example("data lead", "prepare reports"),
        Example("missing", "void"),
    )
    gallery = (Example("data lead", "prepare monthly reports"),)
    sample = benchmark.evaluate(tmp_path, {"all": Holdout(queries, gallery, {})})["all"]
    assert sample["metrics"]["queries"] == 3
    assert sample["no_title_words"]["queries"] == 2
    assert sample["no_title_words"]["supported_queries"] == 1
    assert sample["no_title_words"]["methods"]["bm25"]["hit_at_5"] == 0.5


def test_unequal_galleries_cannot_share_an_index(tmp_path):
    a, b = Example("a", "run"), Example("b", "stop")
    with pytest.raises(ValueError, match="gallery"):
        benchmark.evaluate(tmp_path, {"a": Holdout((a,), (b,), {}), "b": Holdout((b,), (a,), {})})


def test_corrupted_artifact_rejected_even_without_the_datasets(tmp_path):
    folder = tmp_path / "reports"
    folder.mkdir()
    (folder / "report.json").write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="protocol"):
        benchmark.check(tmp_path)


def test_fixed_control_checks_are_exposed(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "_embedder", lambda _: lambda w: np.ones(2, dtype=np.float32))
    split = Holdout((Example("title", "cotton"),), (Example("title", "cotton linen"),), {})
    scored = benchmark.evaluate(tmp_path, {"all": split})
    assert scored["all"]["metrics"]["methods"]["bm25"]["hit_at_1"] == 1
    rank_id = benchmark.fingerprint()
    assert len(rank_id) == 64 and int(rank_id, 16) > 0


def test_rebuild_and_detect_changed_output_on_a_small_report(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "_embedder", lambda _: lambda word: np.ones(2, dtype=np.float32))
    split = Holdout(
        (Example("label", "stars"),),
        (Example("label", "stars galaxy"),),
        {"gallery_selected": 1, "query_selected": 1},
    )
    sample = benchmark.evaluate(tmp_path, {"all": split})["all"]
    result = {
        "protocol": benchmark.fingerprint(),
        "inputs": {k: v[1] for k, v in benchmark.FILES.items()},
        "retrieval": {"tech_to_roles": sample, "onet": sample},
        "remote": dict(
            rows=4,
            queries=2,
            raw_slots=6,
            raw_violations=3,
            before_slots=4,
            after_slots=3,
            before_violations=0,
            after_violations=0,
            more=1,
            same=1,
            fewer=0,
            recovered=0,
            lost_slots=1,
            raw_unsafe_queries=1,
        ),
        "experience": dict(
            rows=4,
            at_checks=2,
            below_checks=2,
            ambiguous=1,
            missing=1,
            minimum_mismatches=0,
            at_mismatches=0,
            below_mismatches=0,
        ),
    }
    benchmark.publish(tmp_path, result)
    benchmark.check(tmp_path)
    md = tmp_path / "RESULTS.md"
    text = md.read_text(encoding="utf8")
    assert "100.0%" in text and "stars galaxy" not in text
    assert "O*NET" in text and "remote" in text.lower()
    md.write_text(text + "drift", encoding="utf8")
    with pytest.raises(ValueError, match="RESULTS"):
        benchmark.check(tmp_path)
