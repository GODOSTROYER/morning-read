"""Separate cross-source duties before measuring title retrieval."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256

_WORD = re.compile(r"[^\W_]+(?:\+\+|#)?")
_MISSING = {"", "none", "null", "n a", "nan", "unknown"}


@dataclass(frozen=True)
class Example:
    title: str
    duties: str


@dataclass(frozen=True)
class Holdout:
    queries: tuple[Example, ...]
    gallery: tuple[Example, ...]
    counts: dict[str, int]


def _normalize(text: str) -> str:
    return " ".join(_WORD.findall(text.casefold()))


def _mask(phrase: str, duties: str) -> str:
    # Remove overlapping spans together. Deletion can expose another complete span.
    while phrase and f" {phrase} " in f" {duties} ":
        words = duties.split()
        title = phrase.split()
        covered: set[int] = set()
        for i, word in enumerate(words):
            if word == title[0] and words[i : i + len(title)] == title:
                covered.update(range(i, i + len(title)))
        duties = " ".join(word for i, word in enumerate(words) if i not in covered)
    return duties


def clean_duties(title: str, duties: str) -> str:
    """Normalize word tokens and remove exact title spans. Empty title disables masking."""
    return _mask(_normalize(title), _normalize(duties))


def near_duplicates(queries: Iterable[str], gallery: Iterable[str]) -> set[str]:
    """Find cleaned queries with token-set Jaccard of at least 4/5 to any gallery row."""
    tokens = {d: set(d.split()) for d in queries if d.strip()}
    if not tokens:
        return set()
    frequency = Counter(term for words in tokens.values() for term in words)

    def prefix(words: set[str]) -> list[str]:
        # A match can miss at most floor(n/5) words on either side. Its first
        # shared word under this common rare-first order must lie in both prefixes.
        return sorted(words, key=lambda word: (frequency[word], word))[: len(words) // 5 + 1]

    index: dict[str, list[str]] = defaultdict(list)
    for duty, words in tokens.items():
        for term in prefix(words):
            index[term].append(duty)
    matched: set[str] = set()
    for duty in gallery:
        words = set(duty.split())
        candidates = {q for term in prefix(words) for q in index.get(term, ())}
        for query in candidates - matched:
            other = tokens[query]
            a, b = len(words), len(other)
            if 5 * min(a, b) >= 4 * max(a, b) and 9 * len(words & other) >= 4 * (a + b):
                matched.add(query)
    return matched


def _unique(
    rows: list[tuple[str, str]],
    side: str,
    counts: dict[str, int],
    exclude: set[str] | None = None,
) -> tuple[dict[str, str], set[str]]:
    raw_titles: dict[str, str] = {}
    titles: dict[str, str] = {}
    pairs: list[tuple[str, str]] = []
    overlap: set[str] = set()
    for title, text in rows:
        title = " ".join(title.casefold().split())
        phrase, raw = _normalize(title), _normalize(text)
        duty = _mask(phrase, raw)
        if phrase in _MISSING or raw in _MISSING or duty in _MISSING:
            continue
        pairs.append((raw, duty))
        # Mark ambiguity permanently, regardless of input order.
        if raw_titles.setdefault(raw, title) != title:
            raw_titles[raw] = ""
        if titles.setdefault(duty, title) != title:
            titles[duty] = ""
        if exclude is not None and (raw in exclude or duty in exclude):
            overlap.add(duty)

    valid = [duty for raw, duty in pairs if raw_titles[raw] and titles[duty]]
    unique = {duty: titles[duty] for duty in valid}
    counts[f"{side}_input"] = len(rows)
    counts[f"{side}_missing"] = len(rows) - len(pairs)
    counts[f"{side}_conflict"] = len(pairs) - len(valid)
    counts[f"{side}_duplicate"] = len(valid) - len(unique)
    if exclude is not None:
        counts["query_exact"] = len(overlap.intersection(unique))
        for duty in overlap:
            unique.pop(duty, None)
    return unique, raw_titles.keys() | titles.keys()


def select_holdout(
    rows: Iterable[tuple[str, str | None, str | None, str]],
    *,
    seed: int,
    query_source: str = "tech",
    gallery_source: str = "roles",
    supported_only: bool = False,
) -> Holdout:
    """Select a fixed gallery and disjoint queries. Only the optional support test uses coverage."""
    if not query_source.strip() or not gallery_source.strip() or query_source == gallery_source:
        raise ValueError("Choose two distinct nonempty sources")
    sources: dict[str, list[tuple[str, str]]] = {query_source: [], gallery_source: []}
    for source, title, duties, _ in rows:
        if source in sources:
            sources[source].append((title or "", duties or ""))
    counts: dict[str, int] = {}

    def sample(examples: dict[str, str], side: str, limit: int) -> tuple[Example, ...]:
        order = sorted(examples, key=lambda d: (sha256(f"{seed}\0{d}".encode()).digest(), d))
        selected = tuple(Example(examples[d], d) for d in order[:limit])
        counts[f"{side}_capped"] = len(order) - len(selected)
        counts[f"{side}_selected"] = len(selected)
        return selected

    pool, excluded = _unique(sources.pop(gallery_source), "gallery", counts)
    gallery = sample(pool, "gallery", 100_000)
    queries, _ = _unique(sources.pop(query_source), "query", counts, excluded)
    near = near_duplicates(queries, (g.duties for g in gallery))
    counts["query_near"] = len(near)
    for duty in near:
        del queries[duty]
    before = len(queries)
    if supported_only:
        labels = {g.title for g in gallery}
        queries = {duty: title for duty, title in queries.items() if title in labels}
    counts["query_unsupported"] = before - len(queries)
    return Holdout(sample(queries, "query", 1_000), gallery, counts)
