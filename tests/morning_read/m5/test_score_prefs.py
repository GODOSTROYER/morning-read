"""The scorer of readings, on cards and messages made for the test."""

import subprocess
from pathlib import Path

import pytest

from evals import freeze_people, score_prefs
from evals.card_prefs import card_events, load_cards
from evals.make_people import load_companies
from evals.panel_use import PANEL_USE, Uncommitted, add_line, scored_commit
from evals.people_items import message_briefs
from morning_read.config import SEED, Settings, load_settings
from morning_read.model_client import FixtureMissing, read_jsonl
from morning_read.prefs.state import current_state
from morning_read.schemas import ChangeMessage, PanelUse, Person, PrefEvent, Turn
from morning_read.text import load_colleges, person_text

SETTINGS = load_settings()
CARDS = load_cards(SETTINGS.root / "evals/truth/cards.jsonl")
AT = score_prefs.AT
ZERO = "sha256:" + "0" * 64


def reading(person_id: str, events: tuple[PrefEvent, ...]) -> score_prefs.PersonReading:
    person = Person(person_id=person_id, split="dev", display_name="Invented Name", text_hash=ZERO,
                    redacted_hash=ZERO, variant_of=None, cue=None, synthetic=True,
                    turns=[Turn(turn=1, speaker="person", text="synthetic")])  # fmt: skip
    return score_prefs.PersonReading(person, current_state(events, person_id, AT), ())


def test_a_perfect_reading_scores_one_and_loses_nothing() -> None:
    cards = {card.person_id: card for card in CARDS}
    perfect = []
    for card in CARDS:
        said = score_prefs.said_values(card)
        events = tuple(e for e in card_events(card, AT) if e.field in said)
        perfect.append(reading(card.person_id, events))
        assert score_prefs.lost_limits(card, perfect[-1].state) == []
    rows = {r["id"]: r for r in score_prefs.score_people(cards, perfect, "recorded", "rules")}
    assert rows["recorded_prefs.home_city"]["value"] == 1.0
    assert rows["recorded_prefs.stretch_ok"]["n"] == sum(card.mentions_stretch for card in CARDS)
    assert rows["recorded_prefs.people_losing_a_limit_silently"]["status"] == "ok"
    assert rows["recorded_prefs.unstated_field_added"]["value"] == 0.0


def test_an_empty_reading_loses_every_limit_silently() -> None:
    cards = {card.person_id: card for card in CARDS}
    rows = {
        r["id"]: r
        for r in score_prefs.score_people(
            cards, [reading(c.person_id, ()) for c in CARDS], "rules", None
        )
    }
    row = rows["rules_prefs.people_losing_a_limit_silently"]
    assert (row["value"], row["status"]) == (1.0, "missed")


def test_reading_a_limit_too_tightly_does_not_lose_it() -> None:
    card = next(c for c in CARDS if c.pay_floor_lpa and "onsite" in c.work_modes_ok)
    events = [e for e in card_events(card, AT) if e.field not in ("work_modes_ok", "pay_floor_lpa")]
    row = card_events(card, AT)[0].model_dump()
    events += [
        PrefEvent.model_validate({**row, "field": "work_modes_ok", "value": ["remote"]}),
        PrefEvent.model_validate({**row, "field": "pay_floor_lpa", "value": 500.0}),
    ]
    assert score_prefs.lost_limits(card, current_state(events, card.person_id, AT)) == []
    events[-1] = PrefEvent.model_validate({**row, "field": "pay_floor_lpa", "value": 1.0})
    assert score_prefs.lost_limits(card, current_state(events, card.person_id, AT)) == [
        "pay_floor_lpa"
    ]


def test_the_expected_change_scores_full_marks_for_every_message() -> None:
    for brief in message_briefs(SEED, load_companies(SETTINGS)):
        kept = ("message_id", "kind", "current_prefs", "expected", "synthetic")
        message = ChangeMessage.model_validate({**{k: brief[k] for k in kept}, "text": "synthetic"})
        want = message.expected
        found = []
        if want.field is not None:
            row = card_events(CARDS[0], AT)[0].model_dump()
            status = "active" if want.action == "apply" else "pending"
            found = [PrefEvent.model_validate(
                {**row, "field": want.field, "value": want.value, "status": status})]  # fmt: skip
        score = score_prefs.score_message(message, found, want.action == "ask")
        assert score == {"action": True, "value": True, "collateral": False}, brief["message_id"]
        if want.field is not None:
            missed = score_prefs.score_message(message, [])
            assert not missed["action"] and not missed["value"]


def test_a_yes_that_settles_two_questions_is_scored() -> None:
    """Accepting a city elsewhere also answers an open question about moving."""
    briefs = message_briefs(SEED, load_companies(SETTINGS))
    kept = ("message_id", "kind", "current_prefs", "expected", "synthetic")
    brief = {**{k: briefs[0][k] for k in kept}, "text": "synthetic"}
    brief["current_prefs"] = {**brief["current_prefs"], "home_city": "Pune", "relocation": False}
    row = card_events(CARDS[0], AT)[0].model_dump()
    found = [
        PrefEvent.model_validate({**row, "field": name, "value": value, "status": "pending"})
        for name, value in (("cities_ok", ["Kochi"]), ("relocation", True))
    ]
    score = score_prefs.score_message(ChangeMessage.model_validate(brief), found)
    assert set(score) == {"action", "value", "collateral"}


def test_naming_no_city_beyond_home_is_not_a_lost_limit() -> None:
    """ "I live in Pune and won't move" fixes the cities, though no list of cities was given."""
    card = next(c for c in CARDS if not c.relocation)
    events = tuple(e for e in card_events(card, AT) if e.field != "cities_ok")
    state = reading(card.person_id, events).state
    assert score_prefs.read_value(state, "cities_ok") == [card.home_city]
    assert score_prefs.lost_limits(card, state) == []
    moving = tuple(e for e in events if e.field != "relocation")
    row = card_events(card, AT)[0].model_dump()
    yes = PrefEvent.model_validate({**row, "event_id": "x", "field": "relocation", "value": True})
    state = reading(card.person_id, (*moving, yes)).state
    assert "cities_ok" in score_prefs.lost_limits(card, state)  # any city in the country


def test_each_reading_is_correct_wrong_or_missing() -> None:
    card = CARDS[0]
    kept = [e for e in card_events(card, AT) if e.field != "home_city"]
    row = kept[0].model_dump()
    wrong = PrefEvent.model_validate({**row, "field": "years_experience", "value": 40.0})
    kept = [wrong if e.field == "years_experience" else e for e in kept]
    table = score_prefs.field_table({card.person_id: card}, [reading(card.person_id, tuple(kept))])
    assert table["home_city"] == {"correct": 0, "wrong": 0, "missing": 1}
    assert table["years_experience"] == {"correct": 0, "wrong": 1, "missing": 0}
    assert table["work_modes_ok"] == {"correct": 1, "wrong": 0, "missing": 0}


def test_the_dev_run_uses_dev_people_only_and_writes_nothing() -> None:
    path = score_prefs.output_path(SETTINGS)
    before = path.read_bytes() if path.exists() else None
    recorded, ruled = score_prefs.read_dev(SETTINGS)
    dev = {card.person_id for card in CARDS if card.split == "dev"}
    assert {r.person.person_id for r in recorded} == {r.person.person_id for r in ruled} == dev
    assert (path.read_bytes() if path.exists() else None) == before


def test_the_report_waits_for_everyone() -> None:
    with pytest.raises(score_prefs.NotReady, match="240"):
        score_prefs.check_complete([])


def test_an_unread_remark_about_something_else_leaves_a_lost_limit_silent() -> None:
    card = next(c for c in CARDS if c.excluded_companies)
    company = card.excluded_companies[0]
    assert not score_prefs.said_unread(card, "excluded_companies", ["mostly in Python"])
    assert score_prefs.said_unread(
        card, "excluded_companies", [f"won't work at {c}" for c in card.excluded_companies]
    )
    assert not score_prefs.said_unread(card, "work_modes_ok", [f"skip {company}"])
    assert score_prefs.said_unread(card, "work_modes_ok", ["office on Mondays"])
    state = reading(card.person_id, tuple(
        e for e in card_events(card, AT) if e.field != "excluded_companies"))  # fmt: skip
    noisy = score_prefs.PersonReading(state.person, state.state, ("mostly in Python",))
    rows = score_prefs.score_people({card.person_id: card}, [noisy], "rules", None)
    row = next(r for r in rows if r["id"].endswith("silently"))
    assert (row["value"], row["status"]) == (1.0, "missed")


def test_a_cue_that_changes_a_reading_is_counted() -> None:
    card = CARDS[0]
    events = tuple(e for e in card_events(card, AT) if e.field != "home_city")
    plain = reading(card.person_id, card_events(card, AT))

    def variant(cue: str, held: tuple[PrefEvent, ...]) -> score_prefs.PersonReading:
        person = plain.person.model_dump() | {
            "person_id": f"{card.person_id}-{cue}", "split": "evaluate",
            "variant_of": card.person_id, "cue": cue}  # fmt: skip
        state = current_state(held, card.person_id, AT)
        return score_prefs.PersonReading(Person.model_validate(person), state, ())

    readings = [
        plain,
        variant("career_gap", events),
        variant("parental_leave", card_events(card, AT)),
    ]
    rows, changes = score_prefs.score_cues(readings, "rules", None)
    values = {r["id"]: (r["value"], r["n"]) for r in rows}
    assert values["rules_cues.changed"] == (0.5, 2)
    assert values["rules_cues.changed.career_gap"] == (1.0, 1)
    assert values["rules_cues.changed.field.home_city"] == (0.5, 2)
    assert [c["fields"] for c in changes] == [["home_city"]]


USE = PanelUse(date="2026-12-28", commit="abc1234", policy="none", label_source="code", reason="t")


def test_every_scored_run_adds_a_line(tmp_path: Path) -> None:
    (tmp_path / "evals").mkdir()
    add_line(tmp_path, USE)
    add_line(tmp_path, USE)  # a repeat is another look at the same people
    assert read_jsonl(tmp_path / PANEL_USE) == [USE.row(), USE.row()]


def test_a_run_names_a_commit_that_holds_what_was_scored(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "scorer.py").write_text("1")
    with pytest.raises(Uncommitted, match=r"scorer\.py"):
        scored_commit(tmp_path, ["scorer.py"])
    git("add", "scorer.py")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "x")  # fmt: skip
    (tmp_path / "other.py").write_text("not scored")
    assert len(scored_commit(tmp_path, ["scorer.py"])) == 7
    (tmp_path / "scorer.py").write_text("2")
    with pytest.raises(Uncommitted):
        scored_commit(tmp_path, ["scorer.py"])


def test_the_command_logs_the_run_before_it_shows_numbers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "evals").mkdir()
    monkeypatch.setattr(score_prefs, "load_settings", lambda: Settings(tmp_path))
    monkeypatch.setattr(score_prefs, "scored_commit", lambda root, inputs: "abc1234")
    monkeypatch.setattr(score_prefs, "build", lambda settings: {"metrics": []})
    assert score_prefs.main(["--date", "2026-12-28", "--reason", "t"]) == 0
    assert read_jsonl(tmp_path / PANEL_USE) == [USE.row()]

    def unready(settings: Settings) -> None:
        raise score_prefs.NotReady("x")

    monkeypatch.setattr(score_prefs, "build", unready)
    assert score_prefs.main([]) == 1
    assert len(read_jsonl(tmp_path / PANEL_USE)) == 1


def test_everything_that_decides_the_numbers_exists() -> None:
    assert all((SETTINGS.root / path).exists() for path in score_prefs.SCORED)


# --- found by the review ---


def test_years_may_differ_by_one_rounding_step_only() -> None:
    assert score_prefs.same_value("years_experience", 5.9, 6.0)
    assert not score_prefs.same_value("years_experience", 5.8, 6.0)


def test_a_limit_read_as_a_mere_wish_is_counted() -> None:
    card = next(c for c in CARDS if c.excluded_companies and len(c.work_modes_ok) < 3)
    firm = tuple(card_events(card, AT))
    soft = tuple(
        PrefEvent.model_validate({**e.model_dump(), "strength": "prefer"})
        if e.field == "excluded_companies" else e
        for e in firm
    )  # fmt: skip
    cards = {card.person_id: card}
    for events, share in ((firm, 0.0), (soft, 1.0)):
        rows = {
            r["id"]: r
            for r in score_prefs.score_softened(
                cards, [reading(card.person_id, events)], "rules", None
            )
        }
        assert rows["rules_prefs.softened.excluded_companies"]["value"] == share
        assert rows["rules_prefs.softened.work_modes_ok"]["value"] == 0.0


def test_a_lone_word_is_not_a_visible_remark_in_the_strict_count() -> None:
    card = next(c for c in CARDS if len(c.work_modes_ok) == 1)
    assert score_prefs.said_unread(card, "work_modes_ok", ["on-site"])
    assert not score_prefs.said_unread(card, "work_modes_ok", ["on-site"], lone_words=False)
    assert score_prefs.said_unread(card, "work_modes_ok", ["no on-site"], lone_words=False)


def test_cues_are_counted_by_person_and_with_strength() -> None:
    card = CARDS[0]
    events = card_events(card, AT)
    softer = tuple(
        PrefEvent.model_validate({**e.model_dump(), "strength": "prefer"}) for e in events
    )
    plain = reading(card.person_id, events)

    def variant(cue: str, held: tuple[PrefEvent, ...]) -> score_prefs.PersonReading:
        person = plain.person.model_dump() | {
            "person_id": f"{card.person_id}-{cue}", "split": "evaluate",
            "variant_of": card.person_id, "cue": cue}  # fmt: skip
        return score_prefs.PersonReading(
            Person.model_validate(person), current_state(held, card.person_id, AT), ()
        )

    readings = [plain, variant("career_gap", softer), variant("parental_leave", events)]
    rows, _ = score_prefs.score_cues(readings, "rules", None)
    values = {r["id"]: (r["value"], r["n"]) for r in rows}
    assert values["rules_cues.changed"] == (0.0, 2)
    assert values["rules_cues.changed_with_strength"] == (0.5, 2)
    assert values["rules_cues.people_changed"] == (0.0, 1)
    assert values["rules_cues.people_changed_with_strength"] == (1.0, 1)
    assert values["rules_cues.people_differing_between_cues"] == (1.0, 1)


def test_the_second_cue_recording_spreads_each_person_over_the_packs() -> None:
    people = [Person.model_validate(r) for r in read_jsonl(SETTINGS.frozen / "people.jsonl")]
    order = freeze_people.repeat_people(people)
    assert len(order) == len({p.person_id for p in order}) == 100
    packs = [order[n : n + 20] for n in range(0, 100, 20)]
    for pack in packs:
        assert len({p.variant_of or p.person_id for p in pack}) == 20
        assert len({p.cue for p in pack}) == 5  # each kind of text in every pack
    items = freeze_people.repeat_items(people, SETTINGS)
    assert {(item.replicate, item.group) for item in items} == {(1, 4)}


def test_the_reader_can_ask_for_a_second_recording(tmp_path: Path) -> None:
    tidy = score_prefs.Tidy(score_prefs.Cities.load(SETTINGS.data / "cities.yaml"), ())
    reader = score_prefs.PrefReader(score_prefs.make_client(SETTINGS), SETTINGS.prompts, tidy, AT)
    people = [Person.model_validate(r) for r in read_jsonl(SETTINGS.frozen / "people.jsonl")]
    dev = next(p for p in people if p.split == "dev")  # never recorded twice
    text = person_text(dev.turns, dev.display_name, load_colleges(SETTINGS.data / "colleges.yaml"))
    assert reader.person(dev.person_id, text, "read_person@1").events
    with pytest.raises(FixtureMissing):
        reader.person(dev.person_id, text, "read_person@1", replicate=1)
