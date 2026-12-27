"""Replay one ranked feed against its prior snapshot using two invented policy sentences."""

from collections.abc import Sequence
from dataclasses import dataclass

REMOTE_TEXT = "Fully remote. No office visits required."
HYBRID_TEXT = "Two office days required each week."
_EVIDENCE = {REMOTE_TEXT: "remote", HYBRID_TEXT: "hybrid"}


@dataclass(frozen=True)
class Opening:
    id: str
    tag: str | None
    text: str


@dataclass(frozen=True)
class Counts:
    remote: int
    hybrid: int
    unknown: int


@dataclass(frozen=True)
class Replay:
    before_counts: Counts
    after_counts: Counts
    missing: tuple[str, ...]
    conflicts: tuple[str, ...]
    reversals: tuple[str, ...]
    review: tuple[str, ...]
    previous: tuple[str, ...]
    proposed: tuple[str, ...]
    kept: tuple[str, ...]
    final: tuple[str, ...]
    exposed: tuple[str, ...]
    lost: tuple[str, ...]
    replacements: tuple[str, ...]
    empty: int


def _snapshot(rows: Sequence[Opening]) -> tuple[dict[str, Opening], Counts]:
    index: dict[str, Opening] = {}
    remote = hybrid = 0
    for row in rows:
        if not row.id.strip() or row.id in index:
            raise ValueError("Each opening needs a distinct nonblank ID within its snapshot")
        index[row.id] = row
        remote += row.tag == "remote"
        hybrid += row.tag == "hybrid"
    return index, Counts(remote, hybrid, len(rows) - remote - hybrid)


def replay(
    before: Sequence[Opening],
    after: Sequence[Opening],
    *,
    remote_only: bool = True,
    limit: int = 3,
) -> Replay:
    """Compare tag-only selection to withholding and refilling disputed remote slots.

    A reversal suggests a feed error, but the prose could be stale. Neither wins
    automatically. Review covers the full feed even for a flexible shortlist.
    """
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError("Choose one to three shortlist places")
    if not isinstance(remote_only, bool):
        raise ValueError("Specify whether remote work is required")
    old, before_counts = _snapshot(before)
    current, after_counts = _snapshot(after)
    missing, conflicts, reversals, review = [], [], [], []
    for key, row in current.items():
        evidence = _EVIDENCE.get(row.text)
        if row.tag not in ("remote", "hybrid"):
            missing.append(key)
        elif evidence == row.tag:
            continue
        elif evidence is not None:
            conflicts.append(key)
            prior = old.get(key)
            if prior and prior.text == row.text and prior.tag == evidence:
                reversals.append(key)
        review.append(key)

    def shortlist(rows: Sequence[Opening], *, trust_tags: bool = False) -> tuple[str, ...]:
        return tuple(
            row.id
            for row in rows
            if not remote_only or (row.tag == "remote" and (trust_tags or row.text == REMOTE_TEXT))
        )[:limit]

    previous = shortlist(before)
    proposed = shortlist(after, trust_tags=True)
    final = shortlist(after)
    # Removing rows preserves rank, so every undisputed proposal survives refill.
    kept = tuple(key for key in proposed if key in final)
    return Replay(
        before_counts=before_counts,
        after_counts=after_counts,
        missing=tuple(missing),
        conflicts=tuple(conflicts),
        reversals=tuple(reversals),
        review=tuple(review),
        previous=previous,
        proposed=proposed,
        kept=kept,
        final=final,
        exposed=tuple(key for key in proposed if remote_only and current[key].text == HYBRID_TEXT),
        lost=tuple(key for key in previous if key not in kept),
        replacements=tuple(key for key in final if key not in kept),
        empty=limit - len(final),
    )
