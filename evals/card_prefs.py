"""Preferences read straight from a sealed card.

Two uses: the wide panel, whose people exist only as cards, and the truth that readings of a
conversation are scored against. The package never sees a card, only the events made here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from morning_read.model_client import read_jsonl
from morning_read.prefs.state import Preferences, PrefState, current_state
from morning_read.schemas import PrefEvent, SealedCard


def load_cards(path: Path) -> list[SealedCard]:
    return [SealedCard.model_validate(row) for row in read_jsonl(path)]


def card_values(card: SealedCard) -> dict[str, tuple[Any, str]]:
    """Every preference the card fixes, as (value, strength)."""
    values: dict[str, tuple[Any, str]] = {
        "years_experience": (card.years_experience, "prefer"),
        "skills": (card.skills, "prefer"),
        "role_families": ([card.role_family], "prefer"),
        "home_city": (card.home_city, "prefer"),
        "cities_ok": (card.cities_ok, "never"),
        "relocation": (card.relocation, "prefer" if card.relocation else "never"),
        "work_modes_ok": (list(card.work_modes_ok), "never"),
        "employment_types_ok": (list(card.employment_types_ok), "never"),
        "stretch_ok": (card.stretch == "stretch", "prefer"),
    }
    if card.pay_floor_lpa is not None:
        values["pay_floor_lpa"] = (card.pay_floor_lpa, "never")
    if card.excluded_companies:
        values["excluded_companies"] = (card.excluded_companies, "never")
    return values


def card_events(card: SealedCard, at: str) -> tuple[PrefEvent, ...]:
    return tuple(
        PrefEvent.model_validate(
            {
                "event_id": f"{card.person_id}-e{number:03d}",
                "person_id": card.person_id,
                "field": name,
                "op": "set",
                "value": value,
                "strength": strength,
                "status": "active",
                "valid_until": None,
                "source_quote": None,
                "reason_dropped": False,
                "turn": None,
                "supersedes": None,
                "at": at,
            }
        )
        for number, (name, (value, strength)) in enumerate(card_values(card).items(), 1)
    )


def card_state(card: SealedCard, at: str) -> PrefState:
    return current_state(card_events(card, at), card.person_id, at)


def card_preferences(cards: Iterable[SealedCard], at: str) -> Preferences:
    """The wide panel in the form the engine takes."""
    stored: Mapping[str, tuple[PrefEvent, ...]] = {c.person_id: card_events(c, at) for c in cards}
    return Preferences(stored)
