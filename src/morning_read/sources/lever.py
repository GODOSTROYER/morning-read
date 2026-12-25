"""Lever Postings API. A posting arrives in parts, which are joined in the order shown."""

from __future__ import annotations

import datetime as dt
import html
from typing import Any, Final

from morning_read.schemas import RawPosting
from morning_read.sources import BoardProblem, Get, each, entries, one_line, places, utc_date

_PAGE: Final = 100
_MAX_PAGES: Final = 100


def fetch(board: str, get: Get) -> Any:
    """Every page, up to the first empty one, so a page cut short does not end the reading."""
    found: dict[str, Any] = {}
    skip = 0
    for _ in range(_MAX_PAGES):
        page = entries(
            get(f"https://api.lever.co/v0/postings/{board}?mode=json&limit={_PAGE}&skip={skip}")
        )
        if not page:
            return list(found.values())
        found |= {posting["id"]: posting for posting in page if posting["id"] not in found}
        skip += len(page)
    raise BoardProblem(f"no empty page after {_MAX_PAGES}")


def is_complete(payload: Any) -> bool:
    return isinstance(payload, list)  # `fetch` fails unless it reached the end


def parse(board: str, payload: Any) -> list[RawPosting]:
    return each(board, entries(payload), _posting)


def _posting(board: str, posting: dict[str, Any]) -> RawPosting:
    categories = posting.get("categories") or {}
    created = dt.datetime.fromtimestamp(posting["createdAt"] / 1000, dt.UTC)
    return RawPosting(
        opening_id=f"lever:{board}:{posting['id']}",
        ats="lever",
        board=board,
        title=one_line(posting["text"]),
        location_text=places([categories.get("location"), *(categories.get("allLocations") or [])]),
        url=posting["hostedUrl"],
        published_at=utc_date(created),
        published_is_last=False,
        raw_text=_text(posting),
        structured={
            "workplaceType": posting.get("workplaceType"),
            "country": posting.get("country"),
            "categories": {
                name: categories.get(name)
                for name in ("commitment", "department", "location", "team", "allLocations")
            },
            "salaryRange": posting.get("salaryRange"),
        },
    )


def _text(posting: dict[str, Any]) -> str:
    parts = [_part(posting, "description")]
    for section in posting.get("lists") or []:
        heading = html.escape(section.get("text") or "", quote=False)
        parts.append(f"<h3>{heading}</h3><ul>{section.get('content') or ''}</ul>")
    parts += [_part(posting, "additional"), _part(posting, "salaryDescription")]
    return "".join(parts)


def _part(posting: dict[str, Any], name: str) -> str:
    """The HTML of a part. Its plain version, made safe, if there is no HTML."""
    rich = posting.get(name)
    if rich:
        return f"<div>{rich}</div>"
    plain = html.escape(posting.get(f"{name}Plain") or "", quote=False)
    return f"<div>{plain.replace(chr(10), '<br>')}</div>"
