"""Independent checks of exact-title counts on invented rankings."""

from typing import cast

import pytest

from morning_read.discovery.retrieval_metrics import summarize


def _methods(result: dict[str, object]) -> dict[str, dict[str, object]]:
    return cast(dict[str, dict[str, object]], result["methods"])


def test_repeated_titles_reverse_macro_order_and_drive_paired_range() -> None:
    labels = ["A B", " a  b", "A\tB", "C", "D", "d"]
    gallery = frozenset({"a b", "C"})
    rankings = {
        "trial": [["a b"], ["A B"], ["a b"], [], ["C"], []],
        "ref": [[], ["C"], ["A B"], ["C"], [], ["a b"]],
    }
    result = summarize(labels, rankings, gallery, baseline="ref")
    assert (result["queries"], result["supported_queries"], result["distinct_titles"]) == (6, 4, 3)
    trial = _methods(result)["trial"]
    ref = _methods(result)["ref"]
    assert (trial["hit_at_5"], ref["hit_at_5"]) == (3 / 6, 2 / 6)
    assert (trial["macro_hit_at_5"], ref["macro_hit_at_5"]) == pytest.approx((1 / 3, 4 / 9))
    assert (trial["supported_hit_at_5"], ref["supported_hit_at_5"]) == (3 / 4, 2 / 4)
    assert trial["empty_queries"] == 2
    assert (trial["wins"], trial["losses"], trial["ties"]) == (2, 1, 3)
    # Drop all A B rows, then drop C. Dropping D gives an interior delta of 1/4.
    assert (trial["loo_delta_min"], trial["loo_delta_max"]) == pytest.approx((-1 / 3, 2 / 5))

    reverse = _methods(summarize(labels, rankings, gallery, baseline="trial"))["ref"]
    assert (reverse["wins"], reverse["losses"], reverse["ties"]) == (1, 2, 3)
    assert (reverse["loo_delta_min"], reverse["loo_delta_max"]) == pytest.approx((-2 / 5, 1 / 3))


def test_paired_ties_ignore_rank_differences_and_distinguish_empty_from_miss() -> None:
    methods = _methods(
        summarize(
            ["C#", "C", "D"],
            {
                "bm25": [["C#"], ["C#"], []],
                "trial": [["C", "C", "c#", "C#"], [], ["C"]],
            },
            frozenset({"C", "C#"}),
        )
    )
    assert methods["bm25"]["hit_at_1"] == 1 / 3
    trial = methods["trial"]
    assert trial["hit_at_1"] == 0
    assert trial["mrr_at_5"] == pytest.approx(1 / 9)
    assert trial["supported_hit_at_5"] == 1 / 2
    assert trial["empty_queries"] == 1
    assert (trial["wins"], trial["losses"], trial["ties"]) == (0, 0, 3)
    assert (trial["loo_delta_min"], trial["loo_delta_max"]) == (0, 0)


def test_unsupported_titles_still_define_leave_one_out_groups() -> None:
    result = summarize(["X", "Y"], {"bm25": [[], []], "trial": [[], []]}, frozenset())
    trial = _methods(result)["trial"]
    assert trial["supported_hit_at_5"] is None
    assert trial["macro_hit_at_5"] == trial["mrr_at_5"] == 0
    assert trial["empty_queries"] == trial["ties"] == 2
    assert (trial["loo_delta_min"], trial["loo_delta_max"]) == (0, 0)


def test_dropping_unsupported_title_sets_upper_bound() -> None:
    result = summarize(
        ["X", "Y", "Z"],
        {"bm25": [[], [], []], "trial": [["X"], ["Y"], []]},
        frozenset({"X", "Y"}),
    )
    trial = _methods(result)["trial"]
    assert (trial["loo_delta_min"], trial["loo_delta_max"]) == (1 / 2, 1)


@pytest.mark.parametrize("rows", [[["A"]], [["A"] * 5 + ["X"], []]])
def test_reject_missing_unsupported_row_or_invalid_sixth_rank(rows: list[list[str]]) -> None:
    with pytest.raises(ValueError):
        summarize(["A", "X"], {"bm25": [[], []], "trial": rows}, frozenset({"A"}))
