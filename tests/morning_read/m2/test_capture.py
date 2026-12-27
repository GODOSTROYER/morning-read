"""Polling, the content hash and the closing rule, with invented boards and no network."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from morning_read import capture
from morning_read.config import Settings
from morning_read.schemas import BoardPoll, Snapshot
from morning_read.sources import ashby, greenhouse, lever

GOLDEN = Path(__file__).parent / "golden"
HASH = "sha256:" + "a" * 64


def golden(ats: str) -> Any:
    return json.loads((GOLDEN / f"{ats}.json").read_text("utf-8"))


class Boards:
    """Stands in for the three job boards."""

    def __init__(self) -> None:
        self.payloads = {ats: golden(ats) for ats in ("greenhouse", "lever", "ashby")}
        self.broken: set[str] = set()

    def get(self, url: str) -> Any:
        ats = next(ats for ats in self.payloads if ats in url)
        if ats in self.broken:
            raise httpx.ConnectError("no route")
        if ats == "lever" and not url.endswith("skip=0"):
            return []
        return self.payloads[ats]


@pytest.fixture
def boards() -> Boards:
    return Boards()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "boards.yaml").write_text(
        "".join(
            f"{ats}:\n  - {{board: tools, company: Invented Tools}}\n"
            for ats in ("greenhouse", "lever", "ashby")
        )
    )
    return Settings(tmp_path)


# --------------------------------------------------------------------------------------
# Content hash and raw store
# --------------------------------------------------------------------------------------


def edited(ats: str, change: Callable[[dict[str, Any]], None]) -> tuple[str, str]:
    """The content hash of the first posting before and after an edit."""
    source = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}[ats]
    payload = golden(ats)
    before = source.parse("tools", payload)[0]
    change((payload if ats == "lever" else payload["jobs"])[0])
    return capture.content_hash(before), capture.content_hash(source.parse("tools", payload)[0])


def test_an_edit_to_updated_at_alone_leaves_the_hash_unchanged() -> None:
    before, after = edited("greenhouse", lambda job: job.update(updated_at="2027-01-01T00:00:00Z"))
    assert before == after


@pytest.mark.parametrize(
    ("ats", "change"),
    [
        ("greenhouse", {"title": "Staff Engineer"}),
        ("greenhouse", {"location": {"name": "Pune, India"}}),
        ("greenhouse", {"content": "&lt;p&gt;Other text&lt;/p&gt;"}),
        ("lever", {"workplaceType": "remote"}),
        ("lever", {"salaryRange": None}),
        ("ashby", {"employmentType": "Contract"}),
    ],
)
def test_an_edit_that_matters_changes_the_hash(ats: str, change: dict[str, Any]) -> None:
    before, after = edited(ats, lambda job: job.update(change))
    assert before != after


def test_capture_stores_payloads_texts_and_a_manifest(settings: Settings, boards: Boards) -> None:
    snapshot = capture.capture(settings, "2026-12-25", boards.get)
    assert [poll.status for poll in snapshot.polls] == ["complete"] * 3
    day = settings.raw / "2026-12-25"
    assert json.loads((day / "lever" / "tools.json").read_text("utf-8")) == golden("lever")
    assert capture.read_snapshot(settings, "2026-12-25") == snapshot
    assert "billing" not in (day / "manifest.json").read_text("utf-8")  # no posting text

    opening = "greenhouse:tools:4001"
    digest = next(p.openings[opening] for p in snapshot.polls if opening in p.openings)
    text = capture.raw_text(digest, settings)
    assert text is not None and text.startswith("Invented Tools builds billing software.\n")
    assert (settings.raw / "text" / f"{digest.removeprefix('sha256:')}.txt").is_file()
    structured = capture.raw_structured(digest, settings)
    assert structured is not None
    assert structured["title"] == "Senior Backend Engineer"
    assert structured["location_text"] == "Bengaluru, India"
    assert structured["departments"] == ["Platform"]
    assert capture.raw_text(HASH, settings) is None
    assert capture.raw_structured(HASH, settings) is None


def test_a_capture_of_the_same_day_asks_only_for_what_is_missing(
    settings: Settings, boards: Boards
) -> None:
    boards.broken = {"ashby"}
    first = capture.capture(settings, "2026-12-25", boards.get)
    assert [(p.ats, p.status) for p in first.polls] == [
        ("ashby", "error"),
        ("greenhouse", "complete"),
        ("lever", "complete"),
    ]
    boards.broken = {"greenhouse", "lever"}
    second = capture.capture(settings, "2026-12-25", boards.get)
    assert [p.status for p in second.polls] == ["complete"] * 3


# --------------------------------------------------------------------------------------
# Closing
# --------------------------------------------------------------------------------------


def day(date: str, status: str, *ids: str) -> Snapshot:
    row = {"ats": "lever", "board": "tools", "status": status, "detail": None}
    poll = BoardPoll.model_validate({**row, "openings": {f"lever:tools:{i}": HASH for i in ids}})
    return Snapshot(version=1, capture_date=date, polls=[poll])


@pytest.mark.parametrize(
    ("later", "closed"),
    [
        ([], {}),
        ([("complete", "a")], {}),
        ([("complete", "a"), ("complete", "a")], {"lever:tools:b": "2026-12-03"}),
        ([("error",), ("error",), ("error",)], {}),
        ([("short",), ("short", "a"), ("short", "a")], {}),
        ([("complete", "a"), ("error",), ("short", "a")], {}),
        ([("complete", "a"), ("error",), ("complete", "a")], {"lever:tools:b": "2026-12-04"}),
        ([("complete", "a"), ("complete", "a", "b"), ("complete", "a")], {}),
        ([("complete", "a"), ("complete", "a"), ("complete", "a", "b")], {}),
        ([("complete", "a"), ("short", "a", "b"), ("complete", "a")], {}),
    ],
)
def test_two_complete_polls_without_an_id_close_it_and_nothing_else_does(
    later: list[tuple[str, ...]], closed: dict[str, str]
) -> None:
    days = [day("2026-12-01", "complete", "a", "b")]
    days += [day(f"2026-12-{n:02}", *poll) for n, poll in enumerate(later, start=2)]
    assert capture.closings(days) == closed
    assert capture.closings(reversed(days)) == closed


def test_an_error_page_or_a_short_page_closes_nothing(settings: Settings, boards: Boards) -> None:
    whole = golden("greenhouse")
    capture.capture(settings, "2026-12-21", boards.get)
    for date, payload in (
        ("2026-12-22", {"error": "try later"}),
        ("2026-12-23", {**whole, "jobs": whole["jobs"][:1]}),
        ("2026-12-24", {"jobs": [], "meta": {"total": 0}}),  # far fewer than last time
        ("2026-12-25", {"jobs": []}),
    ):
        boards.payloads["greenhouse"] = payload
        capture.capture(settings, date, boards.get)
    snapshots = capture.read_snapshots(settings)
    polls = [p.status for s in snapshots for p in s.polls if p.ats == "greenhouse"]
    assert polls == ["complete", "error", "short", "short", "short"]
    assert capture.closings(snapshots) == {}


# --------------------------------------------------------------------------------------
# Boards that send something odd
# --------------------------------------------------------------------------------------

SECRET = "Hush-hush invented duty"


def broken(ats: str, **changes: Any) -> Any:
    payload = golden(ats)
    (payload if ats == "lever" else payload["jobs"])[0].update(changes)
    return payload


@pytest.mark.parametrize(
    ("ats", "payload", "detail"),
    [
        ("lever", [{"text": SECRET}], "KeyError: id"),
        ("lever", broken("lever", id=[SECRET]), "TypeError"),
        ("lever", broken("lever", createdAt=10**18), "a posting has an unexpected shape: "),
        ("lever", broken("lever", createdAt=float("nan")), "a posting has an unexpected shape: "),
        ("lever", broken("lever", salaryRange={"min": float("nan")}), "ValueError"),
        ("lever", broken("lever", hostedUrl=[SECRET]), "ValidationError: url"),
        ("lever", broken("lever", workplaceType="\ud800"), "UnicodeEncodeError"),
        ("greenhouse", {"jobs": [], "meta": [SECRET]}, "AttributeError"),
        ("greenhouse", broken("greenhouse", first_published=SECRET), "ValueError"),
        ("greenhouse", {"jobs": SECRET}, "the reply is not a list of postings"),
        ("ashby", broken("ashby", secondaryLocations=[SECRET]), "AttributeError"),
    ],
)
def test_a_malformed_board_stops_no_other_and_its_text_reaches_no_log(
    settings: Settings, boards: Boards, ats: str, payload: Any, detail: str
) -> None:
    boards.payloads[ats] = payload
    said: list[str] = []
    snapshot = capture.capture(settings, "2026-12-25", boards.get, tell=said.append)
    states = {poll.ats: poll.status for poll in snapshot.polls}
    assert states == {**dict.fromkeys(("ashby", "greenhouse", "lever"), "complete"), ats: "error"}
    (poll,) = (poll for poll in snapshot.polls if poll.ats == ats)
    assert poll.detail is not None and detail in poll.detail
    manifest = (settings.raw / "2026-12-25" / "manifest.json").read_text("utf-8")
    assert "Hush" not in manifest and "Hush" not in " ".join(said)
    assert not (settings.raw / "2026-12-25" / ats).exists()  # nothing half stored


# --------------------------------------------------------------------------------------
# Politeness
# --------------------------------------------------------------------------------------

URL = "https://api.lever.co/v0/postings/tools?mode=json&limit=100&skip=0"


class Clock:
    def __init__(self) -> None:
        self.now = 100.0
        self.waits: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.waits.append(round(seconds, 3))
        self.now += seconds


def polite(
    tmp_path: Path, *replies: httpx.Response | Exception
) -> tuple[capture.PoliteGet, list[httpx.Request], Clock]:
    asked: list[httpx.Request] = []
    left = list(replies)
    clock = Clock()

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        reply = left.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = httpx.Client(transport=httpx.MockTransport(handler))
    get = capture.PoliteGet(client, tmp_path / "http", lambda: clock.now, clock.sleep)
    return get, asked, clock


def ok(value: Any = (), **headers: str) -> httpx.Response:
    return httpx.Response(200, json=value, headers=headers)


def test_one_request_a_second_per_host_with_the_agreed_name(tmp_path: Path) -> None:
    get, asked, clock = polite(tmp_path, ok(), ok(), ok())
    get(URL)
    get(URL + "0")
    get("https://api.ashbyhq.com/posting-api/job-board/tools")
    assert clock.waits == [1.0]
    assert {request.headers["User-Agent"] for request in asked} == {"morning-read/0.1"}


def test_an_etag_is_sent_back_and_an_unchanged_board_is_read_from_disk(tmp_path: Path) -> None:
    get, asked, _ = polite(tmp_path, ok([1], ETag='W/"x"'), httpx.Response(304))
    assert get(URL) == [1]
    assert get(URL) == [1]
    assert "If-None-Match" not in asked[0].headers
    assert asked[1].headers["If-None-Match"] == 'W/"x"'


def test_it_backs_off_and_gives_up_after_three_tries(tmp_path: Path) -> None:
    busy = httpx.Response(429, headers={"Retry-After": "7"})
    get, asked, clock = polite(tmp_path, busy, httpx.Response(503), ok([1]))
    assert get(URL) == [1]
    assert clock.waits == [7.0, 4.0]
    get, asked, clock = polite(tmp_path, busy, httpx.ConnectError("no route"), busy)
    with pytest.raises(ValueError, match="429"):
        get(URL)
    assert len(asked) == 3


def test_a_missing_or_moved_board_is_an_error_at_once(tmp_path: Path) -> None:
    for status in (404, 301):
        get, asked, _ = polite(tmp_path, httpx.Response(status, headers={"Location": URL}))
        with pytest.raises(ValueError, match=str(status)):
            get(URL)
        assert len(asked) == 1


def test_no_wait_is_longer_than_a_minute(tmp_path: Path) -> None:
    get, _, clock = polite(tmp_path, httpx.Response(429, headers={"Retry-After": "9999"}), ok([1]))
    assert get(URL) == [1]
    assert clock.waits == [60.0]


def test_only_the_three_public_apis_are_ever_asked(tmp_path: Path) -> None:
    get, asked, _ = polite(tmp_path)
    for url in ("https://example.invalid/", "http://api.lever.co/", "https://jobs.lever.co/x"):
        with pytest.raises(ValueError, match="not a job board"):
            get(url)
    assert asked == []


# --------------------------------------------------------------------------------------
# Refetch
# --------------------------------------------------------------------------------------


def test_refetch_tells_a_change_of_offices_from_a_change_of_text(
    settings: Settings, boards: Boards
) -> None:
    job = boards.payloads["greenhouse"]["jobs"][0]
    job["offices"] = [{"name": "Pune", "location": "Pune"}, {"name": "Delhi", "location": "Delhi"}]
    before = capture.capture(settings, "2026-12-25", boards.get)
    hashes = {i: h for poll in before.polls for i, h in poll.openings.items()}
    job["offices"].reverse()
    boards.payloads["lever"][0]["text"] = "Another title"
    found = capture.refetch(settings, hashes, "2026-12-26", boards.get)
    assert found.changed == ("greenhouse:tools:4001", "lever:tools:ab12")
    assert found.offices_only == ("greenhouse:tools:4001",)


@pytest.mark.parametrize("ats", ["ashby", "greenhouse", "lever"])
def test_an_empty_reply_to_a_refetch_closes_nothing(
    settings: Settings, boards: Boards, ats: str
) -> None:
    """Valid, complete by its own count, and empty. No snapshot is on this disk to compare with."""
    before = capture.capture(settings, "2026-12-25", boards.get)
    hashes = {i: h for poll in before.polls for i, h in poll.openings.items()}
    (settings.raw / "2026-12-25" / "manifest.json").unlink()
    empty = golden(ats)
    if ats == "lever":
        empty = []
    else:
        empty["jobs"] = []
        if "meta" in empty:
            empty["meta"]["total"] = 0
    boards.payloads[ats] = empty
    for date in ("2026-12-26", "2026-12-27"):
        found = capture.refetch(settings, hashes, date, boards.get)
        assert found.absent == ()
        assert found.unread == tuple(sorted(i for i in hashes if i.startswith(ats)))
        (settings.raw / date / "manifest.json").unlink()


def test_refetch_restores_raw_text_and_says_what_changed(
    settings: Settings, boards: Boards
) -> None:
    before = capture.capture(settings, "2026-12-25", boards.get)
    hashes = {i: h for poll in before.polls for i, h in poll.openings.items()}
    for path in (settings.raw / "text").iterdir():
        path.unlink()
    boards.payloads["lever"] = golden("lever")[1:]
    boards.payloads["greenhouse"]["jobs"][0]["title"] = "Staff Engineer"
    boards.broken = {"ashby"}

    found = capture.refetch(settings, hashes, "2026-12-26", boards.get)
    assert found.matching == ("greenhouse:tools:4002", "lever:tools:cd34")
    assert found.changed == ("greenhouse:tools:4001",)
    assert found.absent == ("lever:tools:ab12",)  # one poll, so not yet called closed
    assert found.unread == ("ashby:tools:11111111-2222-3333-4444-555555555555",)
    assert capture.raw_text(hashes["lever:tools:cd34"], settings) is not None
    assert capture.raw_text(hashes["lever:tools:ab12"], settings) is None
