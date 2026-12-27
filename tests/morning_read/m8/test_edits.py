"""What someone types about themselves: read, applied, asked about, taken back, forgotten."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

import pytest

from morning_read.web import words
from morning_read.web.demo import Demo
from tests.morning_read.r1._page import read

from . import _world
from .conftest import MANY, Clock, Visitor, app_client, form, visits

RECORDED = "Read by a model earlier (recorded)"
RULES = "Read by simple rules just now"


@pytest.fixture(scope="module")
def unrecorded(committed_demo: Demo) -> Demo:
    """What `make demo` serves, with the recordings taken out."""
    return replace(committed_demo, messages={})


@pytest.fixture
def visitor(client: Any) -> Visitor:
    return Visitor(client)


def held_person(demo: Demo) -> str:
    """The first person who will not move and whose list today depends on where they live."""
    client = app_client(demo, posts_a_minute=MANY)
    for person_id in sorted(demo.people):
        state = demo.week(person_id).state
        if state.pending or state.get("relocation") is not False:
            continue
        if Visitor(client, person_id).say(_world.SCRIPTED)["question"]:
            return person_id
    raise AssertionError("nobody's list depends on it")


@pytest.mark.parametrize("text", [_world.SCRIPTED, *_world.PARAPHRASES])
def test_the_rules_read_the_scripted_message_and_its_rewordings(
    unrecorded: Demo, text: str
) -> None:
    """Without recordings: the first four give a possible city, a held job and one question. The
    others change the city or quote what was not understood."""
    client = app_client(unrecorded)
    found = Visitor(client, held_person(unrecorded)).say(text)
    assert found["read_by"] == RULES
    waiting = [change for change in found["waiting"] if "Jaipur" in change]
    if text in (_world.SCRIPTED, *_world.PARAPHRASES[:3]):
        assert waiting == ["City: Jaipur, India"]
        assert found["held_for_answer"] >= 1
        assert found["question"]["text"].count("Jaipur") == 1
    else:
        assert waiting or [c for c in found["changed"] if "Jaipur" in c] or found["not_understood"]


def test_a_recorded_example_is_said_to_be_recorded(client: Any, visitor: Visitor) -> None:
    for body in ({"example": "d01"}, {"message": _world.SCRIPTED}, {"message": "my father is  unwell so I'm back in jaipur for now"}):  # fmt: skip
        found = Visitor(client).send(**body)
        assert found["read_by"] == RECORDED, body
        assert found["waiting"] == ["City: Jaipur, India"] and found["reason_dropped"]
    assert visitor.say("Pune is also fine")["read_by"] == RULES


def test_private_words_are_kept_nowhere(invented_demo: Demo, caplog: pytest.LogCaptureFixture,
                                        capfd: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    """Not in the answer, the panel, the session or the logs."""
    caplog.set_level("DEBUG")
    for demo in (invented_demo, _world.demo(recorded=False)):
        client = app_client(demo)
        answer = form(client, "/api/morning/p0001/edit", {"message": _world.SCRIPTED})
        assert answer.status_code == 200 and "Jaipur" in answer.text
        assert "reason not kept" in read(answer.text).words
        (token,) = visits(answer.text)
        later = client.get(f"/morning/p0001?day=2&visit={token}")
        assert "Jaipur" in later.text
        kept = repr(vars(client.app.state.sessions)) + "".join(
            repr(vars(session)) for session in client.app.state.sessions.kept.values()
        )
        assert "back in Jaipur for now" in kept
        out = capfd.readouterr()
        for place in (answer.text, later.text, kept, caplog.text, out.out, out.err):
            assert "father" not in place.lower() and "unwell" not in place.lower()


def test_typed_text_reaches_no_log_even_when_reading_fails(
    invented_demo: Demo, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """An error message may repeat its input, so only its kind is logged."""
    from morning_read.web import editing, paste

    def breaks(text: str, *_: object, **__: object) -> None:
        raise ValueError(f"cannot read {text}")

    monkeypatch.setattr(editing, "parse_message", breaks)
    monkeypatch.setattr(paste, "to_rows", lambda *a, **k: breaks("marzipan elephant"))
    caplog.set_level("DEBUG")
    client = app_client(invented_demo)
    typed = "marzipan elephant in Pune"
    for path, body in (
        ("/api/morning/p0001/edit", {"message": typed}),
        ("/api/try", {"person": "p0001", "text": typed}),
    ):
        answer = form(client, path, body)
        assert answer.status_code == 200 and "could not be read" in answer.text
        assert client.post(path, json=body).status_code == 422
    out = capfd.readouterr()
    for place in (caplog.text, out.out, out.err):
        assert "marzipan" not in place
    assert "ValueError" in caplog.text


def test_no_move_then_a_city_asks_which_holds(invented_demo: Demo, client: Any) -> None:
    """The jobs that vanish are named with the rule. The older rule stays until answered."""
    seen_gone = 0
    for person_id in sorted(invented_demo.people):
        week = invented_demo.week(person_id)
        others = set(week.state.get("cities_ok") or ()) - {week.state.get("home_city")}
        if week.state.pending or not others:
            continue
        visitor = Visitor(client, person_id)
        first = visitor.send(message="Atlantis")["jobs"]
        found = visitor.say("I can't move cities")
        assert found["changed"] == ["Willing to move: No"]
        now = {job["opening_id"] for job in found["jobs"]}
        gone = {job["opening_id"]: job["why"] for job in found["gone"]}
        assert set(gone) == {job["opening_id"] for job in first} - now
        for why in gone.values():
            assert why.strip()
        seen_gone += sum("about city" in why for why in gone.values())
        after = visitor.say("Hyderabad is fine")
        assert "Which holds?" in after["question"]["text"]
        assert after["question"]["text"].count("?") == 1
        assert {job["opening_id"] for job in after["jobs"]} <= now
        told = {fact["label"]: fact["value"] for fact in after["known"]}
        assert told["Willing to move"] == "No"
        yes = visitor.send(event=after["question"]["id"], answer="yes")
        assert yes["question"] is None
        assert {f["label"]: f["value"] for f in yes["known"]}["Willing to move"] == "Yes"
    assert seen_gone, "nobody lost a job to the rule on cities"


def test_undo_restores_the_exact_list(client: Any) -> None:
    visitor = Visitor(client, "p0007")
    states = [visitor.send(message="Atlantis")]
    for text in ("remote only", "I can't move cities", "Minimum 45 LPA", "Hyderabad is fine"):
        states.append(visitor.say(text))
    for earlier in reversed(states[:-1]):
        back = visitor.send("undo")
        for part in ("jobs", "known", "question", "closest", "held_for_answer"):
            assert back[part] == earlier[part], part
    assert visitor.send("undo")["note"] == words.NOTHING_TO_UNDO


def test_kochi_is_in_india_and_an_unknown_country_is_never_anywhere(client: Any) -> None:
    visitor = Visitor(client, "p0002")
    found = visitor.say("Kochi")
    assert found["waiting"] == ["City: Kochi, India"] and not found["not_understood"]
    pending = visitor.given["visit"]
    assert pending
    question = found["question"] or found["possible"]
    told = visitor.send(event=question["id"], answer="yes")
    assert {f["label"]: f["value"] for f in told["known"]}["City"] == "Kochi, India"
    before = [job["opening_id"] for job in told["jobs"]]
    for unknown in ("Narnia", "I live in Atlantis"):
        found = visitor.say(unknown)
        assert found["not_understood"] and not found["changed"] and not found["waiting"]
        assert [job["opening_id"] for job in found["jobs"]] == before
        assert {f["label"]: f["value"] for f in found["known"]}["City"] == "Kochi, India"


def test_two_internships_are_months_not_zero(client: Any) -> None:
    found = Visitor(client).say(
        "I interned from June 2024 to August 2024 and again from January 2025 to April 2025. "
        "No full-time job yet."
    )
    years = {f["label"]: f["value"] for f in found["known"]}["Years of experience"]
    assert years == "0.6 years"


def test_what_is_not_understood_is_quoted_with_the_form_beside_it(client: Any) -> None:
    answer = form(client, "/api/morning/p0001/edit", {"message": "My granny likes purple elephants"})  # fmt: skip
    assert "“My granny likes purple elephants”" in read(answer.text).words
    assert '<details id="edit-form" open>' in answer.text and 'href="#edit-form"' in answer.text


def test_an_impossible_wish_gives_an_empty_morning_and_the_closest_miss(client: Any) -> None:
    visitor = Visitor(client, "p0003")
    found = visitor.send(
        form="1", home_city="Kochi", relocation="no", work_modes_ok=["onsite"],
        employment_types_ok=["contract"], cities_ok="",
    )  # fmt: skip
    assert found["jobs"] == [] and found["closest"] is not None
    assert "it goes against what you told me about" in found["closest"]["reason"]


def test_the_form_changes_only_what_was_changed_and_is_its_source(client: Any) -> None:
    visitor = Visitor(client, "p0005")
    before = visitor.send(message="Atlantis")["known"]
    found = visitor.send(form="1", pay_floor_lpa="37.5")
    assert found["changed"] == ["Lowest pay, lakh a year: 37.5"]
    changed = [fact for fact in found["known"] if fact not in before]
    assert [(f["label"], f["sources"]) for f in changed] == [
        ("Lowest pay, lakh a year", ["chosen in the form"])
    ]
    for field, typed in (("home_city", "Atlantis"), ("pay_floor_lpa", "lots"),
                         ("years_experience", "-4"), ("cities_ok", "Pune, Narnia"),
                         ("pay_floor_lpa", "nan"), ("work_modes_ok", ["flying"])):  # fmt: skip
        wrong = visitor.send(form="1", **{field: typed})
        assert wrong["problems"] and not wrong["changed"], field
        assert wrong["known"] == found["known"]


def test_a_card_and_the_panel_never_disagree(client: Any, invented_demo: Demo) -> None:
    """After any sequence of edits: a job that is sent fits every fact, and every fact has a source."""
    import random

    draw = random.Random(8)
    said = ["remote only", "Pune also works", "I can't move cities", "Hyderabad is fine", "Kochi",
            "Minimum 30 LPA", "I have 4 years of experience", "contract is fine too",
            "Mumbai is off the table", _world.SCRIPTED]  # fmt: skip
    label = {"onsite": "On site", "hybrid": "Hybrid", "remote": "Remote"}
    for person_id in ("p0001", "p0004", "p0009"):
        visitor = Visitor(client, person_id)
        for _ in range(12):
            step = draw.random()
            found = visitor.send("undo") if step < 0.2 else visitor.say(draw.choice(said))
            if found["question"] and draw.random() < 0.5:
                found = visitor.send(event=found["question"]["id"], answer=draw.choice(["yes", "no"]))  # fmt: skip
            known = {fact["label"]: fact for fact in found["known"]}
            assert all(fact["sources"] for fact in known.values())
            for job in found["jobs"]:
                o = invented_demo.corpus.index_of[job["opening_id"]]
                fields = invented_demo.corpus.fields[o]
                mode, pay = fields["work_mode"], fields["pay"]
                if mode.state == "stated" and "Ways of working" in known:
                    allowed = known["Ways of working"]["value"].lower()
                    assert label[str(mode.value)].lower().replace("on site", "onsite") in allowed.replace("on site", "onsite")  # fmt: skip
                if known.get("Willing to move", {}).get("value") == "No":
                    city = fields["location"].value[0]["city"]
                    home = known["City"]["value"].split(",")[0]
                    assert city in (home, None) or mode.value == "remote"
                assert pay is not None


def test_a_reload_or_an_hour_gives_a_clean_start(invented_demo: Demo) -> None:
    clock = Clock()
    client = app_client(invented_demo, clock=clock)
    note = words.CLEAN_START
    plain = client.get("/morning/p0001").text
    edited = form(client, "/api/morning/p0001/edit", {"message": "remote only"})
    address = str(edited.url)
    assert "visit=" in address and note not in edited.text and "Remote" in edited.text
    again = client.get(address)
    assert note in read(again.text).words
    strip = lambda text: re.sub(r"\s+", " ", text[text.index('id="sent"') :])  # noqa: E731
    assert strip(again.text) == strip(plain)

    (token,) = visits(edited.text)
    assert note not in client.get(f"/morning/p0001?day=2&visit={token}").text
    clock.now += 3601
    late = client.get(f"/morning/p0001?day=3&visit={token}").text
    assert note in read(late).words
    assert not client.app.state.sessions.kept


def test_the_edited_state_follows_the_links(client: Any) -> None:
    """Other mornings, the other rule and the trace of a job show the edited preferences."""
    edited = form(client, "/api/morning/p0001/edit", {"message": "I have 11 years of experience"})
    (token,) = visits(edited.text)
    page = client.get(f"/morning/p0001?day=2&rule=stretch-1y&visit={token}")
    assert "11 years" in page.text
    link = re.findall(r'<h3><a href="(/\?person=[^"]+)"', page.text)[0].replace("&amp;", "&")
    trace = client.get(link).text
    assert "“11 years of experience”" in read(trace).words
    assert "11 years" not in client.get("/morning/p0001").text


def test_an_address_that_only_takes_forms_leads_back(client: Any) -> None:
    for path, to in (("/api/morning/p0001/edit", "/morning/p0001"), ("/api/try", "/try")):
        answer = client.get(path, follow_redirects=False)
        assert (answer.status_code, answer.headers["location"]) == (303, to)


def test_too_many_posts_get_a_plain_answer(invented_demo: Demo) -> None:
    clock = Clock()
    client = app_client(invented_demo, clock=clock)
    codes = [client.post("/api/morning/p0001/undo", json={}).status_code for _ in range(31)]
    assert codes == [200] * 30 + [429]
    page = form(client, "/api/try", {"person": "p0001", "text": "x"})
    assert page.status_code == 429 and "Wait a minute" in page.text
    assert client.get("/morning/p0001").status_code == 200
    clock.now += 61
    assert client.post("/api/morning/p0001/undo", json={}).status_code == 200


@pytest.mark.parametrize(
    ("body", "kind"),
    [(b"\xff\xfe{", "application/json"), (b"[1]", "application/json"), (b"{\"message\": 3}", "application/json"),
     (b"{\"message\": \"\\ud800 Pune\"}", "application/json"), (b"message=%FF%00%F0", "application/x-www-form-urlencoded"),
     (b"a&" * 5000, "application/x-www-form-urlencoded"), (b"x" * 2_000_000, "text/plain"),
     (b"[" * 100_000, "application/json"), (b"", "application/json"),
     (b"--x\r\ncontent-disposition: form-data; name=message\r\n\r\nhi\r\n--x--", "multipart/form-data; boundary=x")],
)  # fmt: skip
def test_a_broken_body_gets_a_plain_answer(client: Any, body: bytes, kind: str) -> None:
    for path in ("/api/morning/p0001/edit", "/api/morning/p0001/undo", "/api/try", "/api/replay"):
        for accept in ("text/html", "application/json"):
            answer = client.post(path, content=body, headers={"Content-Type": kind, "Accept": accept})  # fmt: skip
            assert answer.status_code < 500, (path, answer.text)
            assert "Traceback" not in answer.text


def test_every_text_box_has_the_warning(site: Any) -> None:
    for path in ("/morning/p0001", "/try"):
        html = site.get(path).text
        forms = [f for f in re.findall(r"<form.*?</form>", html, re.S)
                 if "<textarea" in f or 'type="text"' in f or 'type="number"' in f]  # fmt: skip
        assert forms
        for one in forms:
            assert "Don't enter real personal details. Nothing is saved." in read(one).words
