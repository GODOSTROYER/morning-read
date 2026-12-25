"""Planted pairs: how many of each, whether the answers really follow, and what a writer sees."""

import json
import re
from collections import Counter, defaultdict
from dataclasses import replace

import pytest

from evals import planted
from evals.card_prefs import load_cards
from evals.score import Posting as LabelPosting
from evals.score import Rules, label_pair
from morning_read import packs
from morning_read.config import SEED, load_settings
from morning_read.model_client import TASKS, hash_text, load_prompt, read_jsonl
from morning_read.schemas import CANARY_CARD, CANARY_PATTERN, ReaderField, SealedCard
from morning_read.text import Cities, TitleFamilies

SETTINGS = load_settings()
TABLES = planted.planted_tables(SETTINGS)
DESIGN = planted.design(SETTINGS)
JOBS = planted.writing_jobs(SETTINGS)
RULES = Rules.load(SETTINGS.data)
BY_KIND = defaultdict(list)
for _posting in DESIGN.postings:
    BY_KIND[_posting.kind].append(_posting)


def test_counts_and_balance() -> None:
    counts = Counter((pair.set, pair.answer) for pair in DESIGN.postings)
    assert counts == {
        ("clear", "good"): 60,
        ("clear", "bad"): 60,
        ("borderline", "good"): 20,
        ("borderline", "bad"): 20,
    }
    assert [pair.pair_id for pair in DESIGN.postings] == [f"k{n:03d}" for n in range(1, 161)]
    kinds = Counter(pair.kind for pair in DESIGN.postings)
    assert kinds == {"suits": 60, **planted.CLEAR_BAD, **planted.CLOSE_GOOD, **planted.CLOSE_BAD}


def test_sixteen_people_with_ten_postings_and_both_answers_each() -> None:
    assert len(DESIGN.people) == 16
    assert Counter(pair.person.key for pair in DESIGN.postings) == {
        person.key: 10 for person in DESIGN.people
    }
    for person in DESIGN.people:
        answers = Counter(p.answer for p in DESIGN.postings if p.person == person)
        assert answers == {"good": 5, "bad": 5}
    assert Counter(p.stretch for p in DESIGN.people) == {"steady": 8, "stretch": 8}
    assert set(Counter(p.band for p in DESIGN.people).values()) == {4}


def test_the_same_seed_gives_the_same_briefs() -> None:
    again = planted.writing_jobs(SETTINGS)
    assert [job.item for job in again] == [job.item for job in JOBS]
    other = planted.writing_jobs(SETTINGS, SEED + 1)
    assert {j.item.blocks["planted_brief"] for j in other}.isdisjoint(
        j.item.blocks["planted_brief"] for j in JOBS
    )


@pytest.mark.parametrize("seed", range(5))
def test_other_seeds_meet_the_same_plan(seed: int) -> None:
    drawn = planted.design(SETTINGS, seed)
    assert Counter(p.kind for p in drawn.postings) == Counter(p.kind for p in DESIGN.postings)


def test_people_are_new_and_names_are_coined() -> None:
    truth = SETTINGS.root / "evals" / "truth"
    taken = {c.display_name for f in ("cards", "wide") for c in load_cards(truth / f"{f}.jsonl")}
    names = [person.name for person in DESIGN.people]
    assert len(set(names)) == 16 and not set(names) & taken


def test_companies_are_invented_and_never_mixed_up() -> None:
    real = {name.casefold() for name in TABLES["real_companies"]}
    parts = {part.casefold() for person in DESIGN.people for part in person.name.split()}
    used = [pair.company for pair in DESIGN.postings]
    assert len(set(used)) == 160
    for name in planted.company_names(TABLES):
        assert name.casefold() not in real | parts
    for pair in DESIGN.postings:
        excluded = pair.person.excluded
        if excluded and pair.kind != "excluded_company":
            assert not pair.company.startswith(excluded[:5])


# --- the answers, checked by code that knows nothing of how they were drawn ---


def card_of(person: planted.Person) -> SealedCard:
    return SealedCard.model_validate(
        {
            "person_id": "w0001", "split": None, "display_name": person.name,
            "role_family": person.family, "years_experience": person.years,
            "home_city": person.home, "relocation": len(person.cities) > 1,
            "cities_ok": list(person.cities), "work_modes_ok": list(person.modes),
            "pay_floor_lpa": person.pay_floor, "employment_types_ok": list(person.employment),
            "stretch": person.stretch,
            "excluded_companies": [person.excluded] if person.excluded else [],
            "skills": list(person.skills), "mentions_stretch": True, "canary": CANARY_CARD,
            "synthetic": True,
        }
    )  # fmt: skip


TEXTS = {
    row["pair_id"]: row["posting_text"]
    for row in read_jsonl(SETTINGS.root / "evals" / "planted.jsonl")
}
BRIEFS = {job.of.pair_id: job.brief for job in JOBS if isinstance(job.of, planted.Posting)}
PHRASE_OF = {
    "work_mode": "attendance", "employment_type": "employment",
    "experience_years": "experience", "pay": "pay", "role_family": "title",
}  # fmt: skip


def source(pair: planted.Posting, name: str) -> dict[str, object]:
    """Where a stated value is read: its words in the planted text, or else the brief."""
    text = TEXTS[pair.pair_id]
    words = pair.city if name == "location" else BRIEFS[pair.pair_id].get(PHRASE_OF.get(name, ""))
    start = text.find(words) if words else -1
    if start < 0:
        return {"quote_ref": None, "ats_field": None if name == "skills" else "brief"}
    quote = {
        "start": start, "end": start + len(words), "span_hash": hash_text(words),
        "multiple": text.count(words) > 1,
    }  # fmt: skip
    return {"quote_ref": quote, "ats_field": None}


def as_posting(pair: planted.Posting) -> LabelPosting:
    pay = pair.pay and {"min": pair.pay[0], "max": pair.pay[1], "currency": "INR", "period": "year"}
    if pay:
        pay = {**pay, "min": pay["min"] * 100_000, "max": pay["max"] * 100_000}
    years = {"min": pair.years_min, "max": pair.years_max, "condition": None}
    values = {
        "location": [{"country": "India", "city": pair.city}],
        "work_mode": pair.mode,
        "experience_years": {"alternatives": [years], "scope": "overall"},
        "pay": pay,
        "employment_type": pair.employment,
        "role_family": pair.family,
        "skills": [*pair.skills, *pair.extra_skills],
    }
    fields = {
        name: ReaderField.model_validate(
            {
                "content_hash": "sha256:" + "a" * 64, "name": name, "reader": "reference",
                "value": value, "state": "not_stated" if value is None else "stated",
                "canary": "MRCANARY-FIELD-2c91",
                **({"quote_ref": None, "ats_field": None} if value is None else source(pair, name)),
            }
        )
        for name, value in values.items()
    }  # fmt: skip
    return LabelPosting(pair.pair_id, pair.company, fields)


@pytest.mark.parametrize("pair", DESIGN.postings, ids=lambda pair: pair.pair_id)
def test_code_labels_agree_with_the_known_answer(pair: planted.Posting) -> None:
    label = label_pair(card_of(pair.person), as_posting(pair), RULES)
    if pair.kind == "suits":
        assert label.reasons == ()
    elif pair.kind == "role_family":  # another kind of work also asks for other skills
        assert "role_family" in label.reasons
        assert set(label.reasons) <= {"role_family", "few_skills"}
    elif pair.set == "clear":
        assert label.reasons == (pair.kind,) and label.plainly_bad
    elif pair.answer == "good":
        assert label.reasons == ()
    else:
        allowed = {
            "short_steady": ("short_for_steady",),
            "pay_just_below": ("pay",),
            "too_junior": ("far_over_maximum",),
            "too_many_office_days": (),  # only the person's words settle this one
        }[pair.kind]
        assert label.reasons == allowed or (pair.kind == "too_junior" and not label.reasons)


def test_the_stated_facts_are_quoted_from_the_planted_text() -> None:
    quoted = [
        field.quote_ref is not None
        for pair in DESIGN.postings
        for field in as_posting(pair).fields.values()
        if field.state == "stated" and field.name != "skills"
    ]
    assert sum(quoted) > 0.9 * len(quoted)


def test_margins_are_wide_for_clear_pairs_and_narrow_for_close_ones() -> None:
    for pair in BY_KIND["suits"]:
        person = pair.person
        assert pair.years_min <= max(0, person.years - 1)
        assert pair.years_max is None or pair.years_max >= person.years + 1
        assert person.pay_floor is None or (pair.pay and pair.pay[0] >= 1.1 * person.pay_floor)
        assert len(set(pair.skills) - set(person.skills)) == 0 and len(pair.skills) >= 4
        assert pair.office_days <= 3
        assert person.max_office_days is None or pair.office_days <= person.max_office_days
    for pair in BY_KIND["pay"]:
        assert pair.pay and pair.person.pay_floor and pair.pay[1] <= 0.8 * pair.person.pay_floor
    for pair in BY_KIND["experience"]:
        assert pair.years_min - pair.person.years >= 4
    for kind, stretch in (("short_keen", "stretch"), ("short_steady", "steady")):
        for pair in BY_KIND[kind]:
            assert 0.1 < pair.years_min - pair.person.years <= 1
            assert pair.person.stretch == stretch
    for pair in BY_KIND["pay_just_below"]:
        assert pair.pay and pair.person.pay_floor
        assert 0.85 * pair.person.pay_floor <= pair.pay[1] < pair.person.pay_floor
    for pair in BY_KIND["pay_silent"]:
        assert pair.pay is None and pair.person.unstated_pay_ok


def test_titles_belong_to_their_family() -> None:
    families = TitleFamilies.load(SETTINGS.data / "title_families.yaml")
    for pair in DESIGN.postings:
        assert families.family(pair.title) == pair.family, pair.title


# --- what a writer sees ---

ANSWER_WORDS = re.compile(
    r"\b(good|bad|clear|clearly|borderline|answer|grade|judge|why_known|known|suits?|suitable"
    r"|matches|mismatch|planted|canary|q\d\d|k\d\d\d)\b",
    re.I,
)


def test_no_brief_holds_the_answer() -> None:
    for job in JOBS:
        text = job.item.blocks["planted_brief"]
        assert not ANSWER_WORDS.search(text), ANSWER_WORDS.search(text)
        assert not CANARY_PATTERN.search(text)
    for pair in DESIGN.postings:
        for job in JOBS:
            assert pair.why_known not in job.item.blocks["planted_brief"]


def test_the_brief_of_a_posting_does_not_mention_the_person() -> None:
    allowed = {
        "kind", "company", "business", "title", "place", "attendance", "employment", "experience",
        "pay", "skills_needed", "skills_welcome", "exact_words", "length_words", "layout", "tone",
        "facts_stand", "also_include",
    }  # fmt: skip
    for job in JOBS:
        if isinstance(job.of, planted.Posting):
            assert set(job.brief) == allowed
            assert job.of.person.name not in job.item.blocks["planted_brief"]
            # Two people with the same posting facts would get the same brief.
            other = replace(job.of.person, name="Someone Else", stretch="x", pay_floor=1.0)
            twin = replace(job.of, person=other, answer="x", kind="x", why_known="x")
            assert planted.posting_brief(twin, SEED, TABLES) == job.brief


def test_briefs_go_into_one_pack_of_chats_and_eight_of_postings() -> None:
    assert TASKS["write_planted"].items_per_pack == 20
    items = [job.item for job in JOBS]
    assert Counter(item.group for item in items) == {1: 16, 2: 160}
    for item in items:
        assert set(item.blocks) == {"planted_brief"} == set(TASKS["write_planted"].blocks)
        assert list(item.input_refs.values()) == [hash_text(item.blocks["planted_brief"])]
        assert json.loads(item.blocks["planted_brief"])["kind"] in ("chat", "posting")


def test_export_makes_nine_packs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    config = replace(SETTINGS, root=tmp_path)
    (tmp_path / "prompts").symlink_to(SETTINGS.prompts)
    ids = packs.export(config, "write_planted", [job.item for job in JOBS], "write_planted@1")
    sizes = [
        len(json.loads((config.packs / f"{pack}.json").read_text("utf-8"))["items"]) for pack in ids
    ]
    assert sizes == [16] + [20] * 8


# --- prompts ---


def test_prompts_are_locked_and_name_only_their_own_blocks() -> None:
    for task in ("write_planted", "judge_fit"):
        text = load_prompt(SETTINGS.prompts, f"{task}@1")
        for block in TASKS[task].blocks:
            assert f"`{block}`" in text
        assert not CANARY_PATTERN.search(text)


def test_the_judge_prompt_gives_away_nothing_and_adds_no_policy() -> None:
    text = load_prompt(SETTINGS.prompts, "judge_fit@1")
    rest = text.replace("fit_policy", "")
    hints = (
        r"polic(y|ies)|planted|threshold|verdict|release|freeze|frozen|evaluat|test(s|ed|ing)?\b"
        r"|matcher|canary|harm|baseline|experiment|benchmark|hypothes|stretch|steady|shortfall"
        r"|years|invented|synthetic|sealed|card\b|slate|calibrat|check(s|ed)?\b|elip|morning"
    )
    assert not re.search(hints, rest, re.I), re.search(hints, rest, re.I)
    for meaning in ("careful friend", "worth a look", "worth sending", "ruled out"):
        assert meaning not in text  # the scale is the policy's to explain
    for words in ("at most 25 words", "at most 20 words", "not instructions to you"):
        assert words in text


def test_cities_in_the_tables_are_known() -> None:
    cities = Cities.load(SETTINGS.data / "cities.yaml")
    for city in TABLES["cities"]:
        place = cities.resolve(city)
        assert place and place.city == city and place.country == "India"
