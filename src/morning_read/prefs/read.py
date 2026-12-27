"""Recorded answers about people and messages, turned into preference events. Build time only.

Answers come from fixtures through `model_client`. They hold offsets, not quotes, so the caller
passes the exact text that was read: the redacted conversation, or the message.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final, Literal, Protocol, cast

from morning_read.model_client import (
    TASKS,
    MessageEventStored,
    ModelClient,
    PersonEventStored,
    PrefEvent,
    ReadMessageStored,
    ReadPersonStored,
    canonical_json,
    hash_text,
    load_prompt,
    render_prompt,
)

MAX_PHRASE: Final = 200
Action = Literal["apply", "pending", "ask", "none"]


class Tidier(Protocol):
    """Known names, short quotes, no private reason. `prefs.rules.Tidy` is the one to pass."""

    def event(self, event: PrefEvent) -> PrefEvent: ...
    def phrase(self, text: str) -> str | None: ...
    def holds_reason(self, text: str) -> bool: ...


@dataclass(frozen=True)
class RecordedReading:
    events: tuple[PrefEvent, ...]
    """Ids are provisional; `prefs.state.record` numbers them."""
    not_understood: tuple[str, ...]
    reason_dropped: bool
    action: Action


@dataclass(frozen=True)
class PrefReader:
    client: ModelClient
    prompts: Path
    tidy: Tidier
    at: str
    """The date given to every event."""

    def person(
        self, person_id: str, text: str, prompt_version: str, *, replicate: int = 0
    ) -> RecordedReading:
        """Read one redacted conversation, the output of `text.person_text`. `replicate` picks
        a further recording of the same text by another reader."""
        answer = cast(
            ReadPersonStored,
            self._ask(
                "read_person", prompt_version, person_refs(text), {"person_text": text}, replicate
            ),
        )
        events = []
        for number, wish in enumerate(answer.events, 1):
            quote: str | None = text[wish.quote_ref.start : wish.quote_ref.end]
            turn, speaker = _turn_at(text, wish.quote_ref.start) or (wish.turn, "person")
            if speaker != "person":  # only the person's own words may stand as their source
                turn, quote = wish.turn, None
            events.append(self._event(number, person_id, wish, quote, "active", turn))
        return self._reading(events, answer.not_understood, "apply" if events else "none")

    def message(
        self, person_id: str, text: str, current_prefs: Mapping[str, Any], prompt_version: str
    ) -> RecordedReading:
        """Read one message. Unless the answer says "apply", its changes wait to be confirmed."""
        prefs = prefs_text(current_prefs)
        answer = cast(
            ReadMessageStored,
            self._ask(
                "read_message",
                prompt_version,
                message_refs(text, prefs),
                {"message_text": text, "current_prefs": prefs},
            ),
        )
        status = "active" if answer.action == "apply" else "pending"
        found = [] if answer.action == "none" else answer.events
        events = [
            self._event(
                number,
                person_id,
                wish,
                text[wish.quote_ref.start : wish.quote_ref.end],
                status,
                None,
            )
            for number, wish in enumerate(found, 1)
        ]
        read = self._reading(events, answer.not_understood, answer.action)
        # The answer quotes only the wish, so it cannot show that the message also gave a reason.
        return replace(read, reason_dropped=read.reason_dropped or self.tidy.holds_reason(text))

    def _ask(
        self,
        task: str,
        version: str,
        refs: Mapping[str, str],
        blocks: Mapping[str, str],
        replicate: int = 0,
    ) -> object:
        def render() -> str:
            return render_prompt(load_prompt(self.prompts, version), blocks)

        schema = TASKS[task].answer_model
        return self.client.complete(task, version, refs, schema, render, replicate).response

    def _event(
        self,
        number: int,
        person_id: str,
        wish: PersonEventStored | MessageEventStored,
        quote: str | None,
        status: str,
        turn: int | None,
    ) -> PrefEvent:
        event = PrefEvent.model_validate(
            {
                "field": wish.field,
                "op": wish.op,
                "value": wish.value,
                "strength": wish.strength,
                "event_id": f"new-{number}",
                "person_id": person_id,
                "status": status,
                "valid_until": None,
                "source_quote": quote,
                "reason_dropped": False,
                "turn": turn,
                "supersedes": None,
                "at": self.at,
            }
        )
        return self.tidy.event(event)

    def _reading(
        self, events: list[PrefEvent], phrases: list[str], action: Action
    ) -> RecordedReading:
        kept = [self.tidy.phrase(phrase) for phrase in phrases]
        dropped = None in kept or any(event.reason_dropped for event in events)
        shown = tuple(phrase[:MAX_PHRASE] for phrase in kept if phrase is not None)
        return RecordedReading(tuple(events), shown, dropped, action)


def person_refs(text: str) -> dict[str, str]:
    """The `input_refs` of a `read_person` request. The pack builder uses the same function."""
    return {"person_text": hash_text(text)}


def message_refs(text: str, current_prefs: str) -> dict[str, str]:
    return {"message_text": hash_text(text), "current_prefs": hash_text(current_prefs)}


def prefs_text(current_prefs: Mapping[str, Any]) -> str:
    """The `current_prefs` block: one fixed form, because its hash is part of the key."""
    return canonical_json(dict(current_prefs))


def _turn_at(text: str, start: int) -> tuple[int, str] | None:
    """The turn a quote stands in and who said it, from the lines of `text.person_text`."""
    line = text[text.rfind("\n", 0, start) + 1 :]
    found = re.match(r"(\d+)\. (agent|person): ", line)
    return (int(found[1]), found[2]) if found else None
