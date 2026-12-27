"""Invented payloads for each ATS parse to the expected openings and the expected text."""

import json
from pathlib import Path
from typing import Any

import pytest

from morning_read.sources import Get, ashby, greenhouse, lever
from morning_read.text import canonical_text

GOLDEN = Path(__file__).parent / "golden"
SOURCES = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def payload(ats: str) -> Any:
    return json.loads((GOLDEN / f"{ats}.json").read_text("utf-8"))


def pages(*replies: Any) -> tuple[Get, list[str]]:
    asked: list[str] = []
    left = list(replies)

    def get(url: str) -> Any:
        asked.append(url)
        return left.pop(0)

    return get, asked


@pytest.mark.parametrize("ats", sorted(SOURCES))
def test_canonical_text_matches_its_golden_file(ats: str) -> None:
    first = SOURCES[ats].parse("tools", payload(ats))[0]
    assert canonical_text(first.raw_text) + "\n" == (GOLDEN / f"{ats}.txt").read_text("utf-8")


def test_greenhouse_openings() -> None:
    first, second = greenhouse.parse("tools", payload("greenhouse"))
    assert first.opening_id == "greenhouse:tools:4001"
    assert (first.title, first.location_text) == ("Senior Backend Engineer", "Bengaluru, India")
    assert first.url == "https://job-boards.example.invalid/tools/jobs/4001"
    assert first.published_at == "2026-12-18"  # 21:30 in New York is the next day in UTC
    assert first.published_is_last is False
    assert first.structured == {
        "location": "Bengaluru, India",
        "metadata": [{"name": "Workplace", "value": "Hybrid"}],
        "departments": ["Platform"],
        "offices": [{"name": "Bengaluru", "location": "Bengaluru, India"}],
    }
    assert second.published_at is None and second.structured["metadata"] == []


def test_lever_openings() -> None:
    first, second = lever.parse("tools", payload("lever"))
    assert first.opening_id == "lever:tools:ab12"
    assert (first.title, first.location_text) == ("Data Analyst", "Pune; Mumbai")
    assert (first.published_at, first.published_is_last) == ("2026-12-19", False)
    assert first.structured["workplaceType"] == "hybrid"
    assert first.structured["categories"]["commitment"] == "Full Time"
    assert first.structured["salaryRange"]["min"] == 1800000
    assert (second.location_text, second.structured["salaryRange"]) == ("Remote", None)


def test_lever_plain_text_is_used_when_there_is_no_html() -> None:
    second = lever.parse("tools", payload("lever"))[1]
    assert canonical_text(second.raw_text) == "Fewer than <10 people.\nKeep the lights on."


def test_ashby_openings_leave_out_unlisted_ones() -> None:
    (only,) = ashby.parse("tools", payload("ashby"))
    assert only.opening_id == "ashby:tools:11111111-2222-3333-4444-555555555555"
    assert (only.title, only.location_text) == ("Product Manager", "Bengaluru; Singapore")
    assert (only.published_at, only.published_is_last) == ("2026-12-21", True)
    assert only.structured["workplaceType"] == "Hybrid" and only.structured["isRemote"] is True
    assert only.structured["employmentType"] == "FullTime"
    assert only.structured["secondaryLocations"] == ["Singapore"]
    assert only.structured["compensation"]["compensationTierSummary"] == "₹40L \u2013 ₹55L"


def test_change_times_never_reach_an_opening() -> None:
    for ats, source in SOURCES.items():
        for posting in source.parse("tools", payload(ats)):
            assert "updated" not in json.dumps(posting.row()).lower()


def test_each_source_asks_its_documented_address() -> None:
    get, asked = pages(payload("greenhouse"))
    assert greenhouse.fetch("tools", get) == payload("greenhouse")
    assert asked == ["https://boards-api.greenhouse.io/v1/boards/tools/jobs?content=true"]
    get, asked = pages(payload("ashby"))
    ashby.fetch("tools", get)
    assert asked == ["https://api.ashbyhq.com/posting-api/job-board/tools?includeCompensation=true"]


def test_lever_reads_on_until_an_empty_page() -> None:
    first, second = payload("lever")
    later = {**first, "text": "A later copy"}
    get, asked = pages([first], [later, second], [])
    assert lever.fetch("tools", get) == [
        first,
        second,
    ]  # a repeat between pages counts once, as first read
    assert [url.rpartition("skip=")[2] for url in asked] == ["0", "1", "3"]
    assert asked[0].startswith("https://api.lever.co/v0/postings/tools?mode=json&limit=100")


@pytest.mark.parametrize(
    ("ats", "bad"),
    [
        ("greenhouse", {"error": "not found"}),
        ("greenhouse", []),
        ("lever", {"ok": False, "error": "Document not found"}),
        ("ashby", {"message": "gone"}),
        ("ashby", {"jobs": [{"id": "x"}]}),
    ],
)
def test_a_payload_of_the_wrong_shape_is_an_error(ats: str, bad: Any) -> None:
    get, _ = pages(bad)
    with pytest.raises(ValueError):
        SOURCES[ats].parse("tools", SOURCES[ats].fetch("tools", get))


def test_greenhouse_says_when_its_page_is_short() -> None:
    whole = payload("greenhouse")
    assert greenhouse.is_complete(whole)
    assert not greenhouse.is_complete({**whole, "jobs": whole["jobs"][:1]})
