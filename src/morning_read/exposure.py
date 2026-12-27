"""Exposure limits and the slate: repeats, one job per company, three places, the panel cap.

Everything works on candidate rows: one row per person and opening still in play this morning.
A result depends on people and openings, never on the order of rows. Steps here come before the
gate and never see its threshold.
"""

from __future__ import annotations

import heapq
from collections.abc import Mapping
from typing import Final, get_args

import numpy as np
import numpy.typing as npt

from morning_read.schemas import PolicyExposure, Stage

Ints = npt.NDArray[np.int64]
Bools = npt.NDArray[np.bool_]
Floats = npt.NDArray[np.float64]
Ties = npt.NDArray[np.uint64]

STAGES: Final[tuple[Stage, ...]] = get_args(Stage)
CODE: Final[Mapping[Stage, int]] = {name: n for n, name in enumerate(STAGES)}
"""Stage name to its place in the order of ARCHITECTURE section 8."""


class SlateHistory:
    """When each opening last took a slate place for each person, and what was known then.

    Places count, not sends: a job that was slated and held is not slated again.
    """

    def __init__(self, people: int, openings: int) -> None:
        self._day = np.full((people, openings), -1_000_000, dtype=np.int64)
        self._content = np.full((people, openings), -1, dtype=np.int64)
        self._prefs = np.full((people, openings), -1, dtype=np.int64)

    def blocked(self, day: int, content: Ints, prefs: Ints, repeat_days: int) -> Bools:
        """`[people, openings]`: slated in the last `repeat_days` days, with nothing changed since.

        `content` numbers the version of each posting and `prefs` the preference state of each
        person. A new version or a new state makes the opening eligible again.
        """
        recent = day - self._day <= repeat_days
        same = (self._content == content[None, :]) & (self._prefs == prefs[:, None])
        return np.asarray(recent & same, dtype=np.bool_)

    def add(self, day: int, people: Ints, openings: Ints, content: Ints, prefs: Ints) -> None:
        self._day[people, openings] = day
        self._content[people, openings] = content[openings]
        self._prefs[people, openings] = prefs[people]


def in_order(person: Ints, risk: Floats, tie: Ties) -> Ints:
    """Rows sorted by person, then lowest risk, then tie hash."""
    return np.asarray(np.lexsort((tie, risk, person)), dtype=np.int64)


def allocate(
    person: Ints,
    opening: Ints,
    company: Ints,
    risk: Floats,
    tie: Ties,
    limits: PolicyExposure,
    size: int,
) -> tuple[Ints, npt.NDArray[np.int8]]:
    """Slate place of each row, 1 to `size` or 0 for none, and the stage each row reached.

    A row with a place has stage `gate_hold` for now: only the gate can say more.
    """
    place = np.zeros(len(person), dtype=np.int64)
    stage = np.full(len(person), CODE["below_slate"], dtype=np.int8)
    order = in_order(person, risk, tie)
    # Both numbers start at 0, so person and company fit in one.
    pair = person * (int(company.max(initial=0)) + 1) + company
    crowded = _rank(pair[order]) >= limits.per_company_per_morning
    stage[order[crowded]] = CODE["company_limit"]
    order = order[~crowded]
    if limits.panel_cap_per_opening is None:
        rank = _rank(person[order])
        won = rank < size
        place[order[won]] = rank[won] + 1
    else:
        rejected = _deferred_acceptance(
            person, opening, risk, tie, order, limits.panel_cap_per_opening, size, place
        )
        stage[rejected] = CODE["panel_cap"]
    stage[place > 0] = CODE["gate_hold"]
    return place, stage


def _rank(groups: Ints) -> Ints:
    """How many earlier rows share each row's group."""
    if not len(groups):
        return np.zeros(0, dtype=np.int64)
    by_group = np.argsort(groups, kind="stable")
    ordered = groups[by_group]
    starts = np.flatnonzero(np.r_[True, ordered[1:] != ordered[:-1]])
    counts = np.diff(np.r_[starts, len(groups)])
    rank = np.empty(len(groups), dtype=np.int64)
    rank[by_group] = np.arange(len(groups)) - np.repeat(starts, counts)
    return rank


def _deferred_acceptance(
    person: Ints,
    opening: Ints,
    risk: Floats,
    tie: Ties,
    order: Ints,
    cap: int,
    size: int,
    place: Ints,
) -> Ints:
    """People propose in their own order; each opening keeps its lowest-risk proposals.

    Fills `place` and returns the rejected rows. Both sides rank strictly, so the outcome is the
    same whichever person proposes first.
    """
    lists: dict[int, list[int]] = {}
    for row in order.tolist():
        lists.setdefault(int(person[row]), []).append(row)
    following = dict.fromkeys(lists, 0)
    kept: dict[int, list[tuple[float, int, int]]] = {}
    places: dict[int, set[int]] = {who: set() for who in lists}
    rejected: list[int] = []
    waiting = list(lists)
    while waiting:
        who = waiting.pop()
        while len(places[who]) < size and following[who] < len(lists[who]):
            row = lists[who][following[who]]
            following[who] += 1
            held = kept.setdefault(int(opening[row]), [])
            places[who].add(row)
            # Negated, so that the heap gives the highest risk first.
            heapq.heappush(held, (-float(risk[row]), -int(tie[row]), row))
            if len(held) > cap:
                out = heapq.heappop(held)[2]
                loser = int(person[out])
                places[loser].remove(out)
                rejected.append(out)
                if loser != who:
                    waiting.append(loser)
    for who, rows in places.items():
        ranked = [row for row in lists[who] if row in rows]
        place[ranked] = np.arange(1, len(ranked) + 1)
    return np.array(rejected, dtype=np.int64)
