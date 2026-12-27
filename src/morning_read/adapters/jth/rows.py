"""Load the file, keep the processes that can be labelled, and split them by date."""

from __future__ import annotations

import csv
import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .columns import COLUMNS

FOLLOW_UP_DAYS = 60


@dataclass(frozen=True)
class Process:
    """One résumé sent to one company. Days are proleptic ordinals."""

    candidate: str
    job: str
    sent: int
    interviewed: bool
    """An interview was recorded within 60 days. A missing one is not a company's no."""
    cells: Mapping[str, str]
    """The file's own cells for the columns that inputs read."""


@dataclass(frozen=True)
class Loaded:
    processes: tuple[Process, ...]
    """Eligible processes, oldest first."""
    dropped: dict[str, int]
    rows: int
    as_of: int
    """The last day the file is taken to cover."""


@dataclass(frozen=True)
class Split:
    train: tuple[Process, ...]
    calibrate: tuple[Process, ...]
    test: tuple[Process, ...]
    dropped: dict[str, int]


def _day(text: str, line: int, column: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    try:
        return dt.date.fromisoformat(text[:10]).toordinal()
    except ValueError:
        raise ValueError(f"line {line}: {column} is not a YYYY-MM-DD date") from None


def load(path: Path, inputs: Iterable[str], as_of: dt.date | None = None) -> Loaded:
    """Read one CSV with one row per process. ``inputs`` are the file's columns to keep.

    Without ``as_of``, the file is taken to end on its latest sent or interview date.
    """
    if not path.is_file():
        raise ValueError(f"{path} is not a file; give one CSV with one row per process")
    kept = sorted(set(inputs))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        missing = sorted({*COLUMNS.values(), *kept} - set(header))
        if missing:
            raise ValueError(
                f"missing columns: {', '.join(missing)}. "
                "Correct the map in src/morning_read/adapters/jth/columns.py"
            )
        read = []
        for row in reader:
            cells = {name: row[name] or "" for name in {*COLUMNS.values(), *kept}}
            sent = _day(cells[COLUMNS["sent"]], reader.line_num, COLUMNS["sent"])
            seen = _day(cells[COLUMNS["interview"]], reader.line_num, COLUMNS["interview"])
            read.append((cells, sent, seen))
    known = [day for _, sent, seen in read for day in (sent, seen) if day is not None]
    end = as_of.toordinal() if as_of else max(known, default=0)
    dropped = {
        "no candidate or job id": 0,
        "no sent date": 0,
        "under 60 days of follow-up": 0,
        "interview dated before the résumé was sent": 0,
    }
    processes = []
    for cells, sent, seen in read:
        candidate, job = cells[COLUMNS["candidate"]].strip(), cells[COLUMNS["job"]].strip()
        if not candidate or not job:
            dropped["no candidate or job id"] += 1
        elif sent is None:
            dropped["no sent date"] += 1
        elif sent + FOLLOW_UP_DAYS > end:
            dropped["under 60 days of follow-up"] += 1
        elif seen is not None and seen < sent:
            dropped["interview dated before the résumé was sent"] += 1
        else:
            label = seen is not None and seen - sent <= FOLLOW_UP_DAYS
            processes.append(
                Process(candidate, job, sent, label, {name: cells[name] for name in kept})
            )
    processes.sort(key=lambda p: (p.sent, p.job, p.candidate))
    return Loaded(tuple(processes), dropped, len(read), end)


def split(processes: Sequence[Process]) -> Split:
    """60% train, 20% calibrate, 20% test by each row's own sent date, then the exclusions.

    Rows sent on the day a block starts all belong to that block, so no day is in two blocks.
    A pair counts as seen if any row of an earlier block has it, also a row that is then dropped.
    """
    ordered = sorted(processes, key=lambda p: (p.sent, p.job, p.candidate))
    n = len(ordered)
    if n < 5:
        raise ValueError(f"{n} eligible processes are too few to split")
    starts = ordered[n * 60 // 100].sent, ordered[n * 80 // 100].sent
    blocks: tuple[list[Process], ...] = ([], [], [])
    for process in ordered:
        blocks[sum(process.sent >= start for start in starts)].append(process)
    dropped = {}
    seen: set[tuple[str, str]] = set()
    kept = []
    for name, block, following in zip(
        ("train", "calibrate", "test"), blocks, (*starts, None), strict=True
    ):
        fresh = [p for p in block if (p.candidate, p.job) not in seen]
        rows = [p for p in fresh if following is None or p.sent + FOLLOW_UP_DAYS <= following]
        if name != "train":
            dropped[f"{name}: pair seen in an earlier block"] = len(block) - len(fresh)
        if following is not None:
            dropped[f"{name}: 60 days end after the next block starts"] = len(fresh) - len(rows)
        if not rows:
            raise ValueError(f"no rows are left in the {name} block")
        seen |= {(p.candidate, p.job) for p in block}
        kept.append(tuple(rows))
    return Split(kept[0], kept[1], kept[2], dropped)
