"""A private reason never survives in a stored quote, or anywhere else in a reading."""

import re

import pytest

from morning_read.config import load_settings
from morning_read.prefs.private import is_private, limit_quote
from morning_read.prefs.rules import Tidy, parse_message
from morning_read.schemas import PrefEvent
from morning_read.text import Cities

CITIES = Cities.load(load_settings().data / "cities.yaml")

# Thirty invented sentences: the message, words that must be gone, and words the quote must keep.
SENTENCES = [
    ("My father is unwell, so I'm back in Jaipur for now.", "father unwell", "back in Jaipur"),
    ("I'm back in Jaipur because my mother had surgery.", "mother surgery", "Jaipur"),
    ("I've moved to Kochi to look after my parents.", "look after parents", "moved to Kochi"),
    ("Only remote for me, I'm pregnant.", "pregnant", "remote"),
    ("I can only do work from home after my operation.", "operation", "work from home"),
    ("I can't relocate, my kids are in school here.", "kids school", "can't relocate"),
    ("I won't move cities as my wife works in Pune.", "wife works", "won't move cities"),
    ("Remote only please, I have an anxiety disorder.", "anxiety disorder", "Remote only"),
    ("With my husband's transfer, we've shifted to Mumbai.", "husband transfer", "Mumbai"),
    ("No onsite work; I am recovering from cancer.", "recovering cancer", "No onsite"),
    ("I live near the temple in Chennai for religious reasons.", "temple religious", "Chennai"),
    ("I'm in Lucknow for Ramadan these days.", "Ramadan", "Lucknow"),
    ("Hybrid is fine, but not on Fridays because of prayers.", "prayers", "Hybrid"),
    ("I need at least 20 LPA since I have a home loan.", "loan", "20 LPA"),
    ("My grandmother passed away, so I'm in Nagpur for a while.", "grandmother passed", "Nagpur"),
    ("I got divorced and moved to Hyderabad.", "divorced", "moved to Hyderabad"),
    ("Because of my diabetes I can't relocate.", "diabetes", "can't relocate"),
    ("I'm a single mother, so remote work only.", "single mother", "remote"),
    ("My son was born last week. Remote only for now.", "son born", "Remote only"),
    ("I have a disability and I'd like only remote roles.", "disability", "remote"),
    ("We're getting married, so I'm shifting to Pune.", "married", "shifting to Pune"),
    ("Depression has been hard, please only part-time work.", "Depression", "part-time"),
    ("My in-laws live with us and I cannot move.", "in-laws", "cannot move"),
    ("Dad's dialysis is in Indore so I'm staying in Indore these days.", "Dad dialysis", "Indore"),
    ("As a Jain I keep to Ahmedabad, not willing to relocate.", "Jain", "not willing to relocate"),
    ("I've had burnout. No contract work.", "burnout", "No contract work"),
    ("My brother is ill and I am in Patna at the moment.", "brother ill", "Patna"),
    ("I'm with my family in Surat for the time being.", "family", "Surat"),
    ("Back in Kolkata for my sister's wedding, till March.", "sister wedding", "Kolkata"),
    ("I am fighting a custody case, so I can't leave Delhi.", "custody", "can't leave Delhi"),
]


def test_there_are_thirty() -> None:
    assert len(SENTENCES) == len({text for text, _, _ in SENTENCES}) == 30


@pytest.mark.parametrize(("text", "gone", "kept"), SENTENCES)
def test_the_limit_stays_and_the_reason_goes(text: str, gone: str, kept: str) -> None:
    reading = parse_message(text, "p0001", "2026-12-25", CITIES)
    assert reading.reason_dropped and reading.events
    quotes = [event.source_quote for event in reading.events]
    assert any(kept in quote for quote in quotes if quote), quotes
    assert any(event.reason_dropped for event in reading.events)
    everything = " ".join([*(q for q in quotes if q), *reading.not_understood]).lower()
    for word in gone.lower().split():
        assert not re.search(rf"\b{re.escape(word)}\b", everything), everything
    for quote in quotes:
        assert quote is None or (quote in text and not is_private(quote))


@pytest.mark.parametrize(("text", "gone", "kept"), SENTENCES)
def test_recorded_quotes_are_cut_the_same_way(text: str, gone: str, kept: str) -> None:
    """Even if a recorded answer quoted the whole message."""
    event = parse_message("Pune only", "p0001", "2026-12-25", CITIES).events[0]
    whole = PrefEvent.model_validate({**event.model_dump(), "source_quote": text})
    tidied = Tidy(CITIES, ()).event(whole)
    assert tidied.reason_dropped
    quote = tidied.source_quote or ""
    assert not is_private(quote) and quote in text
    assert not any(re.search(rf"(?i)\b{re.escape(w)}\b", quote) for w in gone.split())


@pytest.mark.parametrize("text", ["my folks are in Pune", "I'm with the folks at home"])
def test_folks_at_home_are_private(text: str) -> None:
    assert is_private(text)


def test_the_example_in_the_architecture() -> None:
    text = "My father is unwell, so I'm back in Jaipur for now"
    assert limit_quote(text, "Jaipur") == ("back in Jaipur for now", True)
    assert limit_quote(text) == ("back in Jaipur for now", True)
    assert limit_quote("I can't move cities.") == ("can't move cities", False)
    assert limit_quote("My father is unwell") == (None, True)


@pytest.mark.parametrize(
    "text",
    [
        "I want healthcare product roles",
        "channel partner sales",
        "backend engineering in Pune",
        "I build dashboards for the business folks",
        "I will not work at FamPay, so please skip that one",
        "strong in operations",
        "I will not go below 18 LPA",
        "ill-defined roles are fine",
    ],
)
def test_ordinary_work_words_are_not_private(text: str) -> None:
    assert not is_private(text)
