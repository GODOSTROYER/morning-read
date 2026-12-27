"""Public job boards. Each module reads one board of one applicant tracking system.

`fetch` asks for the board through a function that returns parsed JSON, `parse` turns the payload
into openings, and `is_complete` says whether the payload claims to hold the whole board. A
payload of an unexpected shape is a `BoardProblem`, whose message never holds posting text.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Iterable
from typing import Any, Final

from pydantic import ValidationError

from morning_read.schemas import RawPosting

__all__ = [
    "READ_ERRORS",
    "BoardProblem",
    "Get",
    "each",
    "entries",
    "explain",
    "one_line",
    "places",
    "utc_date",
]

Get = Callable[[str], Any]
_MAX_PLACES: Final = 400

READ_ERRORS: Final = (
    ValueError,
    LookupError,
    TypeError,
    AttributeError,
    ArithmeticError,
    OSError,
)
"""What a payload of any shape can raise while it is read."""


class BoardProblem(ValueError):
    """A board could not be read. The message is ours and safe to publish."""


def explain(error: Exception) -> str:
    """The kind of an error and the fields it is about, never a value from a posting."""
    if isinstance(error, BoardProblem):
        return str(error)
    fields: set[str] = set()
    if isinstance(error, ValidationError):
        fields = {str(entry["loc"][0]) for entry in error.errors() if entry["loc"]}
    elif isinstance(error, KeyError):
        fields = {str(error.args[0])} if error.args else set()
    names = sorted(name for name in fields if re.fullmatch(r"\w{1,40}", name))
    return ": ".join([type(error).__name__, *([", ".join(names)] if names else [])])


def entries(payload: Any, key: str | None = None) -> list[dict[str, Any]]:
    """The list of postings in a payload, or an error that names no content."""
    if key:
        payload = payload.get(key) if isinstance(payload, dict) else None
    found = payload
    if not isinstance(found, list) or not all(isinstance(entry, dict) for entry in found):
        raise BoardProblem("the reply is not a list of postings")
    return found


def each(
    board: str,
    found: Iterable[dict[str, Any]],
    posting: Callable[[str, dict[str, Any]], RawPosting],
) -> list[RawPosting]:
    """Turn entries into openings. An entry without its usual keys is a `BoardProblem`."""
    try:
        return [posting(board, entry) for entry in found]
    except READ_ERRORS as error:
        raise BoardProblem(f"a posting has an unexpected shape: {explain(error)}") from error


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
