"""Choose the corpus from a capture, freeze it, check it, and take an opening out of it.

A frozen file is never edited. The one exception is an employer's removal request (`remove`).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import re
import subprocess
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import ValidationError

from morning_read.capture import (
    SOURCES,
    Refetched,
    dump_json,
    load_boards,
    payload_path,
    raw_paths,
    raw_text,
    read_removals,
    read_snapshot,
    read_snapshots,
    stored_hash,
    without_removed,
    write_file,
)
from morning_read.config import Settings
from morning_read.mornings import REFETCH_STATUS, Sighting, mornings, pools
from morning_read.mornings import refetch_status as refetch_status
from morning_read.schemas import CorpusLock, Opening, Removal, RoleFamily
from morning_read.text import Cities, TitleFamilies, canonical_text

IN_INDIA: Final = 640
ABROAD: Final = 60
COMPANY_CAP: Final = 56
CAP_PERCENT: Final = 8
TARGET_FLOOR: Final = 600
FLOOR: Final = 400
INVENTED: Final = 120
NEAR: Final = 0.94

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


def lock_problems(settings: Settings) -> list[str]:
    """Every frozen file that is not the one `LOCK.json` lists."""
    return _lock_problems(settings, read_lock(settings))


def replace_locked(settings: Settings, files: Mapping[str, str]) -> None:
    """Write new text for files that are listed already, and their new hashes with it.

    Only `mr fields rebuild` calls this. The files must match the lock beforehand.
    """
    lock = read_lock(settings)
    problems = _lock_problems(settings, lock)
    problems += [f"data/frozen/{name} is not locked" for name in files if name not in lock.files]
    if problems:
        raise ValueError("; ".join(problems))
    for name, text in sorted(files.items()):
        write_file(settings.frozen / name, text)
    names = sorted(lock.files)
    _write_lock(settings, lock.corpus_kind, lock.capture_date, lock.n_openings, names)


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
    if lock.corpus_kind == "public":
        _check_companies(found, settings, rows)
    _check_size(found, rows, lock, len(removed))
    _check_status(found, settings, {row.opening_id for row in rows}, lock.capture_date)

    days = mornings(lock.capture_date)
    for number, pool in pools(rows, lock.capture_date).items():
        found.notes.append(f"morning {number} ({days[number - 1]}): {len(pool)} openings")
        if not pool:
            found.problems.append(f"morning {number} has no opening")
    return found


@dataclass(frozen=True)
class Texts:
    """Frozen openings by whether this disk holds the text and fields they were built from."""

    matching: tuple[str, ...]
    missing: tuple[str, ...]
    altered: tuple[str, ...]


def check_texts(settings: Settings) -> Texts:
    groups: dict[str, list[str]] = {"matching": [], "missing": [], "altered": []}
    for row in read_openings(settings):
        held = stored_hash(row.content_hash, settings)
        same = "matching" if held == row.content_hash else "altered"
        groups["missing" if held is None else same].append(row.opening_id)
    return Texts(**{name: tuple(ids) for name, ids in groups.items()})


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
    if any({row.captured_at, row.last_seen_live_at} != {lock.capture_date} for row in rows):
        found.problems.append("captured_at or last_seen_live_at is not the day of the capture")
    if any(row.synthetic != (lock.corpus_kind == "invented") for row in rows):
        found.problems.append(f"an opening is marked wrongly for a {lock.corpus_kind} corpus")
    for opening_id in sorted(removed.intersection(ids)):
        found.problems.append(f"{opening_id} was removed and is back")


def _check_companies(found: Verified, settings: Settings, rows: list[Opening]) -> None:
    listed = {(b.ats, b.board, b.company) for b in load_boards(settings)}
    for ats, board, company in sorted({(row.ats, row.board, row.company) for row in rows}):
        if (ats, board, company) not in listed:
            found.problems.append(f"{ats}:{board} ({company}) is not in boards.yaml")


def _check_status(found: Verified, settings: Settings, ids: set[str], captured: str) -> None:
    path = settings.data / REFETCH_STATUS
    seen: list[Sighting] = []
    for number, line in enumerate(_lines(path) if path.exists() else [], start=1):
        try:
            seen.append(Sighting.model_validate_json(line))
        except ValidationError:
            found.problems.append(f"{REFETCH_STATUS} row {number} is not a valid status")
    named = [row.opening_id for row in seen]
    if named != sorted(set(named)):
        found.problems.append(f"{REFETCH_STATUS} is not in order of a unique opening_id")
    for opening_id in sorted(set(named) - ids):
        found.problems.append(f"{REFETCH_STATUS}: {opening_id} is not in the corpus")
    if any(row.checked_at < captured for row in seen):
        found.problems.append(f"{REFETCH_STATUS} has a check from before the capture")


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
# What a refetch saw
# --------------------------------------------------------------------------------------


def write_refetch_status(settings: Settings, found: Refetched, date: str) -> dict[str, str]:
    """Record what the boards say now, outside the frozen files, which a refetch never edits.

    An opening is gone only after a second complete poll without it (docs/DATA.md section 3).
    One on a board that could not be read keeps its earlier row, or has none.
    """
    path = settings.data / REFETCH_STATUS
    earlier = [Sighting.model_validate_json(line) for line in _lines(path)] if path.exists() else []
    rows = {row.opening_id: row for row in earlier if row.opening_id in found.unread}
    absent_before = {row.opening_id for row in earlier if row.status in ("missed", "gone")}
    groups = (
        ("live", found.matching),
        ("missed", sorted(set(found.absent) - absent_before)),
        ("gone", sorted(absent_before.intersection(found.absent))),
        ("changed", found.changed),
    )
    for status, ids in groups:
        for opening_id in ids:
            rows[opening_id] = Sighting.model_validate(
                {"opening_id": opening_id, "checked_at": date, "status": status}
            )
    write_file(path, "".join(dump_json(rows[i].row()) + "\n" for i in sorted(rows)))
    return {opening_id: row.status for opening_id, row in sorted(rows.items())}


# --------------------------------------------------------------------------------------
# Near-duplicates
# --------------------------------------------------------------------------------------


def _near_path(settings: Settings) -> Path:
    return settings.data / "near_duplicates.jsonl"


def near_duplicates(settings: Settings) -> list[list[str]]:
    """Groups of openings of one company with one title and almost the same words.

    Each group starts with the first by id, and every other shares at least 94% of words with it.
    """
    alike: dict[tuple[str, str], list[list[tuple[str, list[str]]]]] = {}
    for row in read_openings(settings):
        text = raw_text(row.content_hash, settings)
        if text is None:
            raise ValueError(f"no raw text of {row.opening_id}; run `mr refetch` first")
        words = text.split()
        groups = alike.setdefault((row.company, row.title), [])
        for group in groups:
            if SequenceMatcher(None, group[0][1], words, autojunk=False).ratio() >= NEAR:
                group.append((row.opening_id, words))
                break
        else:
            groups.append([(row.opening_id, words)])
    return sorted(
        [opening_id for opening_id, _ in group]
        for groups in alike.values()
        for group in groups
        if len(group) > 1
    )


def _near_text(groups: Iterable[Sequence[str]]) -> str:
    return "".join(dump_json({"opening_ids": list(group)}) + "\n" for group in groups)


def write_near_duplicates(settings: Settings, groups: Iterable[Sequence[str]]) -> None:
    write_file(_near_path(settings), _near_text(groups))


def read_near_duplicates(settings: Settings) -> list[list[str]]:
    path = _near_path(settings)
    lines = _lines(path) if path.exists() else []
    return [_load(path, line)["opening_ids"] for line in lines]


# --------------------------------------------------------------------------------------
# Removing
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Removed:
    changed: list[str]
    """Files that were edited or deleted."""
    left_in: list[str]
    """Files that still name the opening, which this command does not edit."""
    matches: list[tuple[str, int, str]]
    """Where they do: the file, the line and what was found there."""


_GONE: Final = object()
OWN_BLOCKS: Final = ("posting_text", "read_a", "read_b")
"""Blocks of a request that are made from one posting. Every other block belongs to a person or
to the rules, and its hash must never lead to a deletion."""


def scored(settings: Settings) -> bool:
    """Whether the evaluation people have been scored with a policy, by the record of use.

    The self-test counts. Lines with the policy `none` do not: they are about reading only.
    """
    path = settings.root / "evals" / "panel_use.jsonl"
    lines = _lines(path) if path.is_file() else []
    return any(json.loads(line)["policy"] != "none" for line in lines)


_EDITED: Final = re.compile(
    r"data/frozen/(LOCK\.json|(openings|fields|reader_fields)\.jsonl)"
    r"|data/(removals|near_duplicates|refetch_status)\.jsonl"
    r"|evals/human/.*\.jsonl"
    r"|fixtures/(?!read_person/|read_message/|write_).*\.jsonl"
)


def edited_by_removal(name: str) -> bool:
    """Whether `remove` may edit this file of the repository, given relative to the root.

    Answers about people and messages name no posting, and the people are never touched.
    """
    return _EDITED.fullmatch(name) is not None


def remove(settings: Settings, opening_id: str, date: str) -> Removed:
    """Take out an opening, its spans, its raw text and its answers, at its employer's request.

    Edits the frozen files, the fixtures and the human grades, and everything under `data/raw/`
    and `work/`, then searches every tracked file. `people.jsonl` is never touched. The database is not edited: `mr build-db` must
    write a new file from the committed ones, since deleted rows can stay readable in an old one.
    """
    lock = read_lock(settings)
    problems = _lock_problems(settings, lock)
    if problems:
        raise ValueError("; ".join(problems))
    openings = read_openings(settings)
    row = next((row for row in openings if row.opening_id == opening_id), None)
    if row is None:
        raise ValueError(f"{opening_id} is not in the corpus")

    versions = {row.content_hash}
    for snapshot in read_snapshots(settings):
        for poll in snapshot.polls:
            versions |= {poll.openings[opening_id]} if opening_id in poll.openings else set()
    trace = _trace([opening_id, *versions])
    trace = _trace([opening_id, *versions, *_own_refs(settings, trace)])
    text = raw_text(row.content_hash, settings)
    earlier = [r for r in read_removals(settings) if r.opening_id != opening_id]
    removals = [*earlier, Removal(opening_id=opening_id, removed_at=date)]
    lines = (dump_json(r.row()) + "\n" for r in sorted(removals, key=lambda r: r.opening_id))

    # Every file is read and its new text made before any is written. A file that cannot be read
    # then stops the removal with nothing changed, and once it is mended this runs again; else the
    # frozen files could be edited and the lock not, which `remove` itself then refuses.
    try:
        plan = _plan(settings, opening_id, versions, trace)
    except ValueError as error:
        raise ValueError(f"{error}; nothing was removed: mend it and run this again") from error

    # Known as removed from here on, so that no capture brings it back.
    write_file(settings.data / "removals.jsonl", "".join(lines))
    for path in sorted(plan):
        if (new := plan[path]) is None:
            path.unlink()
        else:
            write_file(path, new)
    _write_lock(
        settings, lock.corpus_kind, lock.capture_date, len(openings) - 1, sorted(lock.files)
    )
    changed = [settings.data / "removals.jsonl", settings.frozen / "LOCK.json", *plan]
    names = sorted({path.relative_to(settings.root).as_posix() for path in changed})
    own_id = opening_id.split(":", 2)[2]
    matches = _matches(settings, trace, _trace([row.url]), _trace([own_id]), text)
    return Removed(names, sorted({path for path, _, _ in matches}), matches)


def _trace(names: Iterable[str]) -> re.Pattern[str]:
    """Finds any of the names, also inside a longer text, but not as the start of a longer id."""
    return re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, sorted(names)))})(?![\w-])")


def _own_refs(settings: Settings, trace: re.Pattern[str]) -> set[str]:
    """What only this opening's requests use: the hashes of its blocks, and their keys."""
    own: set[str] = set()
    shared: set[str] = set()
    requests: list[tuple[bool, dict[str, Any], str | None]] = []
    for path in (*settings.fixtures.rglob("*.jsonl"), *settings.live.rglob("*.jsonl")):
        for line in _lines(path):
            row = json.loads(line)
            # `posting_refs.jsonl` holds the hashes on the row itself.
            refs = row.get("input_refs", row)
            requests.append((trace.search(line) is not None, refs, row.get("key")))
    for path in settings.packs.glob("*.map.json"):
        for item in json.loads(path.read_text("utf-8"))["items"].values():
            refs = item["input_refs"]
            requests.append((any(map(trace.search, refs.values())), refs, item["key"]))
    for ours, refs, key in requests:
        hashes = {refs[name] for name in OWN_BLOCKS if refs.get(name)}
        (own if ours else shared).update(hashes, {key} if key else ())
    # Anything shorter than a hash could match, and so delete, what is not about this opening.
    return {name for name in own - shared if re.fullmatch(r"(sha256:)?[0-9a-f]{64}", name)}


Plan = dict[Path, str | None]
"""The new text of each file that a removal changes, or None for one that it deletes."""


def _read(path: Path, newline: str | None = None) -> str:
    try:
        with path.open(encoding="utf-8", newline=newline) as file:
            return file.read()
    except UnicodeDecodeError as error:
        raise ValueError(f"{path.as_posix()} is not UTF-8 text ({error.reason})") from error


def _load(path: Path, text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"{path.as_posix()} holds text that is not JSON ({error.msg})") from error


def _plan(
    settings: Settings, opening_id: str, versions: Iterable[str], trace: re.Pattern[str]
) -> Plan:
    """Every edit and deletion of a removal but the list of removals and the lock. Writes nothing."""
    plan: Plan = {}
    _plan_raw(plan, settings, opening_id, versions, trace)
    _plan_work(plan, settings, trace)
    human = settings.root / "evals" / "human"
    for folder in (settings.fixtures, human, settings.frozen):
        for path in sorted(folder.rglob("*.jsonl")):
            if edited_by_removal(path.relative_to(settings.root).as_posix()):
                _plan_lines(plan, path, trace)
    status = settings.data / REFETCH_STATUS
    if status.exists():
        _plan_lines(plan, status, trace)
    groups = read_near_duplicates(settings)
    kept = [[i for i in group if i != opening_id] for group in groups]
    if kept != groups:
        plan[_near_path(settings)] = _near_text([group for group in kept if len(group) > 1])
    return plan


def _plan_raw(
    plan: Plan,
    settings: Settings,
    opening_id: str,
    versions: Iterable[str],
    trace: re.Pattern[str],
) -> None:
    """Payloads and manifests lose the posting. Its texts and cached replies are deleted."""
    ats, board, own_id = opening_id.split(":", 2)
    gone = [path for version in versions for path in raw_paths(settings, version)]
    for body in sorted((settings.raw / "http").glob("*.json")):
        if own_id.encode() in body.read_bytes():  # without a cached reply, all of it is asked again
            gone += [body.with_suffix(".etag"), body]
    plan.update((path, None) for path in gone if path.exists())
    for path in sorted(settings.raw.glob(f"????-??-??/{ats}/{board}.json")):
        before = _load(path, _read(path))
        after = without_removed(before, ats, [opening_id])
        if after != before:
            plan[path] = dump_json(after) + "\n"
    for path in sorted(settings.raw.glob("????-??-??/manifest.json")):
        _plan_json(plan, path, trace)


def _plan_work(plan: Plan, settings: Settings, trace: re.Pattern[str]) -> None:
    """Packs that hold the posting go whole, with their answers: `mr packs export` makes new ones."""
    for path in sorted(settings.packs.glob("*.map.json")):
        if trace.search(_read(path)):
            name = path.name.removesuffix(".map.json") + ".json"
            parts = (settings.packs / name, settings.answers / name, path)
            plan.update((part, None) for part in parts if part.exists())
    for path in sorted(settings.work.rglob("*")):
        if path in plan or not path.is_file():
            continue
        if path.suffix == ".jsonl":
            _plan_lines(plan, path, trace)
        elif path.suffix == ".csv" and trace.search(_read(path)):
            _plan_sheet(plan, path, trace)
    if settings.pack_state.exists() and settings.pack_state not in plan:
        _plan_json(plan, settings.pack_state, trace)


def _plan_sheet(plan: Plan, path: Path, trace: re.Pattern[str]) -> None:
    """Rows about the posting leave the hand-check sheet, and the text files they name go."""
    rows = list(csv.reader(io.StringIO(_read(path, newline=""), newline="")))
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for cells in rows:
        if not any(map(trace.search, cells)):
            writer.writerow(cells)
            continue
        for cell in cells:
            if re.fullmatch(r"texts/\d+\.txt", cell) and (path.parent / cell).exists():
                plan[path.parent / cell] = None
    plan[path] = out.getvalue()


def _plan_lines(plan: Plan, path: Path, trace: re.Pattern[str]) -> None:
    before = _read(path)
    kept = []
    for line in [text for text in before.split("\n") if text.strip()]:
        if trace.search(line):
            rest = _without(_load(path, line), trace)
            if rest is _GONE:
                continue
            line = dump_json(rest)
        kept.append(line + "\n")
    after = "".join(kept)
    if after != before:
        plan[path] = after


def _plan_json(plan: Plan, path: Path, trace: re.Pattern[str]) -> None:
    text = _read(path)
    if trace.search(text):
        rest = _without(_load(path, text), trace)
        plan[path] = json.dumps(rest, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _without(value: Any, trace: re.Pattern[str]) -> Any:
    """The value without the opening. A record about it goes; a list only loses its entry.

    A mapping whose key is the opening loses that key.
    """
    if isinstance(value, str):
        return _GONE if trace.search(value) else value
    if isinstance(value, list):
        return [rest for entry in value if (rest := _without(entry, trace)) is not _GONE]
    if isinstance(value, dict):
        rest = {k: _without(child, trace) for k, child in value.items() if not trace.search(k)}
        return _GONE if any(child is _GONE for child in rest.values()) else rest
    return value


def _matches(
    settings: Settings,
    trace: re.Pattern[str],
    url: re.Pattern[str],
    own_id: re.Pattern[str],
    text: str | None,
) -> list[tuple[str, int, str]]:
    """Every line, of any file here or in git, that still holds the opening.

    By its id, a hash, its link or its text. A document may name it by the board's own id alone,
    so tracked files are searched for that too.
    """
    root = settings.root
    tracked = _tracked(root)
    local = {
        path.relative_to(root).as_posix()
        for folder in ("data", "fixtures", "evals", "reports", "work")
        for path in (root / folder).rglob("*")
        if path.is_file()
    }
    names = f"{trace.pattern}|{url.pattern}"
    anywhere = re.compile(names.encode())
    in_git = re.compile(f"{names}|{own_id.pattern}".encode())
    found = []
    for name in sorted((tracked | local) - {"data/removals.jsonl"}):
        if not (root / name).is_file():
            continue
        held = (root / name).read_bytes()
        pattern = in_git if name in tracked else anywhere
        for number, line in enumerate(held.split(b"\n"), start=1):
            if match := pattern.search(line):
                found.append((name, number, match.group().decode("utf-8")))
                if name not in tracked:
                    break  # a database or a report: one match says enough
        if text and text.encode() in held:
            line_number = held[: held.index(text.encode())].count(b"\n") + 1
            found.append((name, line_number, "the text of the posting"))
    return found


_UNSEARCHED: Final = frozenset({"__pycache__", "node_modules", "venv", "research"})
"""Folders that hold tools or private notes, and never a file of the build."""


def _tracked(root: Path) -> set[str]:
    """Every file in git.

    Without git, or in a folder that is not a repository such as a source archive, every file
    here but hidden ones and those under `_UNSEARCHED`: a narrower search would not say what it
    skipped, and documents or source could keep naming the posting unseen (finding 132).
    """
    command = ["git", "-C", str(root), "ls-files", "-z"]
    done: subprocess.CompletedProcess[bytes] | None
    try:
        done = subprocess.run(command, capture_output=True, check=False)
    except FileNotFoundError:
        done = None
    if done is not None and done.returncode == 0:
        return {name for name in done.stdout.decode("utf-8").split("\0") if name}
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and not any(
            part.startswith(".") or part in _UNSEARCHED for part in path.relative_to(root).parts
        )
    }
