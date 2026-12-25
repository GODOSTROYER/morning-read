"""Where a fact about a person comes from, in one form for every page."""

from __future__ import annotations

from collections.abc import Sequence

from morning_read import reasons
from morning_read.schemas import PrefEvent
from morning_read.web import words


def quotes(sources: Sequence[PrefEvent]) -> tuple[str, ...]:
    """The person's words behind a fact. Where a private reason was dropped, that is said."""
    found = []
    for event in sources:
        if event.source_quote == words.BY_FORM:
            found.append(words.BY_FORM)
        elif event.source_quote:
            found.append(f"“{event.source_quote}”")
        if event.reason_dropped:
            found.append(reasons.NOT_KEPT)
        elif not event.source_quote:
            found.append("no quote kept")
    return tuple(dict.fromkeys(found))
