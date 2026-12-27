"""Count top-five slots with remote eligibility applied before or after ranking."""

from collections import Counter
from pathlib import Path

from .matches import _rank, _terms
from .sources import _csv

_COLUMNS = ("job_id", "job_title", "skills_required", "remote_option")


def probe(path: Path) -> dict[str, int]:
    """Query once per title, withholding its first posting by text ID. No relevance labels."""
    documents: dict[str, Counter[str]] = {}
    flags: dict[str, str] = {}
    queries: dict[str, str] = {}
    for row in _csv(path, "future_jobs_dataset.csv", _COLUMNS):
        key, title = row["job_id"], row["job_title"]
        if not key or key in documents:
            raise ValueError("Expected distinct nonempty job IDs")
        documents[key] = Counter(_terms(title + " " + row["skills_required"]))
        flags[key] = row["remote_option"]
        if title:
            queries[title] = min(key, queries.get(title, key))
    if not queries:
        raise ValueError("Expected at least one nonempty job title")

    yes = {key for key, flag in flags.items() if flag == "Yes"}
    no = sum(flag == "No" for flag in flags.values())
    counts = dict(
        rows=len(flags),
        yes=len(yes),
        no=no,
        unknown=len(flags) - len(yes) - no,
        queries=len(queries),
        raw_slots=0,
        raw_violations=0,
        raw_unsafe_queries=0,
        before_slots=0,
        after_slots=0,
        before_violations=0,
        after_violations=0,
        lost_slots=0,
        more=0,
        same=0,
        fewer=0,
        before_empty=0,
        after_empty=0,
        recovered=0,
    )
    ordered = sorted(documents)
    for title, held_out in queries.items():
        terms = set(_terms(title))
        pool = {key: documents[key] for key in ordered if key != held_out}
        eligible = {key: doc for key, doc in pool.items() if key in yes}
        raw = list(_rank(pool, terms))[:5]
        after = [key for key in raw if key in yes]
        before = list(_rank(eligible, terms))[:5]
        for name, hits in (("raw", raw), ("before", before), ("after", after)):
            counts[name + "_slots"] += len(hits)
            counts[name + "_violations"] += sum(flags[key] != "Yes" for key in hits)
        counts["raw_unsafe_queries"] += any(flags[key] != "Yes" for key in raw)
        counts["lost_slots"] += max(0, len(before) - len(after))
        counts["more"] += len(before) > len(after)
        counts["same"] += len(before) == len(after)
        counts["fewer"] += len(before) < len(after)
        counts["before_empty"] += not before
        counts["after_empty"] += not after
        counts["recovered"] += bool(before) and not after
    return counts
