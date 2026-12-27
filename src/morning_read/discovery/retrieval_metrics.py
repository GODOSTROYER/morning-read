"""Weak retrieval checks. Matching a title says nothing about a job's usefulness."""

from collections import Counter
from collections.abc import Mapping, Sequence
from math import fsum


def _title(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Expected a nonempty title")
    return " ".join(text.casefold().split())


def _rank(label: str, row: Sequence[str], gallery: set[str]) -> int:
    if isinstance(row, str):
        raise ValueError("Expected a sequence of ranked titles")
    rank = 0
    for position, text in enumerate(row, 1):
        title = _title(text)
        if title not in gallery:
            raise ValueError("Ranked title outside gallery")
        if position <= 5 and not rank and title == label:
            rank = position
    return rank


def summarize(
    labels: Sequence[str],
    predictions: Mapping[str, Sequence[Sequence[str]]],
    gallery: frozenset[str],
    baseline: str = "bm25",
) -> dict[str, object]:
    """Score aligned title lists. Each position counts even for repeated titles.

    All rates include empty and unsupported queries except supported_hit_at_5,
    which conditions on gallery coverage. Pair binary hits at five per query.
    Leave out one distinct label at a time for the range of paired rate differences.
    Undefined rates and ranges are None.
    """
    if not labels or isinstance(labels, str) or baseline not in predictions:
        raise ValueError("Expected queries and a baseline")
    if isinstance(gallery, str):
        raise ValueError("Expected a gallery of titles")
    titles = [_title(label) for label in labels]
    counts = Counter(titles)
    available = {_title(title) for title in gallery}
    n = len(titles)
    supported = sum(count for title, count in counts.items() if title in available)
    methods: dict[str, dict[str, object]] = {}
    for name, rows in predictions.items():
        if not isinstance(name, str) or not name.strip() or len(rows) != n:
            raise ValueError("Each named method must supply one ranking per query")

    def ranks(method: str) -> list[int]:
        return [
            _rank(label, row, available)
            for label, row in zip(titles, predictions[method], strict=True)
        ]

    reference = ranks(baseline)
    for name in sorted(predictions):
        positions = reference if name == baseline else ranks(name)
        hits: Counter[str] = Counter()
        changes: Counter[str] = Counter()
        pairs: Counter[int] = Counter()
        for title, rank, ref in zip(titles, positions, reference, strict=True):
            change = bool(rank) - bool(ref)
            hits[title] += bool(rank)
            changes[title] += change
            pairs[change] += 1

        total = hits.total()
        net = changes.total()
        deltas = [
            (net - changes[title]) / (n - count) for title, count in counts.items() if count < n
        ]
        methods[name] = {
            "hit_at_1": positions.count(1) / n,
            "hit_at_5": total / n,
            "mrr_at_5": fsum(1 / rank for rank in positions if rank) / n,
            "macro_hit_at_5": fsum(hits[t] / counts[t] for t in counts) / len(counts),
            "supported_hit_at_5": total / supported if supported else None,
            "empty_queries": sum(not row for row in predictions[name]),
            "wins": pairs[1],
            "losses": pairs[-1],
            "ties": pairs[0],
            "loo_delta_min": min(deltas, default=None),
            "loo_delta_max": max(deltas, default=None),
        }
    return {
        "queries": n,
        "distinct_titles": len(counts),
        "supported_queries": supported,
        "baseline": baseline,
        "methods": methods,
    }
