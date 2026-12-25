"""The scorer of readings, on cards and messages made for the test."""

from evals import score_prefs
from evals.card_prefs import card_events, load_cards
from evals.make_people import load_companies
from evals.people_items import message_briefs
from morning_read.config import SEED, load_settings
from morning_read.prefs.state import current_state
from morning_read.schemas import ChangeMessage, Person, PrefEvent, Turn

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
