"""Repeats, one job per company, three places and the panel cap."""

from __future__ import annotations

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from morning_read.exposure import CODE, SlateHistory, allocate
from morning_read.schemas import PolicyExposure


def limits(company: int = 1, cap: int | None = None) -> PolicyExposure:
    return PolicyExposure(
        repeat_days=14, per_company_per_morning=company, panel_cap_per_opening=cap
    )


@st.composite
def candidates(draw: st.DrawFn) -> dict[str, np.ndarray]:
    people, openings = draw(st.integers(1, 7)), draw(st.integers(1, 9))
    everything = [(p, o) for p in range(people) for o in range(openings)]
    kept = draw(st.lists(st.sampled_from(everything), unique=True, min_size=1))
    risk = draw(st.lists(st.integers(0, 4), min_size=len(kept), max_size=len(kept)))
    tie = draw(st.permutations(range(len(kept))))
    person, opening = np.array(kept).T
    return {
        "person": person, "opening": opening, "company": opening // 2,
        "risk": np.array(risk) / 4, "tie": np.array(tie, dtype=np.uint64),
    }  # fmt: skip


def as_dict(rows: dict[str, np.ndarray], values: np.ndarray) -> dict[tuple[int, int], int]:
    keys = zip(rows["person"].tolist(), rows["opening"].tolist(), strict=True)
    return dict(zip(keys, values.tolist(), strict=True))


@given(candidates(), st.integers(1, 3), st.integers(1, 2), st.sampled_from([None, 1, 2, 3]),
       st.randoms(use_true_random=False))  # fmt: skip
def test_limits_hold_and_row_order_changes_nothing(
    rows: dict[str, np.ndarray], size: int, company: int, cap: int | None, shuffle: object
) -> None:
    place, stage = allocate(**rows, limits=limits(company, cap), size=size)
    taken = place > 0
    assert ((stage == CODE["gate_hold"]) == taken).all()
    for person in set(rows["person"].tolist()):
        mine = taken & (rows["person"] == person)
        assert sorted(place[mine].tolist()) == list(range(1, int(mine.sum()) + 1))
        assert mine.sum() <= size
        assert np.bincount(rows["company"][mine], minlength=1).max() <= company
        ranked = rows["risk"][mine][np.argsort(place[mine])]
        assert (np.diff(ranked) >= 0).all()
    if cap is not None:
        assert np.bincount(rows["opening"][taken], minlength=1).max() <= cap
    order = list(range(len(place)))
    shuffle.shuffle(order)  # type: ignore[attr-defined]
    moved = {name: values[order] for name, values in rows.items()}
    again = allocate(**moved, limits=limits(company, cap), size=size)
    assert as_dict(moved, again[0]) == as_dict(rows, place)
    assert as_dict(moved, again[1]) == as_dict(rows, stage)


@given(candidates(), st.integers(1, 3))
def test_a_cap_nobody_reaches_changes_nothing(rows: dict[str, np.ndarray], size: int) -> None:
    free = allocate(**rows, limits=limits(), size=size)
    capped = allocate(**rows, limits=limits(cap=50), size=size)
    assert np.array_equal(free[0], capped[0]) and np.array_equal(free[1], capped[1])


@given(candidates(), st.integers(1, 3), st.integers(1, 2))
def test_the_capped_slate_is_stable(rows: dict[str, np.ndarray], size: int, cap: int) -> None:
    """Nobody would swap: a job a person prefers and did not get is full of lower risks."""
    place, stage = allocate(**rows, limits=limits(9, cap), size=size)
    key = list(zip(rows["risk"].tolist(), rows["tie"].tolist(), strict=True))
    for row in range(len(place)):
        if place[row]:
            continue
        mine = [
            r for r in range(len(place)) if place[r] and rows["person"][r] == rows["person"][row]
        ]
        would_like = len(mine) < size or any(key[r] > key[row] for r in mine)
        others = [
            r for r in range(len(place)) if place[r] and rows["opening"][r] == rows["opening"][row]
        ]
        if would_like:
            assert len(others) == cap and all(key[r] < key[row] for r in others)
            assert stage[row] == CODE["panel_cap"]


def test_repeats_lapse_and_a_change_makes_an_opening_new() -> None:
    history = SlateHistory(2, 2)
    content, prefs = np.array([0, 1]), np.array([0, 1])
    history.add(100, np.array([0]), np.array([1]), content, prefs)

    def blocked(day: int, repeat: int = 14, c: np.ndarray = content, p: np.ndarray = prefs) -> list:
        return np.argwhere(history.blocked(day, c, p, repeat)).tolist()

    assert blocked(101) == blocked(114) == blocked(101, repeat=1) == [[0, 1]]
    assert blocked(115) == blocked(102, repeat=1) == []
    assert blocked(101, c=np.array([0, 7])) == [] and blocked(101, p=np.array([5, 1])) == []


def test_no_candidates() -> None:
    none = np.zeros(0, dtype=np.int64)
    for cap in (None, 2):
        place, stage = allocate(
            none, none, none, none.astype(float), none.astype(np.uint64), limits(cap=cap), 3
        )
        assert len(place) == len(stage) == 0
