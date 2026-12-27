"""Hold out one task per occupation for retrieval against individual sibling tasks."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .holdout import clean_duties, near_duplicates
from .sources import _csv

_CODE = "O*NET-SOC Code"
_MEMBER = "db_31_1_csv/task_statements.csv"


@dataclass(frozen=True)
class Task:
    """Use only duties for retrieval. Code and title are hidden metadata."""

    code: str
    title: str
    duties: str


@dataclass(frozen=True)
class TaskSplit:
    queries: tuple[Task, ...]
    gallery: tuple[Task, ...]
    counts: dict[str, int]


def _order(task: Task) -> tuple[bytes, str]:
    return sha256(task.duties.encode()).digest(), task.duties


def _mask(code: str, title: str, text: str) -> str:
    # Removing one label can expose the other. Each change removes at least one token.
    while True:
        masked = clean_duties(title, clean_duties(code, text))
        if masked == text:
            return masked
        text = masked


def task_split(path: Path) -> TaskSplit:
    """Split a verified onet.zip without using labels for sampling or tie breaks."""
    counts = dict(input=0, missing=0, shared=0, duplicate=0, singleton=0, capped=0)
    titles: dict[str, str] = {}
    owners: dict[str, set[str]] = defaultdict(set)
    rows: list[tuple[str, Task]] = []
    for row in _csv(path, _MEMBER, (_CODE, "Title", "Task")):
        counts["input"] += 1
        code, title = row[_CODE], row["Title"]
        raw = clean_duties("", row["Task"])
        if code and raw:
            owners[raw].add(code)
        duties = _mask(code, title, raw)
        if not code or not title or not duties:
            counts["missing"] += 1
            continue
        if titles.setdefault(code, title) != title:
            raise ValueError("Inconsistent occupation title in task statements")
        owners[duties].add(code)
        rows.append((raw, Task(code, title, duties)))

    # Check both forms. Masking can hide a shared task or create a new collision.
    groups: dict[str, set[Task]] = defaultdict(set)
    for raw, task in rows:
        if len(owners[raw]) > 1 or len(owners[task.duties]) > 1:
            counts["shared"] += 1
        elif task in groups[task.code]:
            counts["duplicate"] += 1
        else:
            groups[task.code].add(task)

    counts["occupations"] = len(titles)
    counts["singleton"] = sum(len(tasks) == 1 for tasks in groups.values())
    eligible = [sorted(tasks, key=_order) for tasks in groups.values() if len(tasks) >= 2]
    eligible.sort(key=lambda group: _order(group[0]))
    counts["eligible_occupations"] = len(eligible)
    counts["capped_occupations"] = max(0, len(eligible) - 1000)
    counts["capped"] = sum(map(len, eligible[1000:]))

    queries = [group[0] for group in eligible[:1000]]
    candidates = sorted((t for group in eligible[:1000] for t in group[1:]), key=_order)
    # Filter against all held-out tasks before checking remaining code support.
    near = near_duplicates((t.duties for t in candidates), (q.duties for q in queries))
    gallery = tuple(t for t in candidates if t.duties not in near)
    supported = {t.code for t in gallery}
    retained = tuple(q for q in queries if q.code in supported)
    counts.update(
        near=len(near),
        unsupported=len(queries) - len(retained),
        queries=len(retained),
        gallery=len(gallery),
    )
    return TaskSplit(retained, gallery, counts)
