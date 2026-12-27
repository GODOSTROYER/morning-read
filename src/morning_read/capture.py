"""Read the public job boards and keep what they said under `data/raw/`.

Raw text stays on this disk and never enters git; `corpus` freezes what is committed. Dates are
passed in; only the command line knows today.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol, cast
from urllib.parse import urlsplit

import httpx
import yaml

from morning_read.config import Settings
from morning_read.schemas import BoardPoll, RawPosting, Removal, Snapshot
from morning_read.sources import READ_ERRORS, BoardProblem, Get, ashby, explain, greenhouse, lever
from morning_read.text import canonical_text

USER_AGENT: Final = "morning-read/0.1"
HOSTS: Final[Mapping[str, str]] = {
    "boards-api.greenhouse.io": "greenhouse",
    "api.lever.co": "lever",
    "api.ashbyhq.com": "ashby",
}
TRIES: Final = 3
PAUSE: Final = 1.0
LONGEST_WAIT: Final = 60.0


class Source(Protocol):
    def fetch(self, board: str, get: Get) -> Any: ...
    def is_complete(self, payload: Any) -> bool: ...
    def parse(self, board: str, payload: Any) -> list[RawPosting]: ...


SOURCES: Final[Mapping[str, Source]] = {
    "ashby": cast(Source, ashby),
    "greenhouse": cast(Source, greenhouse),
    "lever": cast(Source, lever),
}


# --------------------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------------------


def dump_json(value: Any) -> str:
    """Sorted keys, no spaces, no escaping of non-ASCII text."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def write_file(path: Path, text: str) -> None:
    """Replace a file in one step, so an interrupted run never leaves half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")  # fails before anything is written
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, order=True)
class Board:
    ats: str
    board: str
    company: str


def load_boards(settings: Settings) -> list[Board]:
    rows = yaml.safe_load((settings.data / "boards.yaml").read_text("utf-8"))
    return sorted(
        Board(ats, str(row["board"]), str(row["company"]))
        for ats, boards in rows.items()
        for row in boards
    )


# --------------------------------------------------------------------------------------
# Removed openings
# --------------------------------------------------------------------------------------


def read_removals(settings: Settings) -> list[Removal]:
    path = settings.data / "removals.jsonl"
    lines = path.read_text("utf-8").split("\n") if path.exists() else []
    return [Removal.model_validate_json(line) for line in lines if line.strip()]


def removed_ids(settings: Settings) -> frozenset[str]:
    return frozenset(removal.opening_id for removal in read_removals(settings))


def without_removed(payload: Any, ats: str, removed: Collection[str]) -> Any:
    """A payload as if the board had never listed the removed openings."""
    own = {
        opening_id.split(":", 2)[2] for opening_id in removed if opening_id.startswith(f"{ats}:")
    }
    found = payload.get("jobs") if isinstance(payload, dict) else payload
    if not own or not isinstance(found, list):
        return payload
    kept = [
        entry for entry in found if not (isinstance(entry, dict) and str(entry.get("id")) in own)
    ]
    if len(kept) == len(found):
        return payload
    if not isinstance(payload, dict):
        return kept
    meta = payload.get("meta")
    if isinstance(meta, dict) and isinstance(meta.get("total"), int):
        meta = {**meta, "total": meta["total"] - (len(found) - len(kept))}
        return {**payload, "jobs": kept, "meta": meta}
    return {**payload, "jobs": kept}


# --------------------------------------------------------------------------------------
# Asking politely
# --------------------------------------------------------------------------------------


class PoliteGet:
    """Parsed JSON from one of the three job-board APIs.

    One request a second per host, an `ETag` sent back when one was offered, a growing wait
    after 429 or a server error, and three tries at most. No redirect is followed. Removed
    openings are dropped from a reply before it is kept.
    """

    def __init__(
        self,
        client: httpx.Client,
        cache: Path,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        removed: Collection[str] = (),
    ) -> None:
        self._client = client
        self._cache = cache
        self._clock = clock
        self._sleep = sleep
        self._removed = removed
        self._next: dict[str, float] = {}

    def __call__(self, url: str) -> Any:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or host not in HOSTS:
            raise BoardProblem(f"not a job board this project reads: {host or url}")
        body = self._cache / f"{_sha(url)}.json"
        tag = body.with_suffix(".etag")
        headers = {"User-Agent": USER_AGENT}
        if body.exists() and tag.exists():
            headers["If-None-Match"] = tag.read_text("utf-8")

        problem = ""
        for attempt in range(1, TRIES + 1):
            wait = self._next.get(host, 0.0) - self._clock()
            if wait > 0:
                self._sleep(wait)
            pause = PAUSE
            try:
                reply = self._client.get(url, headers=headers, follow_redirects=False)
            except httpx.TransportError as error:
                problem = type(error).__name__
                pause = 2.0**attempt
            else:
                if reply.status_code == 304 and "If-None-Match" in headers:
                    self._next[host] = self._clock() + PAUSE
                    return json.loads(body.read_text("utf-8"))
                if reply.status_code == 200:
                    self._next[host] = self._clock() + PAUSE
                    value = without_removed(reply.json(), HOSTS[host], self._removed)
                    tag.unlink(missing_ok=True)
                    if "ETag" in reply.headers:
                        write_file(body, dump_json(value))
                        write_file(tag, reply.headers["ETag"])
                    return value
                problem = f"HTTP {reply.status_code}"
                if reply.status_code != 429 and reply.status_code < 500:
                    self._next[host] = self._clock() + PAUSE
                    break
                pause = max(2.0**attempt, _seconds(reply.headers.get("Retry-After")))
            self._next[host] = self._clock() + min(pause, LONGEST_WAIT)
        raise BoardProblem(f"{host} answered {problem}")


def _seconds(retry_after: str | None) -> float:
    return float(retry_after) if retry_after and retry_after.isdecimal() else 0.0


# --------------------------------------------------------------------------------------
# Raw store
# --------------------------------------------------------------------------------------


def _content(posting: RawPosting) -> tuple[str, dict[str, Any]]:
    """Exactly what the content hash covers: the text, and the title, place and ATS fields."""
    about = {"title": posting.title, "location_text": posting.location_text}
    return canonical_text(posting.raw_text), {**posting.structured, **about}


def content_hash(posting: RawPosting) -> str:
    """SHA-256 of one version of a posting. No date or change time is part of it."""
    return _version_hash(*_content(posting))


def _version_hash(text: str, about: object) -> str:
    return f"sha256:{_sha(dump_json({'text': text, 'about': about}))}"


def raw_paths(settings: Settings, digest: str) -> tuple[Path, Path]:
    """Where the text and the structured fields of a posting version are kept."""
    name = digest.removeprefix("sha256:")
    return settings.raw / "text" / f"{name}.txt", settings.raw / "structured" / f"{name}.json"


def raw_text(content_hash: str, settings: Settings) -> str | None:
    """The canonical text of a posting version, or None if this disk does not have it."""
    path, _ = raw_paths(settings, content_hash)
    return path.read_bytes().decode("utf-8") if path.is_file() else None


def raw_structured(content_hash: str, settings: Settings) -> dict[str, Any] | None:
    """`title`, `location_text` and every structured ATS field of a version, or None."""
    _, path = raw_paths(settings, content_hash)
    return cast(dict[str, Any], json.loads(path.read_text("utf-8"))) if path.is_file() else None


def stored_hash(content_hash: str, settings: Settings) -> str | None:
    """The hash of what this disk holds under a content hash. None if either file is missing.

    Any other value than `content_hash` means that the files are not as they were captured.
    """
    if not all(path.is_file() for path in raw_paths(settings, content_hash)):
        return None
    try:
        text, about = raw_text(content_hash, settings), raw_structured(content_hash, settings)
        return _version_hash(text or "", about)
    except ValueError:  # not UTF-8, or not JSON
        return ""


def _store(settings: Settings, posting: RawPosting) -> str:
    digest = content_hash(posting)
    text, about = _content(posting)
    text_path, about_path = raw_paths(settings, digest)
    write_file(text_path, text)
    write_file(about_path, dump_json(about) + "\n")
    return digest


# --------------------------------------------------------------------------------------
# Snapshots
# --------------------------------------------------------------------------------------


def payload_path(settings: Settings, date: str, ats: str, board: str) -> Path:
    return settings.raw / date / ats / f"{board}.json"


def read_snapshot(settings: Settings, date: str) -> Snapshot | None:
    path = settings.raw / date / "manifest.json"
    return Snapshot.model_validate_json(path.read_text("utf-8")) if path.is_file() else None


def read_snapshots(settings: Settings) -> list[Snapshot]:
    dates = sorted(path.parent.name for path in settings.raw.glob("????-??-??/manifest.json"))
    return [snapshot for date in dates if (snapshot := read_snapshot(settings, date))]


def capture(
    settings: Settings,
    date: str,
    get: Get,
    boards: Iterable[Board] | None = None,
    again: bool = False,
    tell: Callable[[str], None] = lambda line: None,
    expected: Mapping[tuple[str, str], int] | None = None,
) -> Snapshot:
    """Poll every board once for a day and store what it says.

    Boards already read completely that day are not asked again unless `again` is set, so an
    interrupted capture goes on where it stopped. `expected` is how many postings a board is
    known to have had, for a disk without earlier snapshots.
    """
    known = read_snapshots(settings)
    earlier = [snapshot for snapshot in known if snapshot.capture_date < date]
    polls: dict[tuple[str, str], BoardPoll] = {
        (p.ats, p.board): p for s in known if s.capture_date == date for p in s.polls
    }
    snapshot = Snapshot(version=1, capture_date=date, polls=list(polls.values()))
    for board in load_boards(settings) if boards is None else boards:
        key = (board.ats, board.board)
        before = polls.get(key)
        if before and before.status == "complete" and not again:
            continue
        count = max(_last_count(earlier, board), (expected or {}).get(key, 0))
        poll = poll_board(settings, date, board, get, count)
        tell(f"{poll.ats}:{poll.board} {poll.status} {len(poll.openings)} {poll.detail or ''}")
        polls[key] = poll
        snapshot = Snapshot(version=1, capture_date=date, polls=[polls[k] for k in sorted(polls)])
        manifest = json.dumps(snapshot.row(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        write_file(settings.raw / date / "manifest.json", manifest)
    return snapshot


def _last_count(snapshots: Iterable[Snapshot], board: Board) -> int:
    counts = [
        len(poll.openings)
        for snapshot in snapshots
        for poll in snapshot.polls
        if (poll.ats, poll.board, poll.status) == (board.ats, board.board, "complete")
    ]
    return counts[-1] if counts else 0


def poll_board(
    settings: Settings, date: str, board: Board, get: Get, last_count: int = 0
) -> BoardPoll:
    """Read one board. A board that fails is reported and never stops the others.

    A page is short if it holds fewer postings than it says, or fewer than half of what the
    board listed at its last complete poll or is known to have had.
    """
    source = SOURCES[board.ats]
    row: dict[str, Any] = {"ats": board.ats, "board": board.board}
    try:
        payload = source.fetch(board.board, get)
        payload = without_removed(payload, board.ats, removed_ids(settings))
        postings = source.parse(board.board, payload)
        whole = source.is_complete(payload)
        openings = {posting.opening_id: _store(settings, posting) for posting in postings}
        write_file(payload_path(settings, date, board.ats, board.board), dump_json(payload) + "\n")
    except (*READ_ERRORS, httpx.HTTPError) as error:
        # The manifest is uploaded and the log is public, so no message of a library goes there.
        return BoardPoll(**row, status="error", detail=explain(error), openings={})
    if whole and 2 * len(openings) >= last_count:
        return BoardPoll(**row, status="complete", detail=None, openings=openings)
    detail = f"{len(openings)} postings, {last_count} known from before"
    return BoardPoll(**row, status="short", detail=detail, openings=openings)


def closings(snapshots: Iterable[Snapshot]) -> dict[str, str]:
    """Openings that are closed after the last snapshot, with the day that showed it.

    It takes two complete polls in a row without the id. Errors and short pages in between
    count for nothing, unless a short page lists the id, which shows that it is still open.
    """
    missed: dict[str, int] = {}
    closed: dict[str, str] = {}
    for snapshot in sorted(snapshots, key=lambda snapshot: snapshot.capture_date):
        for poll in snapshot.polls:
            for opening_id in poll.openings:
                missed[opening_id] = 0
                closed.pop(opening_id, None)
            if poll.status != "complete":
                continue
            prefix = f"{poll.ats}:{poll.board}:"
            for opening_id in missed:
                if opening_id.startswith(prefix) and opening_id not in poll.openings:
                    missed[opening_id] += 1
                    if missed[opening_id] == 2:
                        closed[opening_id] = snapshot.capture_date
    return dict(sorted(closed.items()))


# --------------------------------------------------------------------------------------
# Refetch
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Refetched:
    """Frozen openings by what their board says now."""

    matching: tuple[str, ...]
    changed: tuple[str, ...]
    absent: tuple[str, ...]
    """Not listed on a complete page. One such poll does not close an opening."""
    unread: tuple[str, ...]
    """Not listed, on a board that could not be read completely."""
    offices_only: tuple[str, ...]
    """Those among `changed` where only the list of offices differs, perhaps only in order."""


def refetch(
    settings: Settings,
    frozen: Mapping[str, str],
    date: str,
    get: Get,
    tell: Callable[[str], None] = lambda line: None,
) -> Refetched:
    """Ask the boards again and restore raw text. `frozen` maps opening ids to content hashes.

    A board had at least its frozen openings once, so an empty reply is a short page.
    """
    wanted = Counter((ats, board) for ats, board, _ in (i.split(":", 2) for i in frozen))
    boards = [board for board in load_boards(settings) if (board.ats, board.board) in wanted]
    snapshot = capture(settings, date, get, boards, again=True, tell=tell, expected=wanted)
    now = {i: digest for poll in snapshot.polls for i, digest in poll.openings.items()}
    read = {(poll.ats, poll.board) for poll in snapshot.polls if poll.status == "complete"}
    groups: dict[str, list[str]] = {"matching": [], "changed": [], "absent": [], "unread": []}
    for opening_id, digest in sorted(frozen.items()):
        if opening_id in now:
            groups["matching" if now[opening_id] == digest else "changed"].append(opening_id)
        else:
            whole = tuple(opening_id.split(":")[:2]) in read
            groups["absent" if whole else "unread"].append(opening_id)
    offices = [i for i in groups["changed"] if _only_offices(settings, frozen[i], now[i])]
    return Refetched(
        **{name: tuple(ids) for name, ids in groups.items()}, offices_only=tuple(offices)
    )


def _only_offices(settings: Settings, before: str, after: str) -> bool:
    """Whether two versions differ in nothing but `offices`. Needs the raw text of both."""
    texts = raw_text(before, settings), raw_text(after, settings)
    one, other = raw_structured(before, settings), raw_structured(after, settings)
    if one is None or other is None or texts[0] != texts[1]:
        return False
    return {**one, "offices": None} == {**other, "offices": None}
