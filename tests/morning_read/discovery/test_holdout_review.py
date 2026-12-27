"""Independent split checks using invented rows and an exhaustive set oracle."""

from itertools import combinations

from morning_read.discovery.holdout import Example, clean_duties, near_duplicates, select_holdout


def test_all_subsets_against_exhaustive_jaccard() -> None:
    # Include reordered tokens, repeated words and unequal sizes in both directions.
    words = ["a", "b", "c", "d", "e", "f", "g", "h", "c++", "c#"]
    queries = [
        " ".join((*reversed(parts), parts[0]))
        for size in range(1, len(words) + 1)
        for parts in combinations(words, size)
    ]
    gallery = ["a", "a b c d", "b c f c++ c#", "b c d e f g h c++ c#"]
    targets = [set(text.split()) for text in gallery]
    expected = set()
    for query in queries:
        tokens = set(query.split())
        if any(5 * len(tokens & other) >= 4 * len(tokens | other) for other in targets):
            expected.add(query)
    assert near_duplicates(reversed(queries), iter(gallery)) == expected


def test_masking_leaves_no_newly_adjacent_title() -> None:
    assert clean_duties("Design Systems", "Design DESIGN-systems systems widgets") == "widgets"
    assert clean_duties("C# C#", "C# C# C# C++ C") == "c++ c"


def test_masking_to_a_placeholder_is_missing() -> None:
    rows = [("tech", "Builder", f"Builder {marker}", "") for marker in ("UNKNOWN", "N/A", "null")]
    split = select_holdout(rows, seed=17)
    assert split.counts["query_missing"] == 3
    assert not split.queries


def test_unsupported_after_conflict_is_distinct_from_missing() -> None:
    rows = [
        ("roles", "Painter", "painter uses brushes", ""),
        ("roles", "Artist", "artist uses brushes", ""),
        ("tech", "Painter", "mix paints", ""),
        ("onet", "Painter", "mix paints", ""),
        *(("tech", title, "mix paints", "") for title in ("UNKNOWN", " n/A ", "NaN", "---")),
    ]
    result = select_holdout(rows, seed=42)
    assert result.queries == (Example("painter", "mix paints"),)
    assert result.counts["query_missing"] == 4
    assert result.counts["gallery_conflict"] == 2
    supported = select_holdout(reversed(rows), seed=42, supported_only=True)
    assert not supported.gallery and not supported.queries
    assert supported.counts["query_unsupported"] == 1


def test_original_and_masked_copies_cannot_cross_sources() -> None:
    rows = [
        ("roles", "Builder", "Builder creates widgets", ""),
        ("roles", "Builder", "creates widgets", ""),
        ("tech", "Designer", "Builder creates widgets", ""),
        ("tech", "Tester", "Tester creates widgets", ""),
        ("tech", "Builder", "Sketch tools", ""),
    ]
    split = select_holdout(rows, seed=3)
    assert split == select_holdout(reversed(rows), seed=3)
    assert split.gallery == (Example("builder", "creates widgets"),)
    assert split.queries == (Example("builder", "sketch tools"),)
    assert split.counts["query_exact"] == 2


def test_removing_first_candidates_refills_cap_in_seed_order() -> None:
    rows = [("tech", "Inspector", f"check item code {i}", "") for i in range(1005)]
    first = select_holdout(rows, seed=17)
    exact, near = first.queries[:2]
    rows.extend(
        [
            ("roles", "Inspector", exact.duties, ""),
            ("roles", "Inspector", near.duties + " again", ""),
        ]
    )
    split = select_holdout(reversed(rows), seed=17)
    assert split == select_holdout(iter(rows), seed=17)
    assert split.queries[:-2] == first.queries[2:]
    assert len(split.queries) == 1000
    assert split.counts["query_exact"] == split.counts["query_near"] == 1
    assert split.counts["query_capped"] == 3
