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


# Reasons that no list of words foresees. "drevenia", "florrick" and "quillism" are not words.
REASONS = [
    ("Remote only due to HIV", "HIV", "Remote only"),
    ("only remote with my lupus", "lupus", "only remote"),
    ("I need remote for my bipolar disorder", "bipolar disorder", "need remote"),
    ("Being Dalit I want only Pune", "Dalit", "want only Pune"),
    ("Hybrid only because of my PCOS", "PCOS", "Hybrid only"),
    ("I'm trans, so remote only", "trans", "remote only"),
    ("Remote only because of drevenia", "drevenia", "Remote only"),
    ("I can't relocate due to my florrick", "florrick", "can't relocate"),
    ("Only hybrid for my drevenia", "drevenia", "Only hybrid"),
    ("Remote only with my florrick acting up", "florrick", "Remote only"),
    ("Being quillist I want only Pune", "quillist", "want only Pune"),
    ("Remote only on account of a florrick", "florrick", "Remote only"),
    ("Because of drevenia I want only remote", "drevenia", "only remote"),
    ("No contract work because I have drevenia", "drevenia", "No contract work"),
    ("I won't move cities because my florrick is here", "florrick", "won't move cities"),
]


@pytest.mark.parametrize(("text", "gone", "kept"), REASONS)
def test_a_reason_goes_whatever_it_is(text: str, gone: str, kept: str) -> None:
    reading = parse_message(text, "p0001", "2026-12-25", CITIES)
    assert reading.reason_dropped
    quotes = [event.source_quote or "" for event in reading.events]
    assert any(kept in quote for quote in quotes), quotes
    everything = " ".join([*quotes, *reading.not_understood]).lower()
    assert not any(word in everything for word in gone.lower().split()), everything
    whole = PrefEvent.model_validate({**reading.events[0].model_dump(), "source_quote": text})
    tidied = Tidy(CITIES, ()).event(whole)
    assert tidied.reason_dropped
    assert not any(word in (tidied.source_quote or "").lower() for word in gone.lower().split())


@pytest.mark.parametrize(
    "text",
    ["I had an abortion", "I am Catholic", "I'm trans", "PCOS is hard", "I have endometriosis",
     "It is because of my drevenia"],
)  # fmt: skip
def test_a_reason_alone_is_never_echoed(text: str) -> None:
    reading = parse_message(text, "p0001", "2026-12-25", CITIES)
    assert reading.reason_dropped and not reading.not_understood
    shown = Tidy(CITIES, ()).phrase(text)
    assert shown is None or not any(w in shown for w in ("drevenia", "abortion", "Catholic"))


@pytest.mark.parametrize(
    "text",
    ["Remote only for my next role", "Hybrid with my current team works", "I prefer being remote",
     "I don't want being on-site", "At least 20 LPA for my level"],
)  # fmt: skip
def test_ordinary_uses_of_the_same_words_are_kept_whole(text: str) -> None:
    assert limit_quote(text)[1] is False


@pytest.mark.parametrize(
    ("text", "gone", "kept"),
    [
        ("Remote only as I use crutches", "crutches", "Remote only"),
        ("Remote only since I limp badly", "limp", "Remote only"),
        ("No contract work because I observe drevenia", "drevenia", "No contract work"),
        ("Only hybrid as I'm visually impaired", "impaired", "Only hybrid"),
        ("Hybrid only since I keep florrick", "florrick", "Hybrid only"),
        ("As I use a florrick, remote only", "florrick", "remote only"),
    ],
)
def test_a_reason_in_the_first_person_goes(text: str, gone: str, kept: str) -> None:
    test_a_reason_goes_whatever_it_is(text, gone, kept)


@pytest.mark.parametrize(
    "text",
    ["I'm visually impaired", "I use crutches", "I have palsy", "I am a Baptist",
     "I get seizures", "I observe Shabbat", "hard of hearing", "I wear hearing aids"],
)  # fmt: skip
def test_more_private_words_are_never_shown_back(text: str) -> None:
    test_a_reason_alone_is_never_echoed(text)


@pytest.mark.parametrize(
    "text",
    ["As I said, remote only", "Only Pune as I live there", "Remote only since I work better so",
     "As far as I know Pune is fine", "Pune, as I'm based there", "Hybrid as I want to meet people",
     "Contract is fine since I ran my own shop", "Hybrid as I train new joiners"],
)  # fmt: skip
def test_ordinary_clauses_in_the_first_person_are_kept_whole(text: str) -> None:
    assert limit_quote(text)[1] is False


def test_what_was_read_from_a_conversation_keeps_the_earlier_rule() -> None:
    """A frozen person's stored quotes must not move with a rule made after the freeze."""
    said = "Remote only since I keep florrick"
    typed = parse_message(said, "p0001", "2026-12-25", CITIES).events[0]
    spoken = parse_message(said, "p0001", "2026-12-25", CITIES, turn=2).events[0]
    assert (typed.source_quote, typed.reason_dropped) == ("Remote only", True)
    assert spoken.reason_dropped is False
    known = parse_message("Remote only as I use crutches", "p0001", "2026-12-25", CITIES, turn=2)
    assert known.reason_dropped and "crutches" not in repr(known)


@pytest.mark.parametrize("reason", ["due to drevenia", "since I have drevenia"])
def test_a_reason_between_two_dated_jobs_is_not_quoted(reason: str) -> None:
    text = f"I worked 2018-2020, paused {reason}, then worked 2021-2023."
    reading = parse_message(text, "p0001", "2026-12-25", CITIES)
    event = next(e for e in reading.events if e.field == "years_experience")
    assert event.reason_dropped
    assert event.source_quote and "drevenia" not in event.source_quote
    assert "drevenia" not in repr(reading)
