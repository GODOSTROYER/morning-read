from hashlib import sha256

import pytest

from morning_read.discovery.holdout import Example, clean_duties, near_duplicates, select_holdout


def test_remove_complete_title_spans_only() -> None:
    assert (
        clean_duties(
            "C++ Engineer", "C++ Engineer. C# engineer, C engineer, C++-engineer! Engineers"
        )
        == "c# engineer c engineer engineers"
    )
    assert clean_duties("A A", "a a a learn") == "learn"
    assert clean_duties("Engineer", "Engineering teams") == "engineering teams"
    assert clean_duties("A B", "a a b b learn") == "learn"
    assert clean_duties("", "C++, C#") == "c++ c#"


def test_raw_duty_collision_cannot_be_hidden_by_masking() -> None:
    result = select_holdout(
        [
            ("tech", "Builder", "Builder creates widgets", ""),
            ("roles", "Designer", "Builder creates widgets", ""),
            ("roles", "Maker", "Maker creates maps", ""),
            ("roles", "Artist", "Maker creates maps", ""),
        ],
        seed=7,
    )
    assert result.queries == ()
    assert result.counts["query_exact"] == 1
    assert result.counts["gallery_conflict"] == 2


def test_filter_and_account_for_all_rows() -> None:
    rows = [
        ("tech", "  STRAẞE  C++ ", "Straße C++ Build Libraries!", ""),
        ("tech", "strasse c++", "Build,libraries.", "6"),
        ("tech", None, "missing label", ""),
        ("tech", "...", "missing label", ""),
        ("tech", "Maker", None, ""),
        ("tech", "Maker", " Maker! ", ""),
        ("tech", "Maker", " null ", ""),
        ("tech", "Maker", "design maps", ""),
        ("tech", "Draft", "design maps", ""),
        ("tech", "Maker", "design maps", ""),
        ("roles", "C#", "Build C# tools.", ""),
        ("roles", "c#", "Build-tools", ""),
        ("roles", "C++", "bind files", ""),
        ("roles", "C#", "bind files", ""),
        ("onet", "Other", "Build libraries", ""),
    ]
    result = select_holdout(iter(rows), seed=9)
    assert result == select_holdout(reversed(rows), seed=9)
    assert result.queries == (Example("strasse c++", "build libraries"),)
    assert result.gallery == (Example("c#", "build tools"),)
    assert result.counts == {
        "query_input": 10,
        "query_missing": 5,
        "query_conflict": 3,
        "query_duplicate": 1,
        "query_exact": 0,
        "query_near": 0,
        "query_unsupported": 0,
        "query_capped": 0,
        "query_selected": 1,
        "gallery_input": 4,
        "gallery_missing": 0,
        "gallery_conflict": 2,
        "gallery_duplicate": 1,
        "gallery_capped": 0,
        "gallery_selected": 1,
    }


def test_cross_source_exclusions_before_support() -> None:
    rows = [
        ("roles", "Writer", "Plan and check each line", ""),
        ("tech", "Writer", "Writer plan and check each line", ""),
        ("tech", "Editor", "check and each plan plan", ""),
        ("tech", "Editor", "plan each line", ""),
        ("tech", "Writer", "compose essays", ""),
    ]
    result = select_holdout(rows, seed=12)
    assert {q.duties for q in result.queries} == {"plan each line", "compose essays"}
    matched = select_holdout(rows, seed=12, supported_only=True)
    assert matched.gallery == result.gallery
    assert matched.queries == (Example("writer", "compose essays"),)
    for split in (result, matched):
        assert split.counts["query_exact"] == split.counts["query_near"] == 1
    assert matched.counts["query_unsupported"] == 1


def test_sparse_filter_uses_distinct_words_and_includes_boundary() -> None:
    queries = ["a b c d e", "a b c d e f", "a d a c b", "a b c d", "", "k"]
    assert near_duplicates(iter(queries), iter(["b a c d", ""])) == {
        "a b c d e",
        "a d a c b",
        "a b c d",
    }
    assert near_duplicates(["a b c d e f g h i"], ["a b c d e f g h j"]) == {"a b c d e f g h i"}


def test_caps_sample_duties_only_and_support_precedes_query_cap() -> None:
    rows = [("tech", "A", f"item {i}", "") for i in range(1001)]
    rows.append(("roles", "B", "answer", ""))
    first = select_holdout(rows, seed=7)
    duties = sorted((r[2] for r in rows[:-1]), key=lambda s: sha256(f"7\0{s}".encode()).digest())
    assert [q.duties for q in first.queries] == duties[:1000]
    assert first.counts["query_capped"] == 1
    rows = [(s, "B" if d == duties[-1] else t, d, r) for s, t, d, r in rows]
    assert select_holdout(reversed(rows), seed=7).queries == first.queries
    assert select_holdout(rows, seed=8).queries != first.queries
    matched = select_holdout(rows, seed=7, supported_only=True)
    assert matched.queries == (Example("b", duties[-1]),)
    assert matched.counts["query_capped"] == 0
    assert matched.counts["query_unsupported"] == 1000


def test_separate_sources_required() -> None:
    for name in ("roles", " "):
        with pytest.raises(ValueError):
            select_holdout([], seed=0, query_source=name)
