"""Public job boards. Each module reads one board of one applicant tracking system.

`fetch` asks for the board through a function that returns parsed JSON, `parse` turns the payload
into openings, and `is_complete` says whether the payload claims to hold the whole board. A
payload of an unexpected shape is a `ValueError`.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable
from typing import Any, Final

from morning_read.schemas import RawPosting

__all__ = ["Get", "each", "entries", "one_line", "places", "utc_date"]

Get = Callable[[str], Any]
_MAX_PLACES: Final = 400


def entries(payload: Any, key: str | None = None) -> list[dict[str, Any]]:
    """The list of postings in a payload, or an error that names no content."""
    if key:
        payload = payload.get(key) if isinstance(payload, dict) else None
    found = payload
    if not isinstance(found, list) or not all(isinstance(entry, dict) for entry in found):
        raise ValueError("the reply is not a list of postings")
    return found


def each(
    board: str,
    found: Iterable[dict[str, Any]],
    posting: Callable[[str, dict[str, Any]], RawPosting],
) -> list[RawPosting]:
    """Turn entries into openings. An entry without its usual keys is a `ValueError`."""
    try:
        return [posting(board, entry) for entry in found]
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"a posting has an unexpected shape: {error!r}") from error


def one_line(text: Any) -> str:
    return " ".join(str(text or "").split())


def places(names: Iterable[Any]) -> str:
    """Place names as one text, each once, cut between names if there are very many."""
    text = ""
    for name in dict.fromkeys(filter(None, map(one_line, names))):
        longer = f"{text}; {name}" if text else name
        if len(longer) > _MAX_PLACES:
            break
        text = longer
    return text


def utc_date(when: dt.datetime) -> str:
    return when.astimezone(dt.UTC).date().isoformat()
