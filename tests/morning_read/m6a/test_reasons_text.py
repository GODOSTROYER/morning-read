"""The words a person reads for each decision, filled from stored rows only."""

from __future__ import annotations

import re
from typing import Any

import pytest

from morning_read import engine, reasons
from morning_read.schemas import DecisionEvent, PrefEvent
from morning_read.world import Scene

from ._engine_world import (
    BASE,
    STRETCH,
    build_corpus,
    event,
    model,
    opening,
    panel,
    person_events,
    place,
    random_people,
    small_corpus,
    years,
)

ME = person_events(
    "p0001",
    {
        "years_experience": 3.0,
        "home_city": "Pune",
        "work_modes_ok": ["hybrid"],
        "pay_floor_lpa": 10.0,
    },
)
JOB: dict[str, Any] = {
    "location": place("Pune"), "work_mode": "hybrid", "experience_years": years(2),
    "pay": {"min": 12e5, "max": None, "currency": "INR", "period": "year"},
}  # fmt: skip


def told(values: Any, events: tuple[PrefEvent, ...] = ME, lam: float = 1.0) -> reasons.Told:
    corpus = build_corpus([(opening(1, "Acme", "Backend Engineer"), values)])
    run = engine.run(Scene(corpus, panel({"p0001": events})), BASE, model(), lam, seed=1)
    row = next(e for e in engine.ledger(run, "code", lambda e: None).events if e.morning == 1)
    return reasons.tell(row, corpus.openings[0], corpus.fields[0], {e.event_id: e for e in events})


def test_a_sent_job_has_one_reason_with_a_quote() -> None:
    sent = told(JOB)
    assert sent.reason == (
        "Fits what you told me about experience, city, way of working and pay. "
        "The posting says: “Years asked for, as invented here”."
    )
    assert sent.check_this is None and sent.question is None
    assert sent.text.startswith("Backend Engineer at Acme. Fits what you told me")


def test_what_is_not_known_is_one_line() -> None:
    sent = told(JOB | {"pay": None, "work_mode": None})
    assert (
        sent.check_this == "Check this: the posting does not state the way of working or the pay."
    )
    conditional = told(JOB | {"experience_years": years(2, None, "with a degree")})
    assert conditional.check_this == (
        "Check this: the years of experience asked for come with a condition: with a degree."
    )
    dollars = {"min": 9e4, "max": None, "currency": "USD", "period": "year"}
    assert "cannot be compared" in str(told(JOB | {"pay": dollars}).check_this)
    assert "I do not know your years" in str(told(JOB, ME[1:]).check_this)


def test_questions() -> None:
    asked = told(JOB | {"location": None})
    assert (
        asked.question
        == "The posting does not say where the job is. Would you still like to see it?"
    )
    change = (*ME, event("p0001", 9, "home_city", "Jaipur", status="pending"))
    waiting = told(JOB, change)
    assert waiting.question == (
        "This job depends on a change you have not confirmed, about your city. Does the change hold?"
    )


def test_a_dropped_quote_is_said_to_be_missing() -> None:
    corpus = build_corpus([(opening(1, "Acme", "Backend Engineer"), JOB)])
    fields = {name: f.model_copy(update={"span": None}) for name, f in corpus.fields[0].items()}
    run = engine.run(Scene(corpus, panel({"p0001": ME})), BASE, model(), 1.0, seed=1)
    row = engine.ledger(run, "code", lambda e: None).events[0]
    prefs = {e.event_id: e for e in ME}
    text = reasons.tell(row, corpus.openings[0], fields, prefs).text
    assert "Quote not stored; see the posting." in text
    from_board = fields | {
        "experience_years": fields["experience_years"].model_copy(update={"ats_field": "years"})
    }
    text = reasons.tell(row, corpus.openings[0], from_board, prefs).text
    assert "The employer's own listing gives this: at least 2 years." in text


@pytest.mark.parametrize(
    ("name", "values", "expected"),
    [
        ("experience", {"experience_years": years(1)}, "It asks for at least 1 year."),
        ("experience", {"experience_years": years(None, 1)}, "It asks for at most 1 year."),
        ("experience", {"experience_years": years(1, 1)}, "It asks for 1 year."),
        ("experience", {"experience_years": years(9, 12)}, "It asks for 9 to 12 years."),
        ("location", {"location": place("Kochi") + place(None, "India")}, "It is in Kochi or India."),
        ("work_mode", {"work_mode": "onsite"}, "It is on site."),
        ("pay", {"pay": {"min": 5e5, "max": 8e5, "currency": "INR", "period": "year"}}, "It pays 5 to 8 lakh a year."),
        ("employment_type", {"employment_type": "full_time"}, "It is full-time."),
        ("role_family", {"role_family": "data_ml"}, "It is a role in data and machine learning."),
        ("role_family", {}, "The posting does not state the kind of role."),
    ],
)  # fmt: skip
def test_posting_values_in_plain_words(name: Any, values: Any, expected: str) -> None:
    corpus = build_corpus([(opening(1, "Acme", "Backend Engineer"), values)])
    assert reasons.posting_words(name, corpus.fields[0], corpus.openings[0]) == expected


def test_the_trace_gives_both_sources() -> None:
    corpus = build_corpus([(opening(1, "Acme", "Backend Engineer"), JOB)])
    run = engine.run(Scene(corpus, panel({"p0001": ME})), BASE, model(), 1.0, seed=1)
    row = engine.ledger(run, "code", lambda e: None).events[0]
    dropped = ME[1].model_copy(update={"source_quote": None, "reason_dropped": True})
    prefs = {e.event_id: e for e in (ME[0], dropped, *ME[2:])}
    steps = {
        s.check: s for s in reasons.trace(row.checks, corpus.openings[0], corpus.fields[0], prefs)
    }
    assert list(steps) == list(row.checks)
    assert steps["experience"].posting_quote == "Years asked for, as invented here"
    assert steps["experience"].person_quotes == ("what was said about years_experience",)
    assert steps["location"].person_quotes == ("reason not kept",)
    assert steps["pay"].result == "pass" and steps["role_family"].person_quotes == ()


def test_every_decision_has_plain_words_and_a_fixed_hash() -> None:
    people = random_people(1, 12)
    scene = Scene(small_corpus(), panel(people))
    index = {o.opening_id: n for n, o in enumerate(scene.corpus.openings)}
    prefs = {e.event_id: e for events in people.values() for e in events}

    def words(row: DecisionEvent) -> str:
        n = index[row.opening_id]
        return reasons.tell(row, scene.corpus.openings[n], scene.corpus.fields[n], prefs).text

    for policy in (BASE, STRETCH):
        for row in engine.ledger(
            engine.run(scene, policy, model(), 0.4, seed=1), "code", lambda e: None
        ).events:
            text = words(row)
            assert not re.search(r"[a-z]_[a-z]|None|\{|\bλ|unknown", text), text
            hashed = reasons.shown_hash(row, text)
            assert (hashed is None) == (row.action == "HOLD")
            assert hashed == reasons.shown_hash(row, words(row))


def test_a_question_says_what_is_really_missing() -> None:
    """The posting asks for 5 years. What is not known is how many the person has."""

    def question(asked: Any) -> str:
        values = {} if asked is None else {"experience_years": asked}
        corpus = build_corpus([(opening(1, "Acme", "Backend Engineer"), values)])
        return reasons._question("experience", corpus.fields[0])

    still = " Would you still like to see it?"
    assert question(years(5)) == "I do not know your years of experience." + still
    assert question(years(5, None, "with a degree")) == (
        "The years of experience asked for come with a condition: with a degree." + still
    )
    assert question(None) == "The posting does not settle how many years it asks for." + still
