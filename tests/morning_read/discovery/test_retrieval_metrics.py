import json

import pytest

from morning_read.discovery.retrieval_metrics import summarize


def test_exact_title_hits_count_queries_including_empty_and_unsupported() -> None:
    result = summarize(
        ["Lab Tech", " LAB   TECH ", "Chef", "Clerk"],
        {
            "trial": [["chef", "lab tech", "lab tech"], [], ["Chef"], ["chef"]],
            "bm25": [[], ["Lab Tech"], [], []],
        },
        frozenset({"Lab Tech", "Chef"}),
    )
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["queries"] == 4
    assert result["distinct_titles"] == 3
    assert result["supported_queries"] == 3
    assert result["baseline"] == "bm25"
    assert result["methods"]["trial"] == {
        "hit_at_1": 1 / 4,
        "hit_at_5": 2 / 4,
        "mrr_at_5": (1 / 2 + 1) / 4,
        "macro_hit_at_5": (1 / 2 + 1 + 0) / 3,
        "supported_hit_at_5": 2 / 3,
        "empty_queries": 1,
        "wins": 2,
        "losses": 1,
        "ties": 1,
        "loo_delta_min": 0,
        "loo_delta_max": 1 / 2,
    }
    assert result["methods"]["bm25"]["ties"] == 4


def test_rank_five_counts_but_six_does_not_and_title_drop_can_flip_sign() -> None:
    fifth = ["C"] * 4 + ["C++"]
    sixth = ["C", *fifth]
    result = summarize(
        ["C++", "C"],
        {"ref": [sixth, ["C"]], "trial": [fifth, []]},
        frozenset({"C", "C++"}),
        baseline="ref",
    )
    trial = result["methods"]["trial"]
    assert result["methods"]["ref"]["mrr_at_5"] == 1 / 2
    assert trial["mrr_at_5"] == 1 / 10
    assert (trial["loo_delta_min"], trial["loo_delta_max"]) == (-1, 1)


def test_undefined_rates_and_title_drops_are_null() -> None:
    result = summarize(["A", "a"], {"bm25": [[], []]}, frozenset())
    metrics = result["methods"]["bm25"]
    assert metrics["hit_at_5"] == 0
    assert metrics["supported_hit_at_5"] is None
    assert metrics["loo_delta_min"] is metrics["loo_delta_max"] is None


@pytest.mark.parametrize(
    ("labels", "rows"),
    [
        ([], []),
        ([" "], [[]]),
        (["a"], []),
        (["a"], [[], []]),
        (["a"], ["a"]),
        (["a"], [["b"]]),
    ],
)
def test_reject_invalid_rows(labels, rows) -> None:
    with pytest.raises(ValueError):
        summarize(labels, {"bm25": rows}, frozenset({"a"}))


def test_reject_missing_baseline() -> None:
    with pytest.raises(ValueError):
        summarize(["a"], {"trial": [[]]}, frozenset())
