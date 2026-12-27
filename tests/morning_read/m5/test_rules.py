"""The rules reader: what it understands, and that nothing it misses goes silently."""

import random
import time

import pytest

from morning_read.config import load_settings
from morning_read.prefs.rules import (
    MAX_MESSAGE,
    NOT_ALL_READ,
    Reading,
    _small_talk,
    _straight,
    months_worked,
    parse_conversation,
    parse_message,
)
from morning_read.prefs.state import Preferences, cities_allowed
from morning_read.text import Cities

CITIES = Cities.load(load_settings().data / "cities.yaml")
TODAY = "2026-12-25"
PERSON = "p0001"


def parse(text: str) -> Reading:
    return parse_message(text, PERSON, TODAY, CITIES)


def found(text: str) -> list[tuple[str, str, object, str]]:
    return [(e.field, e.op, e.value, e.status) for e in parse(text).events]


CASES: list[tuple[str, list[tuple[str, str, object, str]]]] = [
    # city
    ("Kochi", [("home_city", "set", "Kochi", "pending")]),
    ("I live in Pune", [("home_city", "set", "Pune", "active")]),
    ("I've moved to Bangalore for good.", [("home_city", "set", "Bengaluru", "active")]),
    ("Hyderabad is fine", [("cities_ok", "add", ["Hyderabad"], "active")]),
    ("Pune, Hyderabad or Mumbai all work",
     [("cities_ok", "add", ["Hyderabad", "Mumbai", "Pune"], "active")]),
    ("No Mumbai please", [("cities_ok", "remove", ["Mumbai"], "active")]),
    ("Anything but Delhi.", [("cities_ok", "remove", ["Delhi NCR"], "active")]),
    ("Only Bengaluru.", [("cities_ok", "set", ["Bengaluru"], "active")]),
    ("I'm in Jaipur. Just for now.", [("home_city", "set", "Jaipur", "pending")]),
    ("I'm from Jaipur but I live in Bengaluru", [("home_city", "set", "Bengaluru", "active")]),
    # moving
    ("I can't move cities", [("relocation", "set", False, "active")]),
    ("Not willing to relocate.", [("relocation", "set", False, "active")]),
    ("No relocation", [("relocation", "set", False, "active")]),
    ("Can't leave Bengaluru", [("relocation", "set", False, "active")]),
    ("I'd be open to relocating for the right role", [("relocation", "set", True, "active")]),
    ("I can relocate to Pune or Chennai.",
     [("cities_ok", "add", ["Chennai", "Pune"], "active"), ("relocation", "set", True, "active")]),
    # work mode
    ("Remote only from now on.", [("work_modes_ok", "set", ["remote"], "active")]),
    ("Can you switch me to remote only?", [("work_modes_ok", "set", ["remote"], "active")]),
    ("I'd prefer remote.", [("work_modes_ok", "set", ["remote"], "pending")]),
    ("I don't mind onsite", [("work_modes_ok", "add", ["onsite"], "active")]),
    ("Never five days a week in an office", [("work_modes_ok", "remove", ["onsite"], "active")]),
    ("No more than two days a week in the office",
     [("work_modes_ok", "add", ["hybrid"], "active")]),
    ("hybrid or remote, not onsite",
     [("work_modes_ok", "remove", ["onsite"], "active"),
      ("work_modes_ok", "add", ["hybrid", "remote"], "active")]),
    # pay, in Indian formats
    ("18 LPA minimum", [("pay_floor_lpa", "set", 18.0, "active")]),
    ("₹18 lakh at least", [("pay_floor_lpa", "set", 18.0, "active")]),
    ("at least 1.5 lakh a month", [("pay_floor_lpa", "set", 18.0, "active")]),
    ("I need one and a half lakh a month", [("pay_floor_lpa", "set", 18.0, "active")]),
    ("Nothing below 25L", [("pay_floor_lpa", "set", 25.0, "active")]),
    ("minimum ₹18,00,000 per year", [("pay_floor_lpa", "set", 18.0, "active")]),
    ("At least 80k a month", [("pay_floor_lpa", "set", 9.6, "active")]),
    ("minimum eighteen lakhs", [("pay_floor_lpa", "set", 18.0, "active")]),
    ("I'm expecting around 22-25 LPA", [("pay_floor_lpa", "set", 22.0, "active")]),
    ("25L", [("pay_floor_lpa", "set", 25.0, "pending")]),
    ("Salary doesn't matter", [("pay_floor_lpa", "remove", None, "active")]),
    # employment
    ("No contract roles", [("employment_types_ok", "remove", ["contract"], "active")]),
    ("Open to contract work too", [("employment_types_ok", "add", ["contract"], "active")]),
    ("Only full-time roles", [("employment_types_ok", "set", ["full_time"], "active")]),
    # experience
    ("I have 6.5 years of experience", [("years_experience", "set", 6.5, "active")]),
    ("6 years and 4 months of experience in total", [("years_experience", "set", 6.3, "active")]),
    ("I've been a product manager for 7 years", [("years_experience", "set", 7.0, "active")]),
]  # fmt: skip


@pytest.mark.parametrize(("text", "expected"), CASES, ids=[text for text, _ in CASES])
def test_understood(text: str, expected: list[tuple[str, str, object, str]]) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "I've moved to Zanthar",
        "Would like a four day week",
        "asdf qwer",
        "🙂🙂",
        "$100k",
        "Please stop sending Paytm jobs",
        "I make 18 LPA now",
        "3 years of Java",
        "My friend just moved to Pune",
        "What's the weather like in Pune?",
        "I used to work in Mumbai",
        "Better jobs",
    ],
)
def test_not_understood_is_quoted_and_changes_nothing(text: str) -> None:
    reading = parse(text)
    assert reading.events == ()
    assert reading.not_understood
    assert all(phrase in text for phrase in reading.not_understood)


def test_a_part_that_was_missed_is_quoted_beside_what_was_read() -> None:
    reading = parse("Hybrid in Pune is fine, with a four day week")
    assert {e.field for e in reading.events} == {"work_modes_ok", "cities_ok"}
    assert any("four day" in phrase for phrase in reading.not_understood)


def test_a_condition_is_never_applied_and_never_lost() -> None:
    for text in ("Onsite is okay only if it's in Pune", "I'm fine with Hyderabad if it pays 30 LPA",
                 "Remote only, unless the office is in Bengaluru"):  # fmt: skip
        reading = parse(text)
        assert reading.events and all(e.status == "pending" for e in reading.events), text
        assert any(word in " ".join(reading.not_understood) for word in ("if", "unless")), text


def test_small_talk_needs_no_reply() -> None:
    for text in ("Thanks, that looks great!", "ok", "Good morning"):
        assert parse(text) == Reading((), (), False)


def test_kochi_is_in_india_and_an_unknown_place_is_nowhere() -> None:
    kochi = CITIES.resolve("Kochi")
    assert kochi is not None and (kochi.city, kochi.country) == ("Kochi", "India")
    for name, city in {"bangalore": "Bengaluru", "Gurugram": "Delhi NCR", "new  delhi": "Delhi NCR",
                       "Pune, India": "Pune", "NYC": "New York"}.items():  # fmt: skip
        place = CITIES.resolve(name)
        assert place is not None and place.city == city
    assert CITIES.resolve("Zanthar") is None and CITIES.resolve("Pune, France") is None
    assert CITIES.resolve("anywhere") is None and CITIES.find("contact us in time") == []


# --- experience from dates ---


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("I did an internship from May 2024 to July 2024 and another from Jan 2025 to Jun 2025.",
         0.8),
        ("Two internships: May-Jul 2024 at a fintech, and Dec 2024 to Feb 2025 at a bank. No job yet.",
         0.5),
        ("Interned 05/2024 - 07/2024, then 01/2025 to 06/2025", 0.8),
        ("I worked as an analyst from Jan 2025 to present", 2.0),
        ("B.Tech from Aug 2020 to May 2024, then an internship from June 2024 to Aug 2024", 0.2),
        ("Internships: Jan 2025 to Mar 2025, and Feb 2025 to Apr 2025", 0.3),
        ("4 years of experience, last job Jan 2024 to Mar 2024", 4.0),
        ("I'm a fresher", 0.0),
    ],
)  # fmt: skip
def test_experience(text: str, years: float) -> None:
    events = [e for e in parse(text).events if e.field == "years_experience"]
    assert [e.value for e in events] == [years]


def test_months_count_both_ends_and_overlaps_once() -> None:
    assert months_worked("interned from may 2024 to july 2024", TODAY)[0] == 3
    assert months_worked("job jan 2025 to mar 2025; job feb 2025 to apr 2025", TODAY)[0] == 4
    assert months_worked("job from mar 2030 to apr 2030", TODAY)[0] == 0


# --- the scripted demo (docs/DEMO.md) ---

SCRIPTED = "My father is unwell, so I'm back in Jaipur for now."
# Invented rewordings. The browser test of the full demo brings its own.
REWORDED = [
    "Dad's not keeping well, so I've come back to Jaipur for a while.",
    "I'm staying in Jaipur these days because my father is ill.",
    "Had to move back to Jaipur temporarily, papa is sick.",
    "Currently in Jaipur with my parents, my dad had surgery.",
    "Family situation, need to be near home in Jaipur for some time.",
    "I might be based out of Jaipur for a couple of months, dad isn't well.",
    "Papa's health has gone down so I'm working out of Jaipur at the moment",
]


def person() -> Preferences:
    prefs = Preferences({})
    prefs.record(PERSON, parse("I live in Bengaluru.").events, TODAY)
    return prefs


@pytest.mark.parametrize("text", [SCRIPTED, *REWORDED])
def test_the_scripted_message_gives_a_pending_city_and_one_question(text: str) -> None:
    prefs, reading = person(), parse(text)
    assert prefs.record(PERSON, reading.events, TODAY) == "pending"
    state = prefs.current_state(PERSON, TODAY)
    assert [(e.field, e.value) for e in state.pending] == [("home_city", "Jaipur")]
    assert state.get("home_city") == "Bengaluru"
    assert state.question is not None and "Jaipur" in state.question.text
    assert reading.reason_dropped and all(e.reason_dropped for e in state.pending)
    shown = " ".join([state.question.text, *reading.not_understood,
                      *(e.source_quote or "" for e in prefs.events(PERSON))]).lower()  # fmt: skip
    for word in ("father", "unwell", "dad", "papa", "parents", "sick", "surgery", "family"):
        assert word not in shown


def test_the_scripted_quote() -> None:
    (event,) = parse(SCRIPTED).events
    assert event.source_quote == "back in Jaipur for now" and event.reason_dropped


def test_no_move_and_then_a_city_gives_one_question() -> None:
    prefs = person()
    assert prefs.record(PERSON, parse("I can't move cities").events, TODAY) == "apply"
    assert prefs.record(PERSON, parse("Hyderabad is fine").events, TODAY) == "ask"
    state = prefs.current_state(PERSON, TODAY)
    assert state.question is not None and state.question.kind == "conflict"
    places = cities_allowed(state)
    assert places is not None and places.cities == ("Bengaluru",) and not places.any_in_country


@pytest.mark.parametrize(
    "text",
    [
        "I won't move cities as my wife works in Pune.",
        "I can't relocate because of my wife's job in Pune.",
        "I won't move, my son studies in Delhi",
    ],
)
def test_a_city_inside_a_reason_is_not_a_wish(text: str) -> None:
    assert found(text) == [("relocation", "set", False, "active")]


def test_end_dates() -> None:
    for text, day in {
        "I'm in Jaipur until March": "2027-03-31",
        "I'm in Jaipur till 15 January": "2027-01-15",
        "I'm in Jaipur for the next two weeks": "2027-01-08",
        "I'm in Jaipur for three months": "2027-03-25",
    }.items():
        (event,) = parse(text).events
        assert (event.value, event.valid_until) == ("Jaipur", day), text


def test_a_conversation_is_read_turn_by_turn() -> None:
    turns = [
        (2, "I live in Gurgaon and I don't want to move. Hybrid or remote is fine."),
        (4, "I have 6.3 years of experience. I said 20 LPA before, but I won't go below 24 LPA."),
    ]
    prefs = Preferences({})
    reading = parse_conversation(turns, PERSON, TODAY, CITIES)
    prefs.record(PERSON, reading.events, TODAY, whole_story=True)
    state = prefs.current_state(PERSON, TODAY)
    assert state.get("home_city") == "Delhi NCR" and state.get("relocation") is False
    assert state.get("work_modes_ok") == ["hybrid", "remote"]
    assert state.get("years_experience") == 6.3 and state.get("pay_floor_lpa") == 24.0
    assert {e.turn for e in reading.events} == {2, 4}


# --- hostile input ---


def test_any_text_is_read_quickly_and_never_breaks() -> None:
    rng = random.Random(3)
    bits = ["Pune", "not", "remote", ",", "only", "18", "LPA", "₹", "until", "May 2024", "to", "\n",
            "<b>", "my father", "?", ".", "is fine", "can't move", "🙂", "\x00", "ß", "İ", "1,",
            "for 999999 months", "till 99 Feb 2023", "5 years", "if", "\u202e", "“", "and", "00/2024 - 13/2024"]  # fmt: skip
    slowest = 0.0
    texts = [" ".join(rng.choices(bits, k=rng.randint(1, 60))) for _ in range(1500)]
    texts += [(bit + " ") * 8000 for bit in bits] + ["Pune, " * 4000, "a" * 20_000, "", "   "]
    for text in texts:
        before = time.perf_counter()
        reading = parse(text)
        slowest = max(slowest, time.perf_counter() - before)
        for event in reading.events:
            assert event.source_quote is None or event.source_quote in text
        assert all(len(phrase) <= 200 for phrase in reading.not_understood)
        if text.strip() and not reading.events and not reading.reason_dropped:
            assert reading.not_understood or _small_talk(_straight(text))  # never silent
    assert slowest < 3


# --- ways of speaking met in the conversations of the 40 dev people. Reworded here. ---


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("Backend work, 7 years and 5 months in.", 7.4),
        ("Data engineer, 11.5 years. Mostly SQL.", 11.5),
        ("Field sales. 14.3 years of it, all in Pune.", 14.3),
        ("I'm in marketing, been at it 5 years and 2 months now.", 5.2),
        ("I'm a tester, been doing this for 12.2 years.", 12.2),
        ("Machine learning, for 14 years and 1 month.", 14.1),
        ("I said it wrong, it's not 9.6 years, it's 8 years and 7 months.", 8.6),
        ("I told you 23 years, that was a slip, the right number is 21.2 years.", 21.2),
        ("A correction: I said 4.6 years earlier, that was wrong, it is 2.6 years.", 2.6),
        ("I said 12 years but that's wrong, it's actually 10 years and 2 months.", 10.2),
    ],
)
def test_experience_as_people_say_it(text: str, years: float) -> None:
    assert [e.value for e in parse(text).events if e.field == "years_experience"] == [years]


@pytest.mark.parametrize("text", ["3 years of Java", "a two year notice bond, 2 years ago"])
def test_other_years_are_not_experience(text: str) -> None:
    assert not [e for e in parse(text).events if e.field == "years_experience"]


ALL_MODES = ["hybrid", "onsite", "remote"]


@pytest.mark.parametrize(
    ("text", "field", "value"),
    [
        ("Office, hybrid, fully remote, any of them is fine.", "work_modes_ok", ALL_MODES),
        ("On-site, hybrid or remote are all equally fine with me.", "work_modes_ok", ALL_MODES),
        ("On-site, hybrid or remote, any of the three is fine.", "work_modes_ok", ALL_MODES),
        ("Remote, hybrid, in the office, I'm okay with any of it.", "work_modes_ok", ALL_MODES),
        ("Coming to office every day, hybrid, remote, any of them is fine.", "work_modes_ok",
         ALL_MODES),
        ("Remote is good. On-site I don't want, sitting in an office isn't for me.",
         "work_modes_ok", ["remote"]),
        ("I want remote only. Hybrid and on-site are both out.", "work_modes_ok", ["remote"]),
        ("Remote is great, but fully in-office I don't want.", "work_modes_ok", ["remote"]),
        ("Remote is good. Fully on-site, though, I don't want that.", "work_modes_ok", ["remote"]),
        ("Remote is fine. A role that is on-site does not suit me.", "work_modes_ok", ["remote"]),
        ("Hybrid is nice and so is remote. What I don't want is being on-site.",
         "work_modes_ok", ["hybrid", "remote"]),
        ("Hybrid is fine, and remote is equally fine.", "work_modes_ok", ["hybrid", "remote"]),
        ("Full-time or an internship, both work.", "employment_types_ok",
         ["full_time", "internship"]),
        ("It can be a full-time position or a contract, I'm open to either.",
         "employment_types_ok", ["contract", "full_time"]),
        ("It should be a proper full-time job, no contract work and no internships.",
         "employment_types_ok", ["full_time"]),
        ("I'm in Mumbai. I'd move to Pune.", "home_city", "Mumbai"),
        ("I'm in Mumbai. I'd move to Pune.", "cities_ok", ["Pune"]),
        ("I live in Pune, and I'd be glad to move to Delhi for work.", "home_city", "Pune"),
        ("I live in Pune, and I'd shift to Delhi or Kochi.", "cities_ok", ["Delhi NCR", "Kochi"]),
        ("I'd pack my bags for Kochi", "relocation", True),
        ("I live in Pune and I'd move to Kochi or Mumbai. Take Mumbai off, I would not move there.",
         "cities_ok", ["Kochi"]),
        ("I live in Pune. Kochi is the only city I would move to.", "cities_ok", ["Kochi"]),
        ("I'm in Pune and I'm staying here.", "relocation", False),
        ("I'm in Pune, not looking at other cities.", "relocation", False),
        ("I live in Pune, so nothing in another city.", "relocation", False),
    ],
)  # fmt: skip
def test_limits_as_people_say_them(text: str, field: str, value: object) -> None:
    prefs = Preferences({})
    reading = parse_conversation([(2, text)], PERSON, TODAY, CITIES)
    prefs.record(PERSON, reading.events, TODAY, whole_story=True)
    state = prefs.current_state(PERSON, TODAY)
    assert state.get(field) == value  # type: ignore[arg-type]
    assert not state.pending


def test_staying_somewhere_for_now_is_not_a_limit() -> None:
    assert not [e for e in parse("I'm staying here for now.").events if e.status == "active"]


# --- found by the review ---


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("No work experience. Internships: June 2023 to Aug 2023, Jan 2024 to Mar 2024.", 0.5),
        ("Fresher. Interned May 2024 to July 2024 and Jan 2025 to March 2025.", 0.5),
        ("I'm a fresher with two internships, June 2023 to Aug 2023 and Jan 2024 to Mar 2024, "
         "but no full-time job yet.", 0.5),
        ("Never had a full-time job. Intern from Jan 2025 to June 2025.", 0.5),
        ("No work experience yet, I did B.Tech from Aug 2021 to May 2025.", 0.0),
    ],
)  # fmt: skip
def test_dated_internships_beat_no_experience(text: str, years: float) -> None:
    events = parse(text).events
    assert [e.value for e in events if e.field == "years_experience"] == [years]
    assert not [e for e in events if e.field == "employment_types_ok"]


@pytest.mark.parametrize(
    "text",
    ["no full-time job yet", "I've never had a full-time job", "I haven't had a permanent role yet",
     "I have no contract experience so far"],
)  # fmt: skip
def test_not_having_had_a_job_is_no_wish(text: str) -> None:
    assert not [e for e in parse(text).events if e.field == "employment_types_ok"]


def test_a_refused_kind_of_job_is_still_a_wish() -> None:
    assert found("No contract jobs, please") == [
        ("employment_types_ok", "remove", ["contract"], "active")
    ]


@pytest.mark.parametrize("name", ["İstanbul", "Mumbaı", "I live in İndore", "DELHİ", "PUNE ſ"])  # noqa: RUF001
def test_odd_letters_never_break_the_reader(name: str) -> None:
    reading = parse(name)
    assert reading.events or reading.not_understood


def test_a_long_message_says_that_its_end_was_not_read() -> None:
    long = "I live in Pune. " + "Nothing else to add here really. " * 70
    for end, private in (("Never below 30 LPA", False), ("My father has cancer.", True)):
        reading = parse(f"{long} {end}")
        assert reading.not_understood[-1] == NOT_ALL_READ
        assert "2,000" in NOT_ALL_READ
        assert reading.reason_dropped is private
        assert end not in " ".join(reading.not_understood)
        assert ("home_city", "Pune") in [(e.field, e.value) for e in reading.events]
    assert NOT_ALL_READ not in parse("I live in Pune.").not_understood


def test_the_cut_never_splits_a_word() -> None:
    text = "x" * (MAX_MESSAGE - 3) + " Pune is fine"
    assert not parse(text).events


def test_back_in_a_city_is_only_a_possible_change() -> None:
    assert found("I'm back in Jaipur") == [("home_city", "set", "Jaipur", "pending")]


# --- found by the second audit ---


def quoted(text: str, field: str | None) -> None:
    """Nothing changes (in `field`, or at all) and the words come back as not understood."""
    reading = parse(text)
    changed = [e for e in reading.events if field is None or e.field == field]
    assert changed == [], [(e.field, e.op, e.value) for e in changed]
    assert reading.not_understood, text


@pytest.mark.parametrize(
    "text",
    [
        "Raise my minimum pay by 5 lakh", "Add 4 lakh to my minimum pay", "I won't go above 40 LPA",
        "I could go lower than 40 LPA", "Lower my floor by 3 LPA", "Increase it by another 2 lakhs",
        "Please bump my minimum pay up by 5 lakh", "Reduce my minimum by about 6 lakh a year",
        "I want 5 lakh more than now", "Make my minimum 4 lakh higher", "Cut 3 lakh from my minimum",
        "I'd be fine going below 30 LPA", "I don't need more than 30 LPA", "Never above 40 LPA",
        "I wouldn't mind less than 25 LPA", "I can't ask for more than 35 LPA",
        "Raise my minimum from 24 to 30 LPA", "Increase my minimum pay 5 lakh",
        "Not more than 40 LPA please",
    ],
)  # fmt: skip
def test_a_relative_or_upper_figure_is_no_floor(text: str) -> None:
    quoted(text, None)


@pytest.mark.parametrize(
    ("text", "floor"),
    [
        ("Raise my minimum pay to 30 LPA", 30.0), ("Lower my floor to 25 LPA", 25.0),
        ("I won't go below 40 LPA", 40.0), ("I can't go lower than 28 LPA", 28.0),
        ("Nothing below 18 LPA", 18.0), ("At least 30 LPA", 30.0),
        ("I would never accept less than 32 LPA", 32.0), ("I want more than 30 LPA", 30.0),
        ("No less than 22 LPA", 22.0), ("Increase my minimum pay to 5 lakh", 5.0),
    ],
)  # fmt: skip
def test_a_plain_floor_is_still_read(text: str, floor: float) -> None:
    assert [e.value for e in parse(text).events if e.field == "pay_floor_lpa"] == [floor]


@pytest.mark.parametrize(
    "text",
    [
        "I wouldn't say no to Chennai", "I don't need remote", "I'm no longer against moving",
        "Remote isn't a must", "Remote is not necessary", "It doesn't have to be remote",
        "I would never refuse Pune", "I won't rule out contract work", "I don't hate on-site",
        "There's no city I wouldn't consider, Pune included", "Don't show me jobs that aren't remote",
        "I'm not really opposed to relocating", "I don't need to relocate", "No need for remote",
        "I can't say I'd avoid Mumbai", "On-site is not a dealbreaker", "No job without remote",
        "I don't need an office", "I wouldn't turn down hybrid", "I never said no to internships",
    ],
)  # fmt: skip
def test_a_double_negative_is_quoted_not_read(text: str) -> None:
    quoted(text, None)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("No, I don't want on-site", ("work_modes_ok", "remove", ["onsite"])),
        ("No I won't relocate", ("relocation", "set", False)),
        ("I can't relocate, not even for a year", ("relocation", "set", False)),
        ("Not Mumbai, not Pune", ("cities_ok", "remove", ["Mumbai", "Pune"])),
        ("No contract, no internships",
         ("employment_types_ok", "remove", ["contract", "internship"])),
        ("I don't mind remote", ("work_modes_ok", "add", ["remote"])),
        ("I don't mind moving", ("relocation", "set", True)),
        ("I can't relocate as I don't drive", ("relocation", "set", False)),
        ("I need no contract work", ("employment_types_ok", "remove", ["contract"])),
    ],
)  # fmt: skip
def test_a_plain_refusal_is_still_read(text: str, expected: tuple[str, str, object]) -> None:
    read: dict[tuple[str, str], object] = {}
    for e in parse(text).events:
        old = read.get((e.field, e.op))
        both = isinstance(old, list) and isinstance(e.value, list)
        read[e.field, e.op] = sorted({*old, *e.value}) if both else e.value  # type: ignore[misc]
    assert read.get(expected[:2]) == expected[2], read
