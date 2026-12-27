"""What a run works on: a corpus, a panel of people, and the facts about each pair.

People arrive as an id and their preference events, openings as records with merged fields, so
the same code serves the 240 recorded people, the wide panel and one visitor. A `Scene` joins
the two and keeps every pair fact that no policy changes, so that a second policy is quick.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Container, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any, Final

import numpy as np
import numpy.typing as npt

from morning_read.checks import Codes, Posting, Resolve, both_ways_codes, gap, tables
from morning_read.exposure import Bools, Floats, Ints, Ties
from morning_read.hashing import hash_json, number
from morning_read.prefs.state import PrefState, current_state, readings
from morning_read.schemas import CheckName, Experience, MergedField, Opening, Policy, PrefEvent
from morning_read.search import Document, MemoryIndex

Fields = Mapping[str, MergedField]
FieldsHook = Callable[[Fields], Fields]

MAX_AGE_DAYS: Final = 90
"""Older postings count as this old. A few have been open for years."""
NO_SKILLS_OVERLAP: Final = 0.5
"""Skill overlap when the posting lists no skill: neither for nor against."""
FAMILY_WORDS: Final[Mapping[str, str]] = {
    "software": "software engineer",
    "data_ml": "data machine learning",
    "product": "product manager",
    "gtm": "sales marketing account",
}
"""Words that a person's kind of role adds to their search, to match titles."""


def _lower(names: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(" ".join(name.split()).lower() for name in names))


# --------------------------------------------------------------------------------------
# Openings
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Corpus:
    """Openings in order of id, with their fields. `live` is `[mornings, openings]`."""

    openings: tuple[Opening, ...]
    fields: tuple[Fields, ...]
    dates: tuple[str, ...]
    live: Bools
    resolve: Resolve
    tidy_skills: Callable[[Iterable[str]], list[str]]
    disagree: Floats
    """1 where the rules reader and the model read a posting differently."""
    names_hash: str = ""
    """The hash of the tables behind `resolve` and `tidy_skills`."""

    @cached_property
    def opening_ids(self) -> tuple[str, ...]:
        return tuple(opening.opening_id for opening in self.openings)

    @cached_property
    def index_of(self) -> dict[str, int]:
        return {opening_id: n for n, opening_id in enumerate(self.opening_ids)}

    @cached_property
    def companies(self) -> tuple[str, ...]:
        return tuple(sorted({opening.company for opening in self.openings}))

    @cached_property
    def company_of(self) -> Ints:
        where = {company: n for n, company in enumerate(self.companies)}
        return np.array([where[opening.company] for opening in self.openings], dtype=np.int64)

    @cached_property
    def content_of(self) -> Ints:
        """The version of each posting. One corpus holds one version of each."""
        return np.arange(len(self.openings), dtype=np.int64)

    @cached_property
    def days(self) -> Ints:
        return np.array([_day(date) for date in self.dates], dtype=np.int64)

    @cached_property
    def ages(self) -> Floats:
        """`[mornings, openings]`: days since the posting was published, at most 90."""
        published = np.array([_day(o.published_at) for o in self.openings], dtype=np.int64)
        ages = np.clip(self.days[:, None] - published[None, :], 0, MAX_AGE_DAYS)
        return np.asarray(ages, dtype=np.float64)

    @cached_property
    def postings(self) -> tuple[Posting, ...]:
        return tuple(
            Posting(opening.content_hash, opening.company, fields)
            for opening, fields in zip(self.openings, self.fields, strict=True)
        )

    @cached_property
    def skills(self) -> tuple[tuple[str, ...], ...]:
        return tuple(tuple(self.tidy_skills(p.stated("skills") or ())) for p in self.postings)

    @cached_property
    def families(self) -> tuple[str | None, ...]:
        return tuple(posting.stated("role_family") for posting in self.postings)

    @cached_property
    def input_hash(self) -> str:
        rows = [
            [o.row(), [f.row() for _, f in sorted(fields.items())]]
            for o, fields in zip(self.openings, self.fields, strict=True)
        ]
        return hash_json(
            [rows, self.dates, self.live.tolist(), self.disagree.tolist(), self.names_hash]
        )

    def with_fields(self, change: FieldsHook) -> Corpus:
        """The same openings with every posting's fields passed through `change`."""
        changed = tuple(dict(change(dict(fields))) for fields in self.fields)
        return replace(self, fields=changed)


def _day(date: str) -> int:
    return dt.date.fromisoformat(date).toordinal()


def make_corpus(
    openings: Iterable[Opening],
    fields: Mapping[str, Iterable[MergedField]],
    dates: Sequence[str],
    pools: Mapping[int, Iterable[str]],
    resolve: Resolve,
    *,
    tidy_skills: Callable[[Iterable[str]], list[str]] = _lower,
    disagree: Container[str] | None = None,
    names_hash: str = "",
) -> Corpus:
    """`fields` are merged fields by content hash and `pools` opening ids by morning, 1 to 5.

    `disagree` holds the content hashes that two readers read differently. Without it, a posting
    counts if its experience or pay is `ambiguous`, which is what a disagreement leaves behind.
    `names_hash` stands for the tables of place and skill names in the hash of a run's input.
    """
    rows = tuple(sorted(openings, key=lambda opening: opening.opening_id))
    by_name: list[Fields] = [{f.name: f for f in fields.get(o.content_hash, ())} for o in rows]
    if disagree is None:
        disagree = {
            o.content_hash
            for o, found in zip(rows, by_name, strict=True)
            if any(
                n in found and found[n].state == "ambiguous" for n in ("experience_years", "pay")
            )
        }
    if sorted(pools) != list(range(1, len(dates) + 1)):
        raise ValueError("one pool is needed for each morning, numbered from 1")
    live = np.zeros((len(dates), len(rows)), dtype=np.bool_)
    index = {opening.opening_id: n for n, opening in enumerate(rows)}
    if len(index) != len(rows):
        raise ValueError("an opening appears twice")
    for morning, pool in pools.items():
        live[morning - 1, [index[opening_id] for opening_id in pool]] = True
    differs = np.array([float(o.content_hash in disagree) for o in rows], dtype=np.float64)
    return Corpus(
        rows, tuple(by_name), tuple(dates), live, resolve, tidy_skills, differs, names_hash
    )


# --------------------------------------------------------------------------------------
# People
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class View:
    """One person's preferences while they stay the same: every reading, the confirmed one first."""

    person_id: str
    readings: tuple[PrefState, ...]
    state_hash: str
    pending: tuple[PrefEvent, ...] = ()
    """The unconfirmed changes behind the other readings, oldest first."""


@dataclass(frozen=True, eq=False)
class Panel:
    """People in order of id. `view_of[person, morning]` points into `views`."""

    person_ids: tuple[str, ...]
    views: tuple[View, ...]
    view_of: Ints

    @cached_property
    def index_of(self) -> dict[str, int]:
        return {person_id: n for n, person_id in enumerate(self.person_ids)}

    @cached_property
    def view_person(self) -> Ints:
        return np.array([self.index_of[view.person_id] for view in self.views], dtype=np.int64)

    def indices(self, person_ids: Iterable[str]) -> Ints:
        return np.array([self.index_of[person_id] for person_id in person_ids], dtype=np.int64)

    @cached_property
    def input_hash(self) -> str:
        return hash_json(
            [
                [view.person_id, view.state_hash, [s.content() for s in view.readings]]
                for view in self.views
            ]
            + [self.view_of.tolist()]
        )


def make_panel(people: Mapping[str, Sequence[View]]) -> Panel:
    """From each person's view on each morning."""
    views: list[View] = []
    number_of: dict[Hashable, int] = {}
    rows = []
    for person_id in sorted(people):
        row = []
        for view in people[person_id]:
            key = (person_id, view.state_hash, len(view.readings))
            if key not in number_of:
                number_of[key] = len(views)
                views.append(view)
            row.append(number_of[key])
        rows.append(row)
    if len({len(row) for row in rows}) > 1:
        raise ValueError("everyone needs the same mornings")
    table = np.array(rows, dtype=np.int64).reshape(len(rows), -1)
    return Panel(tuple(sorted(people)), tuple(views), table)


def panel_from_events(events: Mapping[str, Sequence[PrefEvent]], dates: Sequence[str]) -> Panel:
    """From each person's events. `dates` has one date per morning: the day on which the
    preferences are read. For recorded people that is the capture date on every morning, because
    their conversations were held before the reconstructed week."""
    people = {}
    for person_id, given in events.items():
        by_date = {}
        for date in sorted(set(dates)):
            state = current_state(given, person_id, date)
            ways = readings(given, person_id, date) if state.pending else (state,)
            by_date[date] = View(person_id, ways, hash_json(state.content()), state.pending)
        people[person_id] = [by_date[date] for date in dates]
    return make_panel(people)


def first_family(state: PrefState) -> str | None:
    """The kind of role the person named first, in the order they said it."""
    fact = state.facts.get("role_families")
    if fact is None or not isinstance(fact.value, list) or not fact.value:
        return None
    for event in fact.sources:
        if event.op != "remove":
            for name in event.value if isinstance(event.value, list) else [str(event.value)]:
                if name in fact.value:
                    return name
    return fact.value[0]


def _kind(key: Hashable) -> object:
    return key[0] if isinstance(key, tuple) else key


# --------------------------------------------------------------------------------------
# Pairs
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Scene:
    """A corpus and a panel. Tables are `[views, openings]` and are made on first use."""

    corpus: Corpus
    panel: Panel
    _memo: dict[Hashable, Any] = field(default_factory=dict)

    def with_fields(self, change: FieldsHook) -> Scene:
        """Tables whose inputs did not change are shared with the original."""
        return Scene(self.corpus.with_fields(change), self.panel, self._memo)

    def _once(self, key: Hashable, make: Callable[[], Any]) -> Any:
        if key not in self._memo:
            self._memo[key] = make()
        return self._memo[key]

    def check_codes(self, policy: Policy) -> dict[CheckName, Codes]:
        """Each check under every reading of an unconfirmed change (`both_ways_codes`)."""
        views = self.panel.views
        states = [state for view in views for state in view.readings]
        ways = [len(view.readings) for view in views]
        found = tables(policy, states, self.corpus.postings, self.corpus.resolve, self._memo)
        return {name: both_ways_codes(codes, ways) for name, codes in found.items()}

    def with_panel(self, panel: Panel) -> Scene:
        """Other people on the same corpus. What was read of the postings is shared."""
        shared = {k: v for k, v in self._memo.items() if _kind(k) in ("postings", "index")}
        return Scene(self.corpus, panel, shared)

    @cached_property
    def _states(self) -> tuple[PrefState, ...]:
        return tuple(view.readings[0] for view in self.panel.views)

    @cached_property
    def _gaps(self) -> tuple[Floats, Floats]:
        """Years short of and over the stated alternative closest to the person."""
        asked = [posting.stated("experience_years") for posting in self.corpus.postings]
        have = [state.get("years_experience") for state in self._states]
        years = np.array([np.nan if y is None else y for y in have], dtype=np.float64)
        distinct, back = np.unique(years, return_inverse=True)
        small = np.zeros((2, len(distinct), len(asked)))
        for column, value in enumerate(asked):
            if value is None:
                continue
            read = Experience.model_validate(value) if isinstance(value, Mapping) else value
            if read.scope == "skill":
                continue
            for row, y in enumerate(distinct.tolist()):
                if y == y:
                    small[:, row, column] = min(gap(y, a.min, a.max) for a in read.alternatives)
        return small[0][back], small[1][back]

    @cached_property
    def _overlap(self) -> Floats:
        """Share of the posting's skills that the person has."""

        def make() -> Floats:
            names = sorted({skill for skills in self.corpus.skills for skill in skills})
            row_of = {name: n for n, name in enumerate(names)}
            wanted = np.zeros((len(names), len(self.corpus.skills)), dtype=np.float32)
            for column, skills in enumerate(self.corpus.skills):
                wanted[[row_of[skill] for skill in skills], column] = 1
            has = np.zeros((len(self._states), len(names)), dtype=np.float32)
            for row, state in enumerate(self._states):
                own = self.corpus.tidy_skills(state.get("skills") or ())
                has[row, [row_of[skill] for skill in own if skill in row_of]] = 1
            counts = np.asarray(has @ wanted, dtype=np.float64)  # whole numbers, so exact
            listed = wanted.sum(axis=0, dtype=np.float64)
            shares = counts / np.maximum(listed, 1.0)
            return np.where(listed > 0, shares, NO_SKILLS_OVERLAP)

        return self._once(("overlap", self.corpus.skills), make)  # type: ignore[no-any-return]

    @cached_property
    def _first_choice(self) -> Bools:
        families = np.array([family or "" for family in self.corpus.families])
        first = np.array([first_family(state) or "-" for state in self._states])
        return np.asarray(first[:, None] == families[None, :], dtype=np.bool_)

    @cached_property
    def _bm25(self) -> Ints:
        """Search scores in millionths, whole numbers, so that equal scores are equal."""

        key = ("bm25", self.corpus.families, self.corpus.skills)

        def make() -> Ints:
            index = self._once(("index", *key[1:]), lambda: MemoryIndex(self.documents))
            queries = [self.search_words(state) for state in self._states]
            return np.asarray(np.round(index.scores(queries) * 1e6), dtype=np.int64)

        return self._once(key, make)  # type: ignore[no-any-return]

    @property
    def documents(self) -> list[Document]:
        c = self.corpus
        return [
            Document(o.opening_id, o.title, family, skills, o.company, o.published_at)
            for o, family, skills in zip(c.openings, c.families, c.skills, strict=True)
        ]

    def search_words(self, state: PrefState) -> list[str]:
        """What to search for: the person's kinds of role and their skills."""
        families = state.get("role_families") or []
        words = [text for f in families for text in (f, FAMILY_WORDS.get(f, ""))]
        return [*words, *self.corpus.tidy_skills(state.get("skills") or ())]

    def bm25_percentile(self, morning: int, view: Ints, opening: Ints) -> Floats:
        """Where each opening's search score stands among that morning's pool: 1 is the best
        match, and equal scores share their middle. `morning` counts from 0."""

        def make() -> Ints:
            # One long sorted list: a person's scores never mix with the next person's.
            scores = np.sort(self._bm25[:, self.corpus.live[morning]], axis=1)
            return np.asarray((scores + self._apart).ravel(), dtype=np.int64)

        key = ("sorted", self.corpus.families, self.corpus.skills, morning)
        ordered = self._once(key, make)
        pool = int(self.corpus.live[morning].sum())
        wanted = self._bm25[view, opening] + self._apart[view, 0]
        below = np.searchsorted(ordered, wanted, side="left") - view * pool
        to_here = np.searchsorted(ordered, wanted, side="right") - view * pool
        return np.asarray((below + to_here) / (2.0 * max(pool, 1)), dtype=np.float64)

    @cached_property
    def _apart(self) -> Ints:
        return np.arange(len(self.panel.views), dtype=np.int64)[:, None] << 40

    def pair_columns(self, view: Ints, opening: Ints) -> dict[str, Floats]:
        """The risk features that depend on the pair alone. The engine adds the others."""
        short, over = self._gaps
        return {
            "exp_shortfall_years": short[view, opening],
            "exp_over_years": over[view, opening],
            "skill_overlap": self._overlap[view, opening],
            "family_is_first_choice": self._first_choice[view, opening].astype(np.float64),
            "readers_disagree": self.corpus.disagree[opening],
        }

    def ties(self, seed: int, person: Ints, opening: Ints) -> Ties:
        """`sha256(tie_seed, person_id, opening_id)`, the first 64 bits."""

        def make() -> tuple[Ties, Bools]:
            shape = (len(self.panel.person_ids), len(self.corpus.openings))
            return np.zeros(shape, dtype=np.uint64), np.zeros(shape, dtype=np.bool_)

        table, known = self._once(("ties", seed), make)
        new = ~known[person, opening]
        people, openings = self.panel.person_ids, self.corpus.opening_ids
        for p, o in zip(person[new].tolist(), opening[new].tolist(), strict=True):
            table[p, o] = number(seed, people[p], openings[o])
        known[person, opening] = True
        found: npt.NDArray[np.uint64] = table[person, opening]
        return found
