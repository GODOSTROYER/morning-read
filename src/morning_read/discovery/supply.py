"""Pair five mornings of first choices using explicit eligibility and availability facts."""

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Opening:
    """One observation. The key is stable within the employer across captures."""

    key: str
    employer: str
    first_seen: int
    posted: int
    score: int
    eligible: frozenset[str]
    active: bool


def _active(job: Opening | None) -> bool:
    return job is not None and job.active


@dataclass(frozen=True)
class Morning:
    day: int
    person: str
    original: Opening | None
    expanded: Opening | None

    @property
    def rescued(self) -> bool:
        return _active(self.expanded) and not _active(self.original)

    @property
    def lost(self) -> bool:
        return _active(self.original) and not _active(self.expanded)

    @property
    def displaced(self) -> bool:
        return self.original is not None and self.expanded != self.original


@dataclass(frozen=True)
class SupplyReport:
    """Morning counts and distinct people. Availability does not establish usefulness."""

    rows: tuple[Morning, ...]
    rescued: int
    lost: int
    displaced: int
    unique_rescued: int
    unique_lost: int
    gained_people: int
    lost_people: int
    employers: tuple[str, ...]
    top_person: str | None
    top_employer: str | None
    net_without_person: int
    net_without_employer: int

    @property
    def net(self) -> int:
        return self.rescued - self.lost


def _top(counts: Counter[str]) -> str | None:
    return min(counts, key=lambda key: (-counts[key], key), default=None)


def _valid_id(value: str) -> bool:
    return isinstance(value, str) and bool(value) and value.strip() == value


class SupplyReplay:
    """Lock the roster and both source lists before accepting daily captures."""

    def __init__(
        self, people: tuple[str, ...], original: tuple[str, ...], added: tuple[str, ...]
    ) -> None:
        sources = (*original, *added)
        for group in (people, sources):
            if not all(map(_valid_id, group)) or len(set(group)) != len(group):
                raise ValueError("Use distinct nonblank people and disjoint employer lists.")
        self._people = tuple(people)
        self._original = frozenset(original)
        self._sources = frozenset(sources)
        self._seen: set[tuple[str, str]] = set()
        self._days: list[tuple[Opening, ...]] = []
        self._rows: list[Morning] = []

    def _pair(
        self, day: int, jobs: tuple[Opening, ...], omit: str | None = None
    ) -> tuple[Morning, ...]:
        # Both pools scan the same order. Only the first eligible choice gets an
        # availability check, so a stale opening can crowd out an active one.
        rows = []
        for person in self._people:
            eligible = [job for job in jobs if person in job.eligible and job.employer != omit]
            original = next((job for job in eligible if job.employer in self._original), None)
            rows.append(Morning(day, person, original, eligible[0] if eligible else None))
        return tuple(rows)

    def seal(self, day: int, openings: tuple[Opening, ...]) -> tuple[Morning, ...]:
        """Seal one batch atomically. Posting dates never determine capture order."""
        if type(day) is not int or day != len(self._days) + 1 or day > 5:
            raise ValueError("Seal mornings once each in order from 1 through 5.")
        batch: dict[tuple[str, str], Opening] = {}
        for job in openings:
            if (
                type(job.first_seen) is not int
                or job.first_seen != day
                or type(job.posted) is not int
                or job.posted > day
            ):
                raise ValueError("An opening must be captured today and posted by today.")
            if (
                not _valid_id(job.key)
                or job.employer not in self._sources
                or not isinstance(job.eligible, frozenset)
                or not job.eligible.issubset(self._people)
                or type(job.score) is not int
                or type(job.active) is not bool
            ):
                raise ValueError(
                    "Check the opening ID, employer, eligible people, score and status."
                )
            key = (job.employer, job.key)
            if key in batch and batch[key] != job:
                raise ValueError("Conflicting observations for the same opening and day.")
            batch[key] = job

        fresh = (job for key, job in batch.items() if key not in self._seen)
        jobs = tuple(sorted(fresh, key=lambda j: (-j.score, j.employer, j.key)))
        rows = self._pair(day, jobs)
        self._seen.update(batch)
        self._days.append(jobs)
        self._rows.extend(rows)
        return rows

    def report(self) -> SupplyReport:
        """Compare the complete paired week and repeat without the largest contributors."""
        if len(self._days) != 5:
            raise ValueError("Seal all five mornings before comparing the week.")
        rows = tuple(self._rows)
        wins = Counter(row.person for row in rows if row.rescued)
        losses = Counter(row.person for row in rows if row.lost)
        employers = Counter(
            row.expanded.employer for row in rows if row.rescued and row.expanded is not None
        )
        before = {row.person for row in rows if _active(row.original)}
        after = {row.person for row in rows if _active(row.expanded)}
        person = _top(wins)
        employer = _top(employers)
        net = wins.total() - losses.total()
        without_employer = net
        if employer is not None:
            without_employer = sum(
                row.rescued - row.lost
                for day, jobs in enumerate(self._days, 1)
                for row in self._pair(day, jobs, omit=employer)
            )
        return SupplyReport(
            rows=rows,
            rescued=wins.total(),
            lost=losses.total(),
            displaced=sum(row.displaced for row in rows),
            unique_rescued=len(wins),
            unique_lost=len(losses),
            gained_people=len(after - before),
            lost_people=len(before - after),
            employers=tuple(sorted(employers)),
            top_person=person,
            top_employer=employer,
            net_without_person=net if person is None else net - wins[person] + losses[person],
            net_without_employer=without_employer,
        )


def replay_supply(
    people: tuple[str, ...],
    original: tuple[str, ...],
    added: tuple[str, ...],
    openings: tuple[Opening, ...],
) -> SupplyReport:
    """Replay recorded batches, including days on which nothing arrived."""
    week = SupplyReplay(people, original, added)
    days: dict[int, list[Opening]] = {day: [] for day in range(1, 6)}
    for job in openings:
        if type(job.first_seen) is not int or job.first_seen not in days:
            raise ValueError("Capture day must be an integer from 1 through 5.")
        days[job.first_seen].append(job)
    for day, jobs in days.items():
        week.seal(day, tuple(jobs))
    return week.report()
