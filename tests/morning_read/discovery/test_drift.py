"""Two invented snapshots of a single feed, in preference order."""

from dataclasses import replace

import pytest

from morning_read.discovery.drift import HYBRID_TEXT, REMOTE_TEXT, Counts, Opening, replay

A = Opening("a", "remote", REMOTE_TEXT)
B = Opening("b", "hybrid", HYBRID_TEXT)
C = Opening("c", "remote", REMOTE_TEXT)
D = Opening("d", "remote", REMOTE_TEXT)
SWAPPED = (replace(B, tag="remote"), replace(A, tag="hybrid"))


def test_balanced_swap_survives_reordering_and_refill_cannot_hide_losses() -> None:
    result = replay([A, B, C, D], [*SWAPPED, C, D], limit=2)
    assert result.before_counts == result.after_counts == Counts(3, 1, 0)
    assert result.missing == ()
    assert result.conflicts == result.reversals == result.review == ("b", "a")
    assert result.previous == ("a", "c")
    assert result.proposed == ("b", "c")
    assert result.exposed == ("b",)
    assert result.kept == ("c",)
    assert result.lost == ("a",)
    assert result.replacements == ("d",)
    assert result.final == ("c", "d")
    assert result.empty == 0


def test_changed_policy_with_updated_text_is_accepted() -> None:
    current = [
        replace(A, tag="hybrid", text=HYBRID_TEXT),
        replace(B, tag="remote", text=REMOTE_TEXT),
    ]
    result = replay([A, B], current, limit=1)
    assert result.before_counts == result.after_counts
    assert result.reversals == result.conflicts == result.review == ()
    assert result.proposed == result.kept == result.final == ("b",)
    assert result.exposed == ()


def test_new_ids_old_conflicts_and_changed_prose_are_not_reversals() -> None:
    current = [replace(A, text=HYBRID_TEXT), replace(B, tag="remote"), replace(D, tag="hybrid")]
    result = replay([A, current[1], C], current)
    assert result.conflicts == result.review == ("a", "b", "d")
    assert result.reversals == ()
    assert result.exposed == ("a", "b")
    assert result.final == ()


def test_missing_tag_or_unclear_text_never_supplies_a_remote_refill() -> None:
    current = [
        replace(A, tag=None),
        replace(B, tag="other"),
        replace(C, text="Remote possible."),
        D,
    ]
    result = replay([A, B, C, D], current)
    assert result.after_counts == Counts(2, 0, 2)
    assert result.missing == ("a", "b")
    assert result.review == ("a", "b", "c")
    assert result.reversals == result.conflicts == result.exposed == ()
    assert result.proposed == ("c", "d")
    assert result.final == result.kept == ("d",)
    assert result.empty == 2


def test_all_tags_missing_does_not_resurrect_previous_choices() -> None:
    result = replay([A, B], [replace(A, tag=None), replace(B, tag=None)], limit=1)
    assert result.lost == ("a",)
    assert result.missing == result.review == ("a", "b")
    assert result.final == ()
    assert result.empty == 1


def test_keep_flexible_shortlist_even_with_disputed_tags() -> None:
    result = replay([A, B, C], [*SWAPPED, replace(C, tag=None)], remote_only=False)
    assert result.review == ("b", "a", "c")
    assert result.proposed == result.kept == result.final == ("b", "a", "c")
    assert result.exposed == result.lost == result.replacements == ()


def test_swaps_below_cutoff_do_not_imply_shortlist_impact() -> None:
    result = replay([C, A, B], [C, *SWAPPED], limit=1)
    assert result.reversals == ("b", "a")
    assert result.previous == result.final == ("c",)
    assert result.lost == result.exposed == result.replacements == ()


@pytest.mark.parametrize("invalid", [[A, A], [replace(A, id=" ")]])
def test_require_unambiguous_ids(invalid: list[Opening]) -> None:
    with pytest.raises(ValueError):
        replay(invalid, [])
    with pytest.raises(ValueError):
        replay([], invalid)


@pytest.mark.parametrize("limit", [0, -1, 4, True, 1.5])
def test_limit_is_one_to_three_whole_places(limit: int) -> None:
    with pytest.raises(ValueError):
        replay([], [], limit=limit)
