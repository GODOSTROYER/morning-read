"""Runs one policy over a panel for the five mornings (docs/ARCHITECTURE.md section 7).

Two stages. `run_slates` does steps 1 to 6: pool, repeats, checks, risk, one job per company,
and the slate. It has no threshold, so one result serves every threshold. `decide` does steps 7
and 8: SEND, ASK or HOLD, then the order shown. A place the gate holds stays empty.

`transforms` are for planted changes only. The four hooks run in a fixed order: fields, checks,
risk, and last the threshold.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any, Final

import numpy as np
import numpy.typing as npt

from morning_read import gate
from morning_read.checks import (
    CHECKS,
    DEPENDS,
    FAIL,
    PASS,
    UNKNOWN,
    Codes,
    behind,
    references,
)
from morning_read.exposure import (
    CODE,
    STAGES,
    Bools,
    Floats,
    Ints,
    SlateHistory,
    Ties,
    allocate,
    in_order,
)
from morning_read.hashing import canonical_json, hash_json, number
from morning_read.risk import DIGITS, FEATURES, RiskModel
from morning_read.schemas import (
    CANARIES,
    CheckName,
    CheckResult,
    DecisionEvent,
    LabelSource,
    Policy,
    PrefEvent,
    RiskScore,
    Stage,
)
from morning_read.world import Corpus, FieldsHook, Scene, View, make_panel

__all__ = [
    "CODE", "GRID", "PLAIN", "STAGES", "ChecksSeen", "Ledger", "RiskSeen", "Run", "Scene", "Slates",
    "TrainingSet", "Transforms", "answer_changes_list", "change_key", "decide", "each_check", "each_risk",
    "held_at_random",
    "ledger", "losses", "permissive", "run", "run_slates", "training_set",
]  # fmt: skip

SLOTS: Final = 3
GRID: Final = gate.GRID
"""The thresholds that a calibration chooses from."""
ASK_AGAIN_DAYS: Final = 7
NEXT_SURVIVORS: Final = 20
Stages = npt.NDArray[np.int8]


# --------------------------------------------------------------------------------------
# Transforms
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class ChecksSeen:
    """What the `checks` hook receives: `[rows, openings]` codes for each check.

    Codes are `checks.PASS`, `FAIL`, `UNKNOWN` and `DEPENDS`. The arrays are copies.
    `person_ids[row]` names the person of each row; a person has more than one row only if their
    preferences changed during the week.
    """

    codes: dict[CheckName, Codes]
    person_ids: tuple[str, ...]
    opening_ids: tuple[str, ...]


@dataclass(frozen=True, eq=False)
class RiskSeen:
    """What the `risk` hook receives for one morning: one entry per scored pair.

    `person` and `opening` point into `person_ids` and `opening_ids`. `pool` marks the openings
    live this morning, and `ages` gives days since publication for every opening.
    """

    morning: int
    risk: Floats
    person: Ints
    opening: Ints
    person_ids: tuple[str, ...]
    opening_ids: tuple[str, ...]
    pool: Bools
    ages: Floats


@dataclass(frozen=True, eq=False)
class Transforms:
    """The four named hooks. `name` goes into the run id, so a planted run is never mistaken
    for the policy it was planted in."""

    name: str
    fields: FieldsHook | None = None
    checks: Callable[[ChecksSeen], Mapping[CheckName, Codes]] | None = None
    risk: Callable[[RiskSeen], Floats] | None = None
    lambda_override: Callable[[float | None], float | None] | None = None


PLAIN: Final = Transforms("none")
_NAMES: Final = {PASS: "pass", FAIL: "fail", UNKNOWN: "unknown", DEPENDS: "unknown"}


def each_check(
    change: Callable[[dict[CheckName, str], str, str], Mapping[CheckName, str]],
) -> Callable[[ChecksSeen], dict[CheckName, Codes]]:
    """A `checks` hook from a function of one pair: `(results, person_id, opening_id)`, with
    results as `pass`, `fail` or `unknown`. Slower than working on the arrays."""
    values = {"pass": PASS, "fail": FAIL, "unknown": UNKNOWN}

    def hook(seen: ChecksSeen) -> dict[CheckName, Codes]:
        for row, person_id in enumerate(seen.person_ids):
            for column, opening_id in enumerate(seen.opening_ids):
                before = {n: _NAMES[int(codes[row, column])] for n, codes in seen.codes.items()}
                for name, result in change(dict(before), person_id, opening_id).items():
                    if result != before[name]:
                        seen.codes[name][row, column] = values[result]
        return seen.codes

    return hook


def each_risk(change: Callable[[float, str, str, Bools], float]) -> Callable[[RiskSeen], Floats]:
    """A `risk` hook from a function of one pair: `(risk, person_id, opening_id, pool)`."""

    def hook(seen: RiskSeen) -> Floats:
        rows = zip(seen.risk.tolist(), seen.person.tolist(), seen.opening.tolist(), strict=True)
        return np.array(
            [change(r, seen.person_ids[p], seen.opening_ids[o], seen.pool) for r, p, o in rows],
            dtype=np.float64,
        )

    return hook


# --------------------------------------------------------------------------------------
# Steps 1 to 6: the slate. Nothing here knows the threshold.
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class _Pairs:
    """Every person and opening with no failed check, for each view of the person."""

    view: Ints
    person: Ints
    opening: Ints
    n_unknown: Ints
    lone: Ints
    """The position in `CHECKS` of the only unknown check, or -1."""
    held: Bools
    """Set aside by an `on_unknown: hold` rule or an unconfirmed change."""
    columns: Mapping[str, Floats]


@dataclass(frozen=True, eq=False)
class _Morning:
    """The candidates of one morning, best first within each person, held ones included."""

    pair: Ints
    person: Ints
    opening: Ints
    risk: Floats
    if_answered: Floats
    tie: Ties
    held: Bools
    n_unknown: Ints
    lone: Ints


@dataclass(frozen=True, eq=False)
class Slates:
    """Three places per person per morning, and how far every opening got before the gate."""

    scene: Scene
    policy: Policy
    model: RiskModel
    transforms: Transforms
    openings: Ints
    """`[people, mornings, 3]`: position in `corpus.openings`, or -1 for an empty place."""
    risks: Floats
    """The same shape, NaN for an empty place: what `gate.choose_lambda` takes."""
    stage: Stages
    """`[people, mornings, openings]`: codes of `exposure.STAGES`. A place is `gate_hold`."""
    codes: Mapping[CheckName, Codes]
    """`[views, openings]`, after the `checks` hook."""
    pairs: _Pairs
    mornings: tuple[_Morning, ...]
    places: tuple[Ints, ...]
    """For each morning, the slate place of each candidate, or 0."""

    def lookup(self, table: npt.NDArray[Any], empty: Any = 0) -> npt.NDArray[Any]:
        """The value of a `[people, openings]` table in each slate place, `empty` elsewhere.

        With labels, `lookup(bad)` is the second argument of `gate.choose_lambda`.
        """
        people = np.arange(len(self.openings))[:, None, None]
        filled = self.openings >= 0
        return np.where(filled, table[people, np.maximum(self.openings, 0)], empty)

    def feature(self, name: str) -> Floats:
        """One risk feature in each slate place, NaN for an empty one."""
        found = np.full(self.openings.shape, np.nan)
        for m, (rows, place) in enumerate(zip(self.mornings, self.places, strict=True)):
            slated = place > 0
            values = _columns(self.scene, self.pairs, rows.pair[slated], m)[name]
            found[rows.person[slated], m, place[slated] - 1] = values
        return found


def run_slates(
    scene: Scene, policy: Policy, model: RiskModel, transforms: Transforms = PLAIN
) -> Slates:
    if policy.risk_model != model.name:
        raise ValueError(f"policy {policy.id} asks for {policy.risk_model}, not {model.name}")
    if transforms.fields is not None:
        scene = scene.with_fields(transforms.fields)
    corpus, panel = scene.corpus, scene.panel
    codes = _checked(scene, policy, transforms)
    pairs = _pairs(scene, policy, codes)

    shape = (len(panel.person_ids), len(corpus.dates))
    slate = np.full((*shape, SLOTS), -1, dtype=np.int64)
    risks = np.full((*shape, SLOTS), np.nan)
    stage = np.zeros((*shape, len(corpus.openings)), dtype=np.int8)
    history = SlateHistory(shape[0], len(corpus.openings))
    mornings, places = [], []
    for morning, day in enumerate(corpus.days.tolist()):
        live = corpus.live[morning]  # step 1
        view_now = panel.view_of[:, morning]
        repeats = live & history.blocked(  # step 2
            day, corpus.content_of, view_now, policy.exposure.repeat_days
        )
        reached = stage[:, morning]
        reached[:, live] = CODE["check_fail"]  # step 3, until a pair turns out to have passed
        reached[repeats] = CODE["repeat"]
        here = live[pairs.opening] & (view_now[pairs.person] == pairs.view)
        chosen = np.flatnonzero(here & ~repeats[pairs.person, pairs.opening])
        rows = _scored(scene, policy, model, transforms, pairs, chosen, morning)  # step 4
        place, got = _allocated(corpus, policy, rows)  # steps 5 and 6
        reached[rows.person, rows.opening] = got
        taken = place > 0
        who, what = rows.person[taken], rows.opening[taken]
        slate[who, morning, place[taken] - 1] = what
        risks[who, morning, place[taken] - 1] = rows.risk[taken]
        history.add(day, who, what, corpus.content_of, view_now)
        mornings.append(rows)
        places.append(place)
    return Slates(
        scene, policy, model, transforms, slate, risks, stage, codes, pairs,
        tuple(mornings), tuple(places),
    )  # fmt: skip


def _checked(scene: Scene, policy: Policy, transforms: Transforms) -> dict[CheckName, Codes]:
    return _hooked(scene, scene.check_codes(policy), transforms)


def _hooked(
    scene: Scene, codes: dict[CheckName, Codes], transforms: Transforms
) -> dict[CheckName, Codes]:
    if transforms.checks is None:
        return codes
    people = tuple(view.person_id for view in scene.panel.views)
    copies = {name: table.copy() for name, table in codes.items()}
    changed = dict(transforms.checks(ChecksSeen(copies, people, scene.corpus.opening_ids)))
    for name in CHECKS:
        table = np.asarray(changed[name], dtype=np.int8)
        if table.shape != codes[name].shape or not np.isin(table, tuple(_NAMES)).all():
            raise ValueError(f"the checks hook returned something else for {name}")
        changed[name] = table
    return changed


_COUNTED: Final[tuple[CheckName, ...]] = ("pay", "work_mode", "experience")
"""The checks whose unknowns have a risk feature of their own."""


def _pairs(scene: Scene, policy: Policy, codes: Mapping[CheckName, Codes]) -> _Pairs:
    failed = np.logical_or.reduce([codes[name] == FAIL for name in CHECKS])
    view, opening = np.nonzero(~failed)
    found = np.stack([codes[name][view, opening] for name in CHECKS])
    unknown = found >= UNKNOWN
    n_unknown = unknown.sum(axis=0)
    holds = np.array([getattr(policy.checks, name).on_unknown == "hold" for name in CHECKS])
    held = ((unknown & holds[:, None]) | (found == DEPENDS)).any(axis=0)
    lone = np.where(n_unknown == 1, unknown.argmax(axis=0), -1)
    columns = scene.pair_columns(view, opening) | {
        "n_unknown": n_unknown.astype(np.float64),
        **{f"unknown_{n}": unknown[CHECKS.index(n)].astype(np.float64) for n in _COUNTED},
    }
    person = scene.panel.view_person[view]
    return _Pairs(view, person, opening, n_unknown, lone, held, columns)


def _columns(scene: Scene, pairs: _Pairs, rows: Ints, morning: int) -> dict[str, Floats]:
    """Every risk feature for some pairs on one morning, counted from 0."""
    view, opening = pairs.view[rows], pairs.opening[rows]
    return {name: column[rows] for name, column in pairs.columns.items()} | {
        "bm25_percentile": scene.bm25_percentile(morning, view, opening),
        "posting_age_days": scene.corpus.ages[morning, opening],
    }


def _scored(
    scene: Scene,
    policy: Policy,
    model: RiskModel,
    transforms: Transforms,
    pairs: _Pairs,
    rows: Ints,
    morning: int,
) -> _Morning:
    columns = _columns(scene, pairs, rows, morning)
    one = pairs.n_unknown[rows] == 1
    answered = columns | {
        name: np.where(one, 0.0, columns[name])
        for name in ("n_unknown", *(f"unknown_{check}" for check in _COUNTED))
    }
    risk, if_answered = model.score(columns), model.score(answered)
    person, opening, held = pairs.person[rows], pairs.opening[rows], pairs.held[rows]
    if transforms.risk is not None:
        # The slate comes from the first call, which sees only the openings that were scored.
        # The second also sees the ones a question could bring back.
        hooked = [(risk, ~held), (if_answered, ~held | one)]
        risk, if_answered = (
            _changed(transforms.risk, scene, morning, person, opening, values, where)
            for values, where in hooked
        )
    tie = scene.ties(policy.tie_seed, person, opening)
    order = in_order(person, risk, tie)
    return _Morning(
        rows[order], person[order], opening[order], risk[order], if_answered[order], tie[order],
        held[order], pairs.n_unknown[rows][order], pairs.lone[rows][order],
    )  # fmt: skip


def _changed(
    hook: Callable[[RiskSeen], Floats],
    scene: Scene,
    morning: int,
    person: Ints,
    opening: Ints,
    values: Floats,
    where: Bools,
) -> Floats:
    corpus = scene.corpus
    seen = RiskSeen(
        morning + 1, values[where], person[where], opening[where], scene.panel.person_ids,
        corpus.opening_ids, corpus.live[morning].copy(), corpus.ages[morning].copy(),
    )  # fmt: skip
    new = np.asarray(hook(seen), dtype=np.float64)
    if new.shape != (int(where.sum()),) or not np.isfinite(new).all():
        raise ValueError("the risk hook must return one finite number per pair")
    out = values.copy()
    out[where] = np.round(np.clip(new, 0.0, 1.0), DIGITS)
    return out


def _allocated(corpus: Corpus, policy: Policy, rows: _Morning) -> tuple[Ints, Stages]:
    place = np.zeros(len(rows.person), dtype=np.int64)
    stage = np.full(len(rows.person), CODE["unknown_hold"], dtype=np.int8)
    free = ~rows.held
    place[free], stage[free] = allocate(
        rows.person[free], rows.opening[free], corpus.company_of[rows.opening[free]],
        rows.risk[free], rows.tie[free], policy.exposure, policy.slate_size,
    )  # fmt: skip
    return place, stage


# --------------------------------------------------------------------------------------
# Steps 7 and 8: the gate and the order shown
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Run:
    """One policy at one threshold."""

    slates: Slates
    lam: float | None
    """The threshold used, after any override. None holds everything."""
    seed: int
    sent: Bools
    """`[people, mornings, 3]`, by slate place."""
    withheld: Bools
    """Passed the gate and was withheld at random. Only when `withhold_epsilon` is above 0."""
    ask_row: Ints
    """`[people, mornings]`: the row of `slates.mornings` asked about, or -1."""
    changes_asked: Mapping[tuple[int, int], PrefEvent]
    """By person and morning, both from 0: the unconfirmed change asked about. Use
    `change_question`."""

    def change_question(self, person_id: str, morning: int) -> PrefEvent | None:
        """The unconfirmed change that this morning's question (1 to 5) is about, or None.

        Set for a job that waits for the change (`ask_change:...` in the ledger), and also when no
        single job can be asked about but the answer would alter today's list. A change is asked
        about once in 7 days, however many jobs wait for it.
        """
        return self.changes_asked.get((self.slates.scene.panel.index_of[person_id], morning - 1))

    @cached_property
    def shown(self) -> Ints:
        """`[people, mornings, 3]`: the position in which each sent job is shown, else 0."""
        scene, places = self.slates.scene, np.zeros(self.sent.shape, dtype=np.int64)
        for p, m in np.argwhere(self.sent.any(axis=2)).tolist():
            slots = np.flatnonzero(self.sent[p, m]).tolist()
            keys = [
                number(
                    "order", self.seed, scene.corpus.dates[m], scene.panel.person_ids[p],
                    scene.corpus.opening_ids[int(self.slates.openings[p, m, slot])],
                )
                for slot in slots
            ]  # fmt: skip
            for position, (_, slot) in enumerate(sorted(zip(keys, slots, strict=True)), 1):
                places[p, m, slot] = position
        return places

    @cached_property
    def stage(self) -> Stages:
        """`[people, mornings, openings]`: where each opening ended each morning."""
        stage = self.slates.stage.copy()
        who, morning, slot = np.nonzero(self.sent)
        stage[who, morning, self.slates.openings[who, morning, slot]] = CODE["sent"]
        for m, rows in enumerate(self.slates.mornings):
            asked = self.ask_row[:, m]
            asked = asked[asked >= 0]
            asked = asked[~rows.held[asked]]  # a set-aside opening keeps its stage
            stage[rows.person[asked], m, rows.opening[asked]] = CODE["gate_ask"]
        return stage

    @cached_property
    def week_stage(self) -> Stages:
        """`[people, openings]`: the furthest stage each opening reached in the week.

        `sent` if it was sent on any morning. Otherwise a job slated and held on Monday counts as
        held, not as the repeat it was from Tuesday on.
        """
        return np.asarray(self.stage.max(axis=1), dtype=np.int8)

    @cached_property
    def first_sent(self) -> Ints:
        """`[people, openings]`: the first morning it was sent, from 0, or -1."""
        shape = (len(self.sent), len(self.slates.scene.corpus.openings))
        first = np.full(shape, -1, dtype=np.int64)
        for m in reversed(range(self.sent.shape[1])):
            who, slot = np.nonzero(self.sent[:, m])
            first[who, self.slates.openings[who, m, slot]] = m
        return first

    @cached_property
    def policy_hash(self) -> str:
        return hash_json(self.slates.policy.row())

    @cached_property
    def input_hash(self) -> str:
        """Everything a run is made from, apart from its policy, threshold and seed."""
        scene = self.slates.scene
        parts = [scene.corpus.input_hash, scene.panel.input_hash, self.slates.model.to_json()]
        return hash_json([*parts, self.slates.transforms.name])

    def run_id(self, label_source: LabelSource) -> str:
        parts = [self.input_hash, self.policy_hash, self.lam, label_source, self.seed]
        return f"{self.slates.policy.id}-{hash_json(parts).removeprefix('sha256:')[:16]}"


def decide(slates: Slates, lam: float | None, *, seed: int) -> Run:
    """Apply a threshold. `lam` is the chosen one; the last hook may still replace it."""
    if slates.transforms.lambda_override is not None:
        lam = slates.transforms.lambda_override(lam)
    allowed = gate.passes(slates.risks, lam)
    waiting = _Waiting(slates, lam, allowed)
    memory = _Memory(slates)
    withheld = held_at_random(slates, allowed)
    asks = np.full(slates.openings.shape[:2], -1, dtype=np.int64)
    for m, (rows, place) in enumerate(zip(slates.mornings, slates.places, strict=True)):
        action = gate.decide(rows.risk, rows.if_answered, rows.n_unknown, place > 0, lam)
        # Only a place in the slate, or an opening set aside for an unknown, may be asked about.
        worth = np.flatnonzero((action == gate.ASK) & ((place > 0) | rows.held))
        room = _Room(slates, rows, place)
        worth = worth[room.possible(worth)]
        worth = worth[np.array([memory.fresh(m, row) for row in worth.tolist()], dtype=np.bool_)]
        worth = worth[waiting.worth_asking(m, worth)]
        while True:
            chosen = worth[
                gate.one_question(rows.person[worth], rows.if_answered[worth], rows.tie[worth])
            ]
            none = [row for row in chosen.tolist() if not room.certain(row)]
            if not none:
                break
            worth = worth[~np.isin(worth, none)]
        asks[rows.person[chosen], m] = chosen
        for row in chosen.tolist():
            memory.ask(m, row)
        for person in np.flatnonzero(asks[:, m] < 0).tolist():
            if memory.unasked(m, person):
                change = memory.oldest_new(m, person, waiting.changes(person, m))
                if change is not None:
                    memory.ask_change(m, person, change)
    return Run(slates, lam, seed, allowed & ~withheld, withheld, asks, memory.changes)


class _Room:
    """Whether a job would also get a place that morning if its one unknown were answered.

    One in the slate keeps its place, because the answer only lowers its risk. One set aside joins
    the others at the risk it would then have, and the places are given out again. Without a cap
    on people per job `possible` settles that. With one, `certain` has the last word.
    """

    def __init__(self, slates: Slates, rows: _Morning, place: Ints) -> None:
        self._slates, self._rows, self._place = slates, rows, place
        self._company = slates.scene.corpus.company_of
        self._limits = slates.policy.exposure
        self._sure: dict[int, bool] = {}
        won = np.flatnonzero(place > 0)
        self._won = np.full((len(slates.openings), slates.policy.slate_size), -1, dtype=np.int64)
        self._won[rows.person[won], place[won] - 1] = won
        self._people = np.bincount(rows.opening[won], minlength=len(self._company))

    def possible(self, at: Ints) -> Bools:
        """False where the places ahead of the job are taken, whoever else it goes to."""
        rows = self._rows
        won = self._won[rows.person[at]]
        risk, tie = rows.if_answered[at][:, None], rows.tie[at][:, None]
        ahead = (won >= 0) & (
            (rows.risk[won] < risk) | ((rows.risk[won] == risk) & (rows.tie[won] < tie))
        )
        company = self._company[rows.opening]
        same = ahead & (company[won] == company[at][:, None])
        free = ahead.sum(axis=1) < self._slates.policy.slate_size
        free &= same.sum(axis=1) < self._limits.per_company_per_morning
        return np.asarray((self._place[at] > 0) | free, dtype=np.bool_)

    def certain(self, row: int) -> bool:
        cap = self._limits.panel_cap_per_opening
        if cap is None or self._place[row] > 0:
            return True
        if row not in self._sure:
            self._sure[row] = self._given_out_again(row, cap)
        return self._sure[row]

    def _company_ahead(self, row: int) -> bool:
        """Whether the person has enough better jobs at the company, given to them or not."""
        rows, person = self._rows, self._rows.person[row]
        near = slice(*np.searchsorted(rows.person, [person, person + 1]).tolist())
        risk, tie = rows.risk[near], rows.tie[near]
        same = self._company[rows.opening[near]] == self._company[rows.opening[row]]
        answered = rows.if_answered[row]
        order = (risk < answered) | ((risk == answered) & (tie < rows.tie[row]))
        return int((same & order & ~rows.held[near]).sum()) >= self._limits.per_company_per_morning

    def _given_out_again(self, row: int, cap: int) -> bool:
        rows, opening, answered = self._rows, self._rows.opening[row], self._rows.if_answered[row]
        if self._people[opening] >= cap:
            taken = (rows.opening == opening) & (self._place > 0)
            if rows.risk[taken].max() < answered:
                return False  # the job already went to people it fits better
        elif not self._company_ahead(row):
            return True  # the job has room, and one more offer costs nobody else a place at it
        risk, held = rows.risk.copy(), rows.held.copy()
        risk[row], held[row] = answered, False
        again = replace(rows, risk=risk, held=held)
        return bool(_allocated(self._slates.scene.corpus, self._slates.policy, again)[0][row] > 0)


def change_key(person_id: str, change: PrefEvent) -> tuple[str, str, str, str]:
    """What makes two questions about an unconfirmed change the same one: the person, and what
    would change. Saying the same maybe again gives a new event and no new question."""
    return person_id, change.field, change.op, canonical_json(change.row()["value"])


class _Memory:
    """What was asked in the last 7 days.

    A question about a job is the person, the opening and the check. One about an unconfirmed
    change is the person and the change, because its answer is the same for every job.
    """

    def __init__(self, slates: Slates) -> None:
        self._slates = slates
        self._panel = slates.scene.panel
        self._days = slates.scene.corpus.days.tolist()
        self._asked: dict[tuple[object, ...], int] = {}
        self.changes: dict[tuple[int, int], PrefEvent] = {}

    def fresh(self, morning: int, row: int) -> bool:
        waits, change = self._change_behind(morning, row)
        if waits:
            return change is not None
        return self._is_new(morning, self._job_key(morning, row))

    def ask(self, morning: int, row: int) -> None:
        change = self._change_behind(morning, row)[1]
        if change is None:
            self._asked[self._job_key(morning, row)] = self._days[morning]
        else:
            self.ask_change(morning, int(self._slates.mornings[morning].person[row]), change)

    def ask_change(self, morning: int, person: int, change: PrefEvent) -> None:
        self._asked[change_key(self._panel.person_ids[person], change)] = self._days[morning]
        self.changes[person, morning] = change

    def unasked(self, morning: int, person: int) -> bool:
        """Whether some unconfirmed change of the person was not asked about lately."""
        view = self._panel.views[int(self._panel.view_of[person, morning])]
        return self.oldest_new(morning, person, view.pending) is not None

    def oldest_new(
        self, morning: int, person: int, changes: Iterable[PrefEvent]
    ) -> PrefEvent | None:
        person_id = self._panel.person_ids[person]
        new = (c for c in changes if self._is_new(morning, change_key(person_id, c)))
        return next(new, None)

    def _is_new(self, morning: int, key: tuple[object, ...]) -> bool:
        day = self._asked.get(key)
        return day is None or self._days[morning] - day >= ASK_AGAIN_DAYS

    def _job_key(self, morning: int, row: int) -> tuple[object, ...]:
        rows = self._slates.mornings[morning]
        return int(rows.person[row]), int(rows.opening[row]), int(rows.lone[row])

    def _change_behind(self, morning: int, row: int) -> tuple[bool, PrefEvent | None]:
        """(whether the job waits for a change, the change to ask about)."""
        slates, rows = self._slates, self._slates.mornings[morning]
        name, opening = CHECKS[int(rows.lone[row])], int(rows.opening[row])
        v = int(slates.pairs.view[rows.pair[row]])
        if slates.codes[name][v, opening] != DEPENDS:
            return False, None
        view, corpus = self._panel.views[v], slates.scene.corpus
        changes = behind(
            name, corpus.postings[opening], view.readings, slates.policy, corpus.resolve,
            view.pending,
        )  # fmt: skip
        return True, self.oldest_new(morning, int(rows.person[row]), changes or view.pending)


def held_at_random(slates: Slates, allowed: Bools) -> Bools:
    """Which allowed places the policy withholds. The draw does not depend on the threshold."""
    share = slates.policy.explore.withhold_epsilon
    out = np.zeros(allowed.shape, dtype=np.bool_)
    if share > 0:
        scene = slates.scene
        for p, m, slot in np.argwhere(allowed).tolist():
            draw = number(
                "withhold", slates.policy.tie_seed, scene.corpus.dates[m],
                scene.panel.person_ids[p],
                scene.corpus.opening_ids[int(slates.openings[p, m, slot])],
            )  # fmt: skip
            out[p, m, slot] = draw / 2**64 < share
    return out


def run(
    scene: Scene,
    policy: Policy,
    model: RiskModel,
    lam: float | None,
    *,
    seed: int,
    transforms: Transforms = PLAIN,
) -> Run:
    """Both stages at once."""
    return decide(run_slates(scene, policy, model, transforms), lam, seed=seed)


def losses(slates: Slates, bad: npt.NDArray[Any], people: Ints) -> Floats:
    """`[people, grid]` for some people: the loss that chooses the threshold. `bad` is a
    `[people, openings]` table of the whole panel."""
    return gate.loss_matrix(slates.risks[people], slates.lookup(bad)[people].astype(np.bool_))


# --------------------------------------------------------------------------------------
# An unconfirmed change
# --------------------------------------------------------------------------------------


def answer_changes_list(result: Run, person_id: str, morning: int) -> bool:
    """Whether to ask the person about an unconfirmed change: only if one of its readings, taken
    as true, would give another list this morning (1 to 5) than the one they got."""
    slates = result.slates
    allowed = gate.passes(slates.risks, result.lam)
    person = slates.scene.panel.index_of[person_id]
    return _Waiting(slates, result.lam, allowed).matters(person, morning - 1)


class _Waiting:
    """What the lists of a morning would be if an unconfirmed change were settled."""

    def __init__(self, slates: Slates, lam: float | None, allowed: Bools) -> None:
        self._slates, self._lam, self._allowed = slates, lam, allowed
        self._settled: dict[tuple[int, int], tuple[Scene, _Pairs]] = {}
        # The fields hook has already run on this scene.
        self._transforms = replace(slates.transforms, fields=None, lambda_override=None)

    def worth_asking(self, morning: int, rows: Ints) -> Bools:
        """False for a job that waits for a change whose answer leaves the list as it is."""
        slates = self._slates
        found, pairs = slates.mornings[morning], slates.pairs
        keep = np.ones(len(rows), dtype=np.bool_)
        for n, row in enumerate(rows.tolist()):
            codes = slates.codes[CHECKS[int(found.lone[row])]]
            if codes[pairs.view[found.pair[row]], found.opening[row]] == DEPENDS:
                keep[n] = self.matters(int(found.person[row]), morning)
        return keep

    def matters(self, person: int, morning: int) -> bool:
        view = int(self._slates.scene.panel.view_of[person, morning])
        readings = self._slates.scene.panel.views[view].readings
        if len(readings) == 1:
            return False
        slots = self._allowed[person, morning]
        today = set(self._slates.openings[person, morning, slots].tolist())
        return any(
            self._list(person, morning, view, reading) != today for reading in range(len(readings))
        )

    def changes(self, person: int, morning: int) -> tuple[PrefEvent, ...]:
        """The unconfirmed changes whose answer alters the list, oldest first."""
        if not self.matters(person, morning):
            return ()
        view = int(self._slates.scene.panel.view_of[person, morning])
        pending = self._slates.scene.panel.views[view].pending
        if len(pending) == 1:
            return pending
        # Reading 0 is the state as it stands, and reading n has the nth change alone.
        now = self._list(person, morning, view, 0)
        alone = [
            change
            for n, change in enumerate(pending, start=1)
            if self._list(person, morning, view, n) != now
        ]
        return tuple(alone) or pending

    def _codes(self, one: Scene, view: int) -> dict[CheckName, Codes]:
        """The checks of one view under one reading.

        A checks hook is written for the run's own people. So it gets the tables of all of them,
        as in the run, with this one view settled, and only that view is read back.
        """
        settled = one.check_codes(self._slates.policy)
        if self._transforms.checks is None:
            return settled
        everyone = self._slates.scene
        tables = {n: t.copy() for n, t in everyone.check_codes(self._slates.policy).items()}
        for name, table in tables.items():
            table[view] = settled[name][0]
        changed = _hooked(everyone, tables, self._transforms)
        return {name: table[view : view + 1] for name, table in changed.items()}

    def _list(self, person: int, morning: int, view: int, reading: int) -> set[int]:
        """The jobs allowed under one reading. What was slated on earlier mornings, or went to as
        many people as allowed, stays out: an answer today does not undo it."""
        slates = self._slates
        if (view, reading) not in self._settled:
            person_id = slates.scene.panel.person_ids[person]
            state = slates.scene.panel.views[view].readings[reading]
            alone = View(person_id, (state,), hash_json(state.content()))
            days = len(slates.scene.corpus.dates)
            one = slates.scene.with_panel(make_panel({person_id: [alone] * days}))
            codes = self._codes(one, view)
            self._settled[view, reading] = one, _pairs(one, slates.policy, codes)
        one, pairs = self._settled[view, reading]
        stage = slates.stage[person, morning]
        out = (stage == CODE["repeat"]) | (stage == CODE["panel_cap"])
        usable = np.flatnonzero((one.corpus.live[morning] & ~out)[pairs.opening])
        rows = _scored(one, slates.policy, slates.model, self._transforms, pairs, usable, morning)
        place, _ = _allocated(one.corpus, slates.policy, rows)
        good = (place > 0) & gate.passes(rows.risk, self._lam)
        return set(rows.opening[good].tolist())


# --------------------------------------------------------------------------------------
# Training rows for the risk model
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class TrainingSet:
    """One row per person and opening. `features` has the columns of `risk.FEATURES`."""

    person_ids: tuple[str, ...]
    opening_ids: tuple[str, ...]
    features: Floats


def permissive(base: Policy) -> Policy:
    """`base` with every debatable setting at its most permissive: one year short allowed for
    everyone, no upper limit, and unknowns flagged where the controls can flag them."""
    row = base.row()
    row["id"], row["parent"] = "training-only", base.id
    row["checks"]["experience"] |= {
        "short_tolerance_years": 1.0, "short_tolerance_who": "all", "over_rule": "ignore",
    }  # fmt: skip
    for name in ("experience", "pay", "work_mode", "employment_type"):
        row["checks"][name]["on_unknown"] = "flag"
    return Policy.model_validate(row)


def training_set(
    scene: Scene, base: Policy, person_ids: Iterable[str], *, seed: int, cap: int = 100
) -> TrainingSet:
    """Up to `cap` openings for each person, drawn by seed among those that pass the checks
    under `permissive(base)` on the last morning. The same rows serve every policy."""
    policy = permissive(base)
    pairs = _pairs(scene, policy, scene.check_codes(policy))
    last = len(scene.corpus.dates) - 1
    names, ids = scene.panel.person_ids, scene.corpus.opening_ids
    usable = scene.corpus.live[last][pairs.opening] & ~pairs.held
    usable &= scene.panel.view_of[pairs.person, last] == pairs.view
    chosen: list[int] = []
    for person in scene.panel.indices(sorted(set(person_ids))).tolist():
        rows = np.flatnonzero(usable & (pairs.person == person)).tolist()
        drawn = {
            row: number("train", seed, names[person], ids[int(pairs.opening[row])]) for row in rows
        }
        chosen += sorted(sorted(rows, key=lambda row: drawn[row])[:cap])
    kept = np.array(chosen, dtype=np.int64)
    columns = _columns(scene, pairs, kept, last)
    return TrainingSet(
        tuple(names[p] for p in pairs.person[kept].tolist()),
        tuple(ids[o] for o in pairs.opening[kept].tolist()),
        np.stack([columns[name] for name in FEATURES], axis=1),
    )


# --------------------------------------------------------------------------------------
# The decision ledger (ARCHITECTURE section 8)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Ledger:
    run_id: str
    label_source: LabelSource
    events: tuple[DecisionEvent, ...]
    risks: tuple[RiskScore, ...]
    """The features and risk behind each event."""
    counts: tuple[tuple[int, str, Stage, int], ...]
    """(morning, person, stage, openings) for everything that has no event of its own."""


def ledger(
    result: Run,
    label_source: LabelSource,
    shown_hash: Callable[[DecisionEvent], str | None],
    person_ids: Iterable[str] | None = None,
) -> Ledger:
    """Events for every slate item, every ASK and the next 20 survivors, in a fixed order.

    `shown_hash` hashes the text a person would see for an event; `reasons` provides it.
    """
    slates, scene = result.slates, result.slates.scene
    people = scene.panel.person_ids
    run_id = result.run_id(label_source)
    keep = np.zeros(len(people), dtype=np.bool_)
    keep[scene.panel.indices(people if person_ids is None else person_ids)] = True
    events: list[DecisionEvent] = []
    scores: list[RiskScore] = []
    counts: list[tuple[int, str, Stage, int]] = []
    for m, (rows, place) in enumerate(zip(slates.mornings, slates.places, strict=True)):
        asked = np.zeros(len(rows.person), dtype=np.bool_)
        asked[result.ask_row[:, m][result.ask_row[:, m] >= 0]] = True
        near = _next_survivors(rows.person, ~rows.held & (place == 0))
        listed = np.flatnonzero(((place > 0) | near | asked) & keep[rows.person])
        columns = _columns(scene, slates.pairs, rows.pair[listed], m)
        features = np.stack([columns[name] for name in FEATURES], axis=1).tolist()
        on_slates = np.bincount(rows.opening[place > 0], minlength=len(scene.corpus.openings))
        for row, values in zip(listed.tolist(), features, strict=True):
            event = _event(result, m, row, bool(asked[row]), on_slates, label_source, run_id)
            event = event.model_copy(update={"shown_hash": shown_hash(event)})
            events.append(event)
            scores.append(_score(event, dict(zip(FEATURES, values, strict=True))))
        rest = result.stage[:, m].astype(np.int64)
        rest[rows.person[listed], rows.opening[listed]] = len(STAGES)
        for p in np.flatnonzero(keep).tolist():
            totals = np.bincount(rest[p], minlength=len(STAGES) + 1).tolist()
            counts += [
                (m + 1, people[p], stage, totals[n]) for n, stage in enumerate(STAGES) if totals[n]
            ]
    return Ledger(run_id, label_source, tuple(events), tuple(scores), tuple(counts))


def _next_survivors(person: Ints, survivor: Bools) -> Bools:
    """The first 20 survivors of each person. Rows are sorted by person, best first."""
    if not len(person):
        return survivor
    earlier = np.cumsum(survivor) - survivor
    first_row = np.searchsorted(person, person, side="left")
    return np.asarray(survivor & (earlier - earlier[first_row] < NEXT_SURVIVORS), dtype=np.bool_)


def _score(event: DecisionEvent, features: dict[str, float]) -> RiskScore:
    return RiskScore.model_validate(
        {
            "morning": event.morning,
            "person_id": event.person_id,
            "opening_id": event.opening_id,
            "features": features,
            "risk": event.risk,
            "canary": CANARIES["risk"],
        }
    )


def _event(
    result: Run, m: int, row: int, asked: bool, on_slates: Ints, source: LabelSource, run_id: str
) -> DecisionEvent:
    slates, rows = result.slates, result.slates.mornings[m]
    scene, policy = slates.scene, slates.policy
    p, o, place = int(rows.person[row]), int(rows.opening[row]), int(slates.places[m][row])
    v = int(slates.pairs.view[int(rows.pair[row])])
    view, opening = scene.panel.views[v], scene.corpus.openings[o]
    sent = place > 0 and bool(result.sent[p, m, place - 1])
    withheld = place > 0 and bool(result.withheld[p, m, place - 1])
    codes = {name: int(slates.codes[name][v, o]) for name in CHECKS}
    checks = {
        name: CheckResult.model_validate(
            {
                "result": _NAMES[code],
                **references(
                    name,
                    scene.corpus.postings[o],
                    view.readings,
                    policy,
                    scene.corpus.resolve,
                    view.pending,
                ),
            }
        )
        for name, code in codes.items()
    }
    days = scene.corpus.days
    earlier = [
        k for k in range(m) if days[m] - days[k] <= 14 and o in slates.openings[p, k].tolist()
    ]
    stage = STAGES[int(result.stage[p, m, o])]
    return DecisionEvent.model_validate(
        {
            "event_id": hash_json([run_id, m + 1, view.person_id, opening.opening_id]),
            "run_id": run_id,
            "policy_id": policy.id,
            "policy_hash": result.policy_hash,
            "label_source": source,
            "lambda": result.lam,
            "morning": m + 1,
            "person_id": view.person_id,
            "opening_id": opening.opening_id,
            "content_hash": opening.content_hash,
            "pref_state_hash": view.state_hash,
            "checks": checks,
            "risk": float(rows.risk[row]),
            "stage": stage,
            "action": "SEND" if sent else "ASK" if asked else "HOLD",
            "reason_code": _reason_code(stage, codes, asked, withheld),
            "slate_position": place or None,
            "shown_position": int(result.shown[p, m, place - 1]) if sent else None,
            "p_send": 1.0 - policy.explore.withhold_epsilon if sent or withheld else 0.0,
            "p_position": 1.0 / int(result.sent[p, m].sum()) if sent else None,
            "shown_hash": None,
            "slates_14d": len(earlier),
            "panel_count_today": int(on_slates[o]),
            "actor": "system",
            "p_company_yes": None,
            "p_company_yes_status": "not_estimated",
            "canary": CANARIES["decision"],
        }
    )


def _reason_code(stage: Stage, codes: Mapping[CheckName, int], asked: bool, withheld: bool) -> str:
    """Which rule decided, in a code that `reasons` puts into words.

    `ask:location` waits for a fact about the job, `ask_change:location` for the person to
    confirm a change to their own preferences.
    """
    if asked:
        open_checks = [name for name in CHECKS if codes[name] >= UNKNOWN]
        kind = "ask_change" if codes[open_checks[0]] == DEPENDS else "ask"
        return f"{kind}:{open_checks[0]}"
    if withheld:
        return "withheld_at_random"
    return {"sent": "fits", "gate_hold": "risk_above_limit"}.get(stage, stage)
