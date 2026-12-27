"""Compare a chosen duty with an entire posting in an invented catalogue."""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from math import log1p

DUTIES = (
    "Build streaming pipelines and replay failed events.",
    "Design billing dashboards for subscription renewals.",
    "Reduce warehouse costs and improve query speed.",
)
ORIGINAL = "Data Engineer. Bengaluru. Office five days a week. " + " ".join(DUTIES)
_REMOTE = "Remote from India"
_STOP = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "of",
    "on",
    "or",
    "our",
    "that",
    "the",
    "these",
    "this",
    "to",
    "we",
    "with",
    "you",
    "your",
}


@dataclass(frozen=True)
class Match:
    title: str
    duty: str
    words: tuple[str, ...]
    whole_rank: int | None
    duty_rank: int | None
    warning: str | None


@dataclass(frozen=True)
class Blocked:
    title: str
    duty: str
    reason: str


@dataclass(frozen=True)
class Comparison:
    whole: tuple[Match, ...]
    duty: tuple[Match, ...]
    displaced: tuple[Match, ...]
    blocked: tuple[Blocked, ...]
    limitation: str = (
        "Shared words can describe different work. All results allow remote work from India. "
        "Check hours and experience separately for each role."
    )


@dataclass(frozen=True)
class _Role:
    title: str
    duty: str
    location: str
    warning: str | None = None


_ROLES = (
    _Role("Data Engineer", " ".join(DUTIES), "Onsite in Bengaluru five days a week."),
    _Role(
        "Platform Engineer",
        "Replay failed events and monitor streaming pipelines for a payment service.",
        _REMOTE,
    ),
    _Role(
        "Revenue Analyst",
        "Design dashboards for subscription renewals and explain monthly billing changes.",
        _REMOTE,
    ),
    _Role(
        "Database Specialist",
        "Improve query speed with indexes. Reduce compute costs for the warehouse team.",
        _REMOTE,
    ),
    _Role(
        "Analytics Engineer",
        "Build warehouse dashboards with billing data. Monitor compute costs and model subscription trends.",
        _REMOTE,
    ),
    _Role(
        "Reliability Engineer",
        "Trace failed events in production and build incident recovery tools.",
        _REMOTE,
    ),
    _Role(
        "Data Infrastructure Engineer",
        "Improve warehouse data pipelines and monitor query speed during nightly imports.",
        _REMOTE,
    ),
    _Role(
        "Customer Operations Analyst",
        "Forecast renewals and investigate failed payments with the billing team.",
        _REMOTE,
    ),
    _Role(
        "Playback Developer",
        "Measure streaming quality, replay video clips and debug player events.",
        _REMOTE,
        "Streaming and replay refer to video playback here.",
    ),
    _Role(
        "Product Analyst",
        "Build subscription dashboards and test pricing changes that reduce support costs.",
        _REMOTE,
    ),
    _Role("Streaming Engineer", DUTIES[0], "Hybrid with two office days a week."),
    _Role(
        "Event Operations Lead",
        "Recover failed events and build billing dashboards.",
        "Remote only in Canada.",
    ),
    _Role(
        "Cloud Data Engineer",
        "Build streaming pipelines for monthly renewals.",
        "Remote location unconfirmed.",
    ),
    _Role(
        "Support Engineer",
        "Monitor payment failures and help customers with subscription changes.",
        _REMOTE,
    ),
    _Role(
        "Query Optimization Engineer",
        "Reduce query time and improve database speed for analytics teams.",
        _REMOTE,
    ),
)


def _terms(text: str) -> list[str]:
    return [word for word in re.findall(r"[^\W_]+", text.lower()) if word not in _STOP]


def _rank[Key](docs: dict[Key, Counter[str]], terms: set[str]) -> dict[Key, int]:
    """BM25 with one vote per distinct query term. Catalogue order breaks ties."""
    if not docs:
        return {}
    n = len(docs)
    average = sum(doc.total() for doc in docs.values()) / n
    frequency = Counter(word for doc in docs.values() for word in doc)
    k, b = 1.2, 0.75
    scores = {}
    for role, doc in docs.items():
        shared = sorted(terms.intersection(doc))
        if shared:
            length = k * (1 - b + b * doc.total() / average)
            scores[role] = sum(
                log1p((n - frequency[word] + 0.5) / (frequency[word] + 0.5))
                * doc[word]
                * (k + 1)
                / (doc[word] + length)
                for word in shared
            )
    ordered = sorted(scores, key=scores.__getitem__, reverse=True)
    return {role: i for i, role in enumerate(ordered, 1)}


def compare(
    query: str, posting: str = ORIGINAL, *, excluded: Mapping[str, str] | None = None
) -> Comparison:
    """Apply location rules and any extra exclusions by title before ranking both queries."""
    docs = {}
    blocked = []
    for role in _ROLES:
        if role.location != _REMOTE:
            blocked.append(Blocked(role.title, role.duty, role.location))
        elif excluded and role.title in excluded:
            blocked.append(Blocked(role.title, role.duty, excluded[role.title]))
        else:
            docs[role] = Counter(_terms(f"{role.title} {role.duty}"))

    whole_terms, duty_terms = set(_terms(posting)), set(_terms(query))
    whole, duty = _rank(docs, whole_terms), _rank(docs, duty_terms)

    def show(ranks: dict[_Role, int], terms: set[str]) -> tuple[Match, ...]:
        return tuple(
            Match(
                role.title,
                role.duty,
                tuple(sorted(terms.intersection(docs[role]))),
                whole.get(role),
                duty.get(role),
                role.warning,
            )
            for role in list(ranks)[:5]
        )

    baseline = show(whole, whole_terms)
    displaced = tuple(hit for hit in baseline if hit.duty_rank is None or hit.duty_rank > 5)
    return Comparison(baseline, show(duty, duty_terms), displaced, tuple(blocked))
