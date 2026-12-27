"""Compare review orders on invented weekly eligibility, without assuming usefulness."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from random import Random


@dataclass(frozen=True)
class Lead:
    person: str
    day: int

    def __post_init__(self) -> None:
        if not self.person.strip() or type(self.day) is not int or not 1 <= self.day <= 5:
            raise ValueError("Each lead needs a person and an integer day from 1 to 5.")


@dataclass(frozen=True)
class Correction:
    """One posting's complete week of eligible opportunities under each field value."""

    key: str
    before: tuple[Lead, ...]
    proposed: tuple[Lead, ...]

    def __post_init__(self) -> None:
        if not self.key.strip():
            raise ValueError("Each posting needs a key.")


@dataclass(frozen=True)
class ReviewStep:
    key: str
    frequency: int
    possible_gained: tuple[str, ...]
    possible_lost: tuple[str, ...]
    confirmed: bool


@dataclass(frozen=True)
class ReviewRun:
    method: str
    steps: tuple[ReviewStep, ...]
    gained: tuple[str, ...]
    lost: tuple[str, ...]


@dataclass(frozen=True)
class _Change:
    key: str
    frequency: int
    added: set[str]
    removed: set[str]

    def impact(self, coverage: Counter[str]) -> tuple[set[str], set[str]]:
        first = {p for p in self.added if not coverage[p]}
        last = {p for p in self.removed if coverage[p] == 1}
        return first, last


def _replay(
    method: str,
    order: list[_Change],
    initial: Counter[str],
    outcomes: Mapping[str, bool],
    budget: int,
) -> ReviewRun:
    coverage = initial.copy()
    steps: list[ReviewStep] = []

    def priority(change: _Change) -> tuple[int, int, str]:
        first, last = change.impact(coverage)
        return -len(first), len(last), change.key

    for _ in range(min(budget, len(order))):
        change = min(order, key=priority) if method == "priority" else order[0]
        order.remove(change)
        first, last = change.impact(coverage)
        # Only the selected posting reveals an outcome. A rejection costs one review.
        confirmed = outcomes[change.key]
        if type(confirmed) is not bool:
            raise ValueError("A reviewed posting needs a boolean outcome.")
        steps.append(
            ReviewStep(
                change.key, change.frequency, tuple(sorted(first)), tuple(sorted(last)), confirmed
            )
        )
        if confirmed:
            coverage.update(change.added)
            coverage.subtract(change.removed)

    served = {person for person, count in coverage.items() if count}
    gained = tuple(sorted(served - initial.keys()))
    lost = tuple(sorted(initial.keys() - served))
    return ReviewRun(method, tuple(steps), gained, lost)


def compare_reviews(
    fixed: Iterable[Lead],
    edits: Iterable[Correction],
    outcomes: Mapping[str, bool],
    *,
    budget: int,
    seed: int,
) -> tuple[ReviewRun, ...]:
    """Replay the same budget with recalculated priority, frequency and seeded random order.

    Fixed leads come from postings outside the review queue. A true outcome replaces
    one posting's leads. Compare the final week to the unedited week in every run.
    """
    if type(budget) is not int or budget < 0:
        raise ValueError("The review budget must be a nonnegative integer.")

    # Count each posting once per person, even when it appears on several days.
    initial = Counter({lead.person for lead in fixed})
    changes: dict[str, _Change] = {}
    for edit in edits:
        if edit.key in changes:
            raise ValueError("Only one correction per posting is allowed.")
        before = {lead.person for lead in edit.before}
        after = {lead.person for lead in edit.proposed}
        initial.update(before)
        frequency = len(set(edit.before) ^ set(edit.proposed))
        changes[edit.key] = _Change(edit.key, frequency, after - before, before - after)
    if changes.keys() != set(outcomes):
        raise ValueError("Supply exactly one outcome per posting in the queue.")

    by_key = sorted(changes.values(), key=lambda change: change.key)
    frequent = sorted(by_key, key=lambda change: -change.frequency)
    shuffled = by_key.copy()
    Random(seed).shuffle(shuffled)
    return (
        _replay("priority", by_key, initial, outcomes, budget),
        _replay("frequency", frequent, initial, outcomes, budget),
        _replay("random", shuffled, initial, outcomes, budget),
    )
