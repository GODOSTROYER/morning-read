"""Choose the corpus from a capture, freeze it, check it, and take an opening out of it.

A frozen file is never edited. The one exception is an employer's removal request (`remove`).
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import ValidationError

from morning_read.capture import (
    SOURCES,
    dump_json,
    load_boards,
    payload_path,
    raw_paths,
    read_snapshot,
    write_file,
)
from morning_read.config import Settings
from morning_read.mornings import mornings, pools
from morning_read.schemas import CorpusLock, Opening, Removal, RoleFamily
from morning_read.text import Cities, TitleFamilies, canonical_text

IN_INDIA: Final = 640
ABROAD: Final = 60
COMPANY_CAP: Final = 56
CAP_PERCENT: Final = 8
TARGET_FLOOR: Final = 600
FLOOR: Final = 400
INVENTED: Final = 120

Kind = Literal["public", "invented"]


# --------------------------------------------------------------------------------------
# Choosing
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    opening: Opening
    family: RoleFamily
    in_india: bool


@dataclass(frozen=True)
class Choice:
    openings: tuple[Opening, ...]
    cap: int
    after_cap: Mapping[str, int]
    """India candidates per family, once no company has more than the cap."""
    chosen: Mapping[str, int]
    """Chosen India openings per family."""
    abroad: int


def choose(candidates: Iterable[Candidate], seed: int, cap: int = COMPANY_CAP) -> Choice:
    """The corpus rule of docs/DATA.md section 3.

    The company cap is 8% of the actual size, so it is lowered until the result obeys it.
    """
    known: dict[str, Candidate] = {}
    for candidate in sorted(candidates, key=lambda c: c.opening.opening_id):
        known.setdefault(candidate.opening.content_hash, candidate)
    pool = list(known.values())
    # Tests of tiny corpora pass a cap above the usual one, which is then taken as it is.
    while True:
        choice = _choose(pool, seed, cap)
        most = max(Counter(o.company for o in choice.openings).values(), default=0)
        allowed = CAP_PERCENT * len(choice.openings) // 100
        if most <= allowed or cap > COMPANY_CAP or cap == 1:
            return choice
        cap = max(1, min(cap - 1, allowed))


def _choose(pool: Sequence[Candidate], seed: int, cap: int) -> Choice:
    rng = random.Random(seed)
    india = _capped([c for c in pool if c.in_india], rng, cap, Counter())
    families: dict[str, list[Candidate]] = {}
    for candidate in india:
        families.setdefault(candidate.family, []).append(candidate)
    after_cap = {name: len(families[name]) for name in sorted(families)}
    shares = _in_proportion(after_cap, IN_INDIA)
    chosen = [c for name in sorted(families) for c in rng.sample(families[name], shares[name])]
    taken = Counter(c.opening.company for c in chosen)
    abroad = _capped([c for c in pool if not c.in_india], rng, cap, taken)[:ABROAD]
    openings = sorted((c.opening for c in (*chosen, *abroad)), key=lambda o: o.opening_id)
    return Choice(tuple(openings), cap, after_cap, shares, len(abroad))


def _capped(
    candidates: list[Candidate], rng: random.Random, cap: int, taken: Counter[str]
) -> list[Candidate]:
    """The candidates in random order, without those above the cap of their company."""
    counts = Counter(taken)
    kept = []
    for candidate in rng.sample(candidates, len(candidates)):
        if counts[candidate.opening.company] < cap:
            counts[candidate.opening.company] += 1
            kept.append(candidate)
    return kept


def _in_proportion(counts: Mapping[str, int], size: int) -> dict[str, int]:
    """Whole shares of `size` in proportion to the counts, by largest remainder."""
    total = sum(counts.values())
    if total <= size:
        return dict(counts)
    shares = {name: size * count // total for name, count in counts.items()}
    by_remainder = sorted(counts, key=lambda name: (-(size * counts[name] % total), name))
    for name in by_remainder[: size - sum(shares.values())]:
        shares[name] += 1
    return shares


# --------------------------------------------------------------------------------------
# Freezing
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FreezeReport:
    listed: int
    in_india: int
    by_family: Mapping[str, int]
    """All India openings by family, `other` included."""
    choice: Choice


def freeze(settings: Settings, date: str, seed: int, cap: int = COMPANY_CAP) -> FreezeReport:
    """Choose the corpus from the capture of `date` and write `data/frozen/`. Works once."""
    if (settings.frozen / "LOCK.json").exists():
        raise ValueError("the corpus is already frozen; a frozen file is never edited")
    snapshot = read_snapshot(settings, date)
    if snapshot is None:
        raise ValueError(f"no capture of {date}; run `mr capture --date {date}` first")
    cities = Cities.load(settings.data / "cities.yaml")
    titles = TitleFamilies.load(settings.data / "title_families.yaml")
    companies = {(b.ats, b.board): b.company for b in load_boards(settings)}
    removed = {removal.opening_id for removal in read_removals(settings)}

    listed = 0
    by_family: Counter[str] = Counter()
    candidates = []
    for poll in snapshot.polls:
        if not poll.openings:
            continue
        payload = json.loads(payload_path(settings, date, poll.ats, poll.board).read_text("utf-8"))
        for posting in SOURCES[poll.ats].parse(poll.board, payload):
            listed += 1
            countries = {m.place.country for m in cities.find(posting.location_text)}
            family = titles.family(posting.title)
            if "India" in countries:
                by_family[family] += 1
            published = posting.published_at
            if family == "other" or not countries or published is None or published > date:
                continue
            if posting.opening_id in removed or not canonical_text(posting.raw_text):
                continue
            opening = Opening(
                opening_id=posting.opening_id,
                ats=posting.ats,
                board=posting.board,
                company=companies[poll.ats, poll.board],
                title=posting.title,
                location_text=posting.location_text,
                url=posting.url,
                published_at=published,
                published_is_last=posting.published_is_last,
                captured_at=date,
                last_seen_live_at=date,
                content_hash=poll.openings[posting.opening_id],
                synthetic=False,
            )
            candidates.append(Candidate(opening, family, "India" in countries))
    choice = choose(candidates, seed, cap)
    write_corpus(settings, choice.openings, "public", date)
    families = dict(sorted(by_family.items()))
    return FreezeReport(listed, sum(by_family.values()), families, choice)


def write_corpus(settings: Settings, openings: Iterable[Opening], kind: Kind, date: str) -> None:
    """Write `openings.jsonl`, `LOCK.json` and, if there is none, an empty `removals.jsonl`."""
    rows = sorted(openings, key=lambda opening: opening.opening_id)
    text = "".join(dump_json(row.row()) + "\n" for row in rows)
    write_file(settings.frozen / "openings.jsonl", text)
    removals = settings.data / "removals.jsonl"
    if not removals.exists():
        write_file(removals, "")
    _write_lock(settings, kind, date, len(rows), _frozen_names(settings))


# --------------------------------------------------------------------------------------
# Reading and locking
# --------------------------------------------------------------------------------------


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text("utf-8").split("\n") if line.strip()]


def read_openings(settings: Settings) -> list[Opening]:
    path = settings.frozen / "openings.jsonl"
    return [Opening.model_validate_json(line) for line in _lines(path)]


def read_removals(settings: Settings) -> list[Removal]:
    path = settings.data / "removals.jsonl"
    return [Removal.model_validate_json(line) for line in _lines(path)] if path.exists() else []


def read_lock(settings: Settings) -> CorpusLock:
    return CorpusLock.model_validate_json((settings.frozen / "LOCK.json").read_text("utf-8"))


def file_hash(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _frozen_names(settings: Settings) -> list[str]:
    return sorted(path.name for path in settings.frozen.glob("*.jsonl"))


def _write_lock(settings: Settings, kind: Kind, date: str, count: int, names: list[str]) -> None:
    lock = CorpusLock(
        version=1,
        corpus_kind=kind,
        target_met=count >= TARGET_FLOOR,
        capture_date=date,
        n_openings=count,
        files={name: file_hash(settings.frozen / name) for name in names},
    )
    text = json.dumps(lock.row(), indent=2, sort_keys=True) + "\n"
    write_file(settings.frozen / "LOCK.json", text)


def _lock_problems(settings: Settings, lock: CorpusLock) -> list[str]:
    problems = []
    for name, digest in sorted(lock.files.items()):
        path = settings.frozen / name
        if not path.is_file():
            problems.append(f"data/frozen/{name} is missing")
        elif file_hash(path) != digest:
            problems.append(f"data/frozen/{name} does not match LOCK.json")
    return problems


def lock_new_files(settings: Settings) -> list[str]:
    """Add files that a later milestone froze, such as `people.jsonl`, to `LOCK.json`.

    A file that is already listed must still match: a lock is never renewed over an edit.
    """
    lock = read_lock(settings)
    problems = _lock_problems(settings, lock)
    if problems:
        raise ValueError("; ".join(problems))
    new = [name for name in _frozen_names(settings) if name not in lock.files]
    if new:
        names = sorted([*lock.files, *new])
        _write_lock(settings, lock.corpus_kind, lock.capture_date, lock.n_openings, names)
    return new


# --------------------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------------------


@dataclass
class Verified:
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def verify(settings: Settings) -> Verified:
    """Check the frozen corpus against the floors of docs/DATA.md section 3."""
    found = Verified()
    lock = read_lock(settings)
    found.problems += _lock_problems(settings, lock)
    for name in _frozen_names(settings):
        if name not in lock.files:
            found.problems.append(f"data/frozen/{name} is not in LOCK.json; run `mr corpus-lock`")

    rows: list[Opening] = []
    path = settings.frozen / "openings.jsonl"
    for number, line in enumerate(_lines(path) if path.is_file() else [], start=1):
        try:
            rows.append(Opening.model_validate_json(line))
        except ValidationError as error:
            keys = ", ".join(
                sorted({str(e["loc"][0]) if e["loc"] else "row" for e in error.errors()})
            )
            found.problems.append(f"openings.jsonl row {number}: {keys}")
    removed = {removal.opening_id for removal in read_removals(settings)}
    _check_rows(found, rows, lock, removed)
    _check_size(found, rows, lock, len(removed))

    days = mornings(lock.capture_date)
    for number, pool in pools(rows, lock.capture_date).items():
        found.notes.append(f"morning {number} ({days[number - 1]}): {len(pool)} openings")
        if not pool:
            found.problems.append(f"morning {number} has no opening")
    return found


def _check_rows(found: Verified, rows: list[Opening], lock: CorpusLock, removed: set[str]) -> None:
    ids = [row.opening_id for row in rows]
    if ids != sorted(set(ids)):
        found.problems.append("openings are not in order of a unique opening_id")
    if len({row.content_hash for row in rows}) != len(rows):
        found.problems.append("two openings share a content_hash")
    if len(rows) != lock.n_openings:
        found.problems.append(f"{len(rows)} openings, LOCK.json says {lock.n_openings}")
    if any(row.published_at > lock.capture_date for row in rows):
        found.problems.append("an opening was published after the capture")
    if any(row.synthetic != (lock.corpus_kind == "invented") for row in rows):
        found.problems.append(f"an opening is marked wrongly for a {lock.corpus_kind} corpus")
    for opening_id in sorted(removed.intersection(ids)):
        found.problems.append(f"{opening_id} was removed and is back")


def _check_size(found: Verified, rows: list[Opening], lock: CorpusLock, removed: int) -> None:
    count = len(rows)
    found.notes.append(f"corpus: {lock.corpus_kind}, {count} openings, {removed} removed")
    # An employer's removal must not turn a corpus that passed into one that fails its cap.
    size = count + removed
    for company, number in sorted(Counter(row.company for row in rows).items()):
        if 100 * number > CAP_PERCENT * size:
            found.problems.append(f"{company} has {number} of {size} openings, above 8%")
    if lock.corpus_kind == "invented":
        if size != INVENTED:
            found.problems.append(f"an invented corpus has {INVENTED} openings, not {size}")
        return
    if lock.target_met != (count >= TARGET_FLOOR):
        found.problems.append("target_met in LOCK.json is wrong")
    if count < FLOOR:
        found.problems.append(f"{count} openings, below the floor of {FLOOR}")
    met = "PASS" if count >= TARGET_FLOOR else "MISSED"
    found.notes.append(f"target of {TARGET_FLOOR} or more openings: {met}")


# --------------------------------------------------------------------------------------
# Removing
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Removed:
    changed: list[str]
    left_in: list[str]
    """Files that still name the opening and are rebuilt rather than edited: the reports."""


_GONE: Final = object()


def remove(settings: Settings, opening_id: str, date: str) -> Removed:
    """Take out an opening, its spans and its recorded answers, at its employer's request."""
    lock = read_lock(settings)
    problems = _lock_problems(settings, lock)
    if problems:
        raise ValueError("; ".join(problems))
    openings = read_openings(settings)
    row = next((row for row in openings if row.opening_id == opening_id), None)
    if row is None:
        raise ValueError(f"{opening_id} is not in the corpus")
    trace = _trace([opening_id, row.content_hash])
    trace = _trace([opening_id, row.content_hash, *_own_refs(settings, trace)])

    changed = []
    human = settings.root / "evals" / "human"
    paths = [*settings.fixtures.rglob("*.jsonl"), *human.rglob("*.jsonl")]
    for path in sorted([*paths, *settings.frozen.glob("*.jsonl")]):
        if _remove_from(path, trace):
            changed.append(path.relative_to(settings.root).as_posix())
    removals = [*read_removals(settings), Removal(opening_id=opening_id, removed_at=date)]
    text = "".join(
        dump_json(removal.row()) + "\n" for removal in sorted(removals, key=lambda r: r.opening_id)
    )
    write_file(settings.data / "removals.jsonl", text)
    _write_lock(
        settings, lock.corpus_kind, lock.capture_date, len(openings) - 1, sorted(lock.files)
    )
    for path in raw_paths(settings, row.content_hash):
        path.unlink(missing_ok=True)
    return Removed(changed, _files_with(settings, trace))


def _trace(names: Iterable[str]) -> re.Pattern[str]:
    """Finds any of the names, also inside a longer text, but not as the start of a longer id."""
    return re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, names))})(?![\w-])")


def _own_refs(settings: Settings, trace: re.Pattern[str]) -> list[str]:
    """Other input hashes that only answers about this opening use, such as that of its text."""
    own: set[str] = set()
    shared: set[str] = set()
    for path in settings.fixtures.rglob("*.jsonl"):
        for line in _lines(path):
            refs = json.loads(line).get("input_refs", {})
            (own if trace.search(line) else shared).update(refs.values())
    return sorted(own - shared)


def _remove_from(path: Path, trace: re.Pattern[str]) -> bool:
    before = path.read_text("utf-8")
    kept = []
    for line in _lines(path):
        if trace.search(line):
            rest = _without(json.loads(line), trace)
            if rest is _GONE:
                continue
            line = dump_json(rest)
        kept.append(line + "\n")
    after = "".join(kept)
    if after == before:
        return False
    write_file(path, after)
    return True


def _without(value: Any, trace: re.Pattern[str]) -> Any:
    """The value without the opening. A record about it goes; a list only loses its entry."""
    if isinstance(value, str):
        return _GONE if trace.search(value) else value
    if isinstance(value, list):
        return [rest for entry in value if (rest := _without(entry, trace)) is not _GONE]
    if isinstance(value, dict):
        rest = {key: _without(child, trace) for key, child in value.items()}
        gone = any(child is _GONE for child in rest.values()) or any(map(trace.search, value))
        return _GONE if gone else rest
    return value


def _files_with(settings: Settings, trace: re.Pattern[str]) -> list[str]:
    folders = (settings.frozen, settings.fixtures, settings.root / "evals", settings.reports)
    found = [
        path.relative_to(settings.root).as_posix()
        for folder in folders
        for path in folder.rglob("*")
        if path.suffix in (".json", ".jsonl", ".md", ".yaml", ".html")
        and trace.search(path.read_text("utf-8"))
    ]
    return sorted(found)
