"""Greenhouse Job Board API. `updated_at` is never read: it moves without a change."""

from __future__ import annotations

import datetime as dt
from typing import Any

from morning_read.schemas import RawPosting
from morning_read.sources import Get, each, entries, one_line, places, utc_date


def fetch(board: str, get: Get) -> Any:
    return get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true")


def is_complete(payload: Any) -> bool:
    total = (payload.get("meta") or {}).get("total")
    return total is None or total == len(entries(payload, "jobs"))


def parse(board: str, payload: Any) -> list[RawPosting]:
    return each(board, entries(payload, "jobs"), _posting)


def _posting(board: str, job: dict[str, Any]) -> RawPosting:
    location = one_line((job.get("location") or {}).get("name"))
    published = job.get("first_published")
    return RawPosting(
        opening_id=f"greenhouse:{board}:{job['id']}",
        ats="greenhouse",
        board=board,
        title=one_line(job["title"]),
        location_text=places([location]),
        url=job["absolute_url"],
        published_at=utc_date(dt.datetime.fromisoformat(published)) if published else None,
        published_is_last=False,
        raw_text=job.get("content") or "",
        structured={
            "location": location,
            "metadata": [
                {"name": entry.get("name"), "value": entry.get("value")}
                for entry in job.get("metadata") or []
            ],
            "departments": [entry.get("name") for entry in job.get("departments") or []],
            "offices": [
                {"name": entry.get("name"), "location": entry.get("location")}
                for entry in job.get("offices") or []
            ],
        },
    )
