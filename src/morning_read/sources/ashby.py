"""Ashby Job Postings API. `publishedAt` is the last publish, not the first."""

from __future__ import annotations

import datetime as dt
from typing import Any

from morning_read.schemas import RawPosting
from morning_read.sources import Get, each, entries, one_line, places, utc_date


def fetch(board: str, get: Get) -> Any:
    return get(f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true")


def is_complete(payload: Any) -> bool:
    return isinstance(payload, dict)  # Ashby sends one page and no total


def parse(board: str, payload: Any) -> list[RawPosting]:
    listed = [job for job in entries(payload, "jobs") if job.get("isListed") is not False]
    return each(board, listed, _posting)


def _posting(board: str, job: dict[str, Any]) -> RawPosting:
    others = [one_line(place.get("location")) for place in job.get("secondaryLocations") or []]
    published = job.get("publishedAt")
    return RawPosting(
        opening_id=f"ashby:{board}:{job['id']}",
        ats="ashby",
        board=board,
        title=one_line(job["title"]),
        location_text=places([job.get("location"), *others]),
        url=job["jobUrl"],
        published_at=utc_date(dt.datetime.fromisoformat(published)) if published else None,
        published_is_last=True,
        raw_text=job.get("descriptionHtml") or job.get("descriptionPlain") or "",
        structured={
            "workplaceType": job.get("workplaceType"),
            "isRemote": job.get("isRemote"),
            "employmentType": job.get("employmentType"),
            "location": one_line(job.get("location")),
            "secondaryLocations": others,
            "department": job.get("department"),
            "team": job.get("team"),
            "compensation": job.get("compensation"),
        },
    )
