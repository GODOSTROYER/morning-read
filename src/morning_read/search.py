"""Search over title, role family and skills: a small protocol and the in-memory BM25 index.

`search` accepts a subset of OpenSearch query DSL: `bool.must.match`, `bool.filter.term`,
`bool.filter.terms` and `bool.filter.range`. Anything else is an error, never ignored. Version 1
has no OpenSearch adapter.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol

import numpy as np
import numpy.typing as npt

Floats = npt.NDArray[np.float64]
K1: Final = 1.2
B: Final = 0.75
SEARCHED: Final = ("title", "role_family", "skills", "all")
"""`all` holds the other three together."""
_WORD: Final = re.compile(r"[\w+#.]*[\w+#]")


@dataclass(frozen=True)
class Document:
    opening_id: str
    title: str
    role_family: str | None
    skills: tuple[str, ...]
    company: str
    published_at: str


@dataclass(frozen=True)
class Hit:
    opening_id: str
    score: float


class SearchIndex(Protocol):
    def search(self, query: dict[str, Any], size: int) -> list[Hit]: ...


def tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())


class _Postings:
    """BM25 weights of every term of one field, as `[terms, documents]`."""

    def __init__(self, texts: Sequence[str]) -> None:
        counts = [Counter(tokens(text)) for text in texts]
        lengths = np.array([sum(count.values()) for count in counts], dtype=np.float64)
        average = float(lengths.sum()) / max(len(texts), 1) or 1.0
        self.row_of = {term: n for n, term in enumerate(sorted(set().union(*counts)))}
        found = np.zeros((len(self.row_of), len(texts)))
        for column, count in enumerate(counts):
            for term, times in count.items():
                found[self.row_of[term], column] = times
        holding = (found > 0).sum(axis=1)[:, None]
        rarity = np.log(1.0 + (len(texts) - holding + 0.5) / (holding + 0.5))
        long = 1.0 - B + B * lengths[None, :] / average
        self.weights: Floats = rarity * found * (K1 + 1.0) / (found + K1 * long)

    def score(self, terms: Iterable[str]) -> Floats:
        """Repeated terms count once. Terms are added in sorted order, so that the last digits
        do not depend on how a query was written."""
        rows = sorted({self.row_of[term] for term in terms if term in self.row_of})
        total: Floats = np.zeros(self.weights.shape[1])
        for row in rows:
            total += self.weights[row]
        return total


class MemoryIndex:
    def __init__(self, documents: Sequence[Document]) -> None:
        self._documents = tuple(documents)
        parts = [(d.title, d.role_family or "", " ".join(d.skills)) for d in self._documents]
        self._fields = {
            "title": _Postings([title for title, _, _ in parts]),
            "role_family": _Postings([family for _, family, _ in parts]),
            "skills": _Postings([skills for _, _, skills in parts]),
            "all": _Postings([" ".join(texts) for texts in parts]),
        }

    def scores(self, queries: Sequence[Sequence[str]]) -> Floats:
        """`[queries, documents]`: each query's words matched against `all`."""
        words = [[word for text in query for word in tokens(text)] for query in queries]
        everything = self._fields["all"]
        if not words:
            return np.zeros((0, len(self._documents)))
        return np.stack([everything.score(terms) for terms in words])

    def search(self, query: dict[str, Any], size: int) -> list[Hit]:
        """The best hits first; equal scores in order of opening id."""
        body = _only(query, {"bool"}, "a query")["bool"]
        body = _only(body, {"must", "filter"}, "bool")
        score = np.zeros(len(self._documents))
        keep = np.ones(len(self._documents), dtype=np.bool_)
        for clause in _clauses(body.get("must", [])):
            name, text = _pair(_only(clause, {"match"}, "must")["match"], "match")
            if name not in SEARCHED or not isinstance(text, str):
                raise ValueError(f"match takes one text for one of {', '.join(SEARCHED)}")
            part = self._fields[name].score(tokens(text))
            keep &= part > 0
            score += part
        for clause in _clauses(body.get("filter", [])):
            accepts = _filter(clause)
            keep &= np.array([accepts(d) for d in self._documents], dtype=np.bool_)
        hits = [
            Hit(document.opening_id, float(value))
            for document, value, kept in zip(self._documents, score, keep, strict=True)
            if kept
        ]
        return sorted(hits, key=lambda hit: (-hit.score, hit.opening_id))[:size]


def _clauses(given: Any) -> list[Any]:
    return list(given) if isinstance(given, list) else [given]


def _only(value: Any, allowed: set[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not value or not set(value) <= allowed:
        raise ValueError(f"{where} supports only {', '.join(sorted(allowed))}")
    return value


def _pair(value: Any, where: str) -> tuple[str, Any]:
    if not isinstance(value, dict) or len(value) != 1:
        raise ValueError(f"{where} takes exactly one field")
    return next(iter(value.items()))


_COMPARE: Final[Mapping[str, Callable[[Any, Any], bool]]] = {
    "gt": lambda a, b: a > b,
    "gte": lambda a, b: a >= b,
    "lt": lambda a, b: a < b,
    "lte": lambda a, b: a <= b,
}


def _filter(clause: Any) -> Callable[[Document], bool]:
    kind, body = _pair(_only(clause, {"term", "terms", "range"}, "filter"), "filter")
    name, wanted = _pair(body, kind)
    if name not in Document.__dataclass_fields__:
        raise ValueError(f"no field called {name!r}")
    if kind == "range":
        if name != "published_at":
            raise ValueError("range works on published_at")
        limits = _only(wanted, set(_COMPARE), "range")
        return lambda d: all(_COMPARE[op](d.published_at, limit) for op, limit in limits.items())
    accepted = wanted if kind == "terms" else [wanted]
    if not isinstance(accepted, list):
        raise ValueError("terms takes a list")

    def accepts(document: Document) -> bool:
        value = getattr(document, name)
        values = value if isinstance(value, tuple) else (value,)
        return any(item in accepted for item in values)

    return accepts
