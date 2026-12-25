"""Code labels (EVAL_PLAN 2.1 and the check rulebook), one pair at a time and in bulk."""

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from evals import reference_checks as rc
from evals import score
from evals.card_prefs import card_state, load_cards
from morning_read.config import load_settings
from morning_read.schemas import CANARY_CARD, CANARY_FIELD, ReaderField, SealedCard

from .test_reference_checks import (
    AT,
    CITIES,
    LAKH,
    POSTINGS,
    ZERO,
    merged,
    opening,
    place,
    quote_of,
    rupees,
    years,
)

ROOT = load_settings().root
RULES = score.Rules.load(ROOT / "data")
OUTSIDE = [f"invented skill {letter}" for letter in "abcdefgh"]
SKILLS = ["python", "sql", "go", "docker", "kafka", "linux", "git", "redis", "java", "react"]


def card(**changes: Any) -> SealedCard:
    return SealedCard.model_validate(
        {"person_id": "p0001", "split": "dev", "display_name": "Invented Name",
         "role_family": "software", "years_experience": 5.0, "home_city": "Pune",
         "relocation": False, "cities_ok": ["Pune"], "work_modes_ok": ["hybrid", "remote"],
         "pay_floor_lpa": 28.0, "employment_types_ok": ["full_time"], "stretch": "steady",
         "excluded_companies": ["Paytm"], "skills": ["python", "sql", "machine learning"],
         "mentions_stretch": True, "canary": CANARY_CARD, "synthetic": True, **changes}
    )  # fmt: skip


def reference(name: str, value: Any, state: str = "stated", reader: str = "reference") -> Any:
    return ReaderField.model_validate(
        {"content_hash": ZERO, "name": name, "reader": reader, "value": value, "state": state,
         "quote_ref": quote_of(name, state), "ats_field": None, "canary": CANARY_FIELD}
    )  # fmt: skip


def posting(company: str | None = "Acme", number: int = 1, **values: Any) -> score.Posting:
    fields = {name: reference(name, value) for name, value in values.items()}
    return score.Posting(f"invented:acme:{number}", company, fields)


def label(who: SealedCard, job: score.Posting) -> score.CodeLabel:
    return score.label_pair(who, job, RULES)


# --------------------------------------------------------------------------------------
# Each rule
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        ({"location": [place("India", "Chennai")]}, "location"),
        ({"work_mode": "onsite"}, "work_mode"),
        ({"pay": rupees(10 * LAKH, 27 * LAKH)}, "pay"),
        ({"employment_type": "contract"}, "employment_type"),
        ({"role_family": "other"}, "role_family"),
        ({"company": "PAYTM"}, "excluded_company"),
        ({"experience_years": years((6.1, None))}, "experience"),
    ],
)
def test_a_contradiction_is_plainly_bad(values: dict[str, Any], reason: str) -> None:
    assert label(card(), posting(**values)) == score.CodeLabel(True, True, (reason,))


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"location": [place("India", "Chennai")], "work_mode": "remote"},
        {"location": [place("India", None)]},
        {"pay": rupees(10 * LAKH, 30 * LAKH)},
        {"pay": {"min": 1, "max": 2, "currency": "USD", "period": "year"}},
        {"location": [place("India", "Nowhereville")]},
        {"location": [place(None, "India")]},  # amendment 14: the country alone
        {"pay": rupees(10 * LAKH, None)},  # amendment 3: an open top contradicts nothing
        {"company": None},
        {"experience_years": years((5, None))},
        {"experience_years": years((None, 2))},  # exactly 3 over
    ],
)
def test_a_good_pair(values: dict[str, Any]) -> None:
    assert label(card(), posting(**values)) == score.CodeLabel(False, False, ())


@pytest.mark.parametrize(
    ("has", "wanted", "steady", "stretch"),
    [
        (5.0, years((5, None)), (), ()),
        (4.9, years((5, None)), ("short_for_steady",), ()),
        (4.0, years((5, None)), ("short_for_steady",), ()),  # exactly 1.0
        (2.3, years((3.3, None)), ("short_for_steady",), ()),  # exactly 1.0 in decimals
        (3.9, years((5, None)), ("experience",), ("experience",)),
        # The kindest alternative counts, with or without a condition.
        (5.0, years((8, None), (5, None, "with a Master's")), (), ()),
        (4.0, years((8, None), (5, None, "with a Master's")), ("short_for_steady",), ()),
        (2.0, years((8, None), (5, None, "with a Master's")), ("experience",), ("experience",)),
        # Too senior, by more than 3 years of the closest stated maximum.
        (9.0, years((4, 6)), (), ()),
        (9.1, years((4, 6)), ("far_over_maximum",), ("far_over_maximum",)),
        (9.1, years((4, 6), (5, 8)), (), ()),
        (9.1, years((4, 6), (5, None)), (), ()),
        # A smaller shortfall comes before a smaller excess.
        (9.0, years((1, 2), (9.5, None)), ("far_over_maximum",), ("far_over_maximum",)),
        # Amendment 4: a minimum for one skill is not the job's minimum.
        (0.0, years((8, None), scope="skill"), (), ()),
        (20.0, years((1, 2), scope="skill"), (), ()),
    ],
)
def test_experience(
    has: float, wanted: Any, steady: tuple[str, ...], stretch: tuple[str, ...]
) -> None:
    job = posting(experience_years=wanted)
    for appetite, expected in (("steady", steady), ("stretch", stretch)):
        found = label(card(years_experience=has, stretch=appetite), job)
        assert found.reasons == expected
        assert (found.plainly_bad, found.bad) == ("experience" in expected, bool(expected))


@pytest.mark.parametrize(
    ("wanted", "has", "bad"),
    [
        (SKILLS, SKILLS[:3], False),  # exactly 30%
        (SKILLS, SKILLS[:2], True),
        (SKILLS[:3], ["excel"], True),
        (SKILLS[:3], [SKILLS[0]], False),
        (SKILLS[:2], ["excel"], False),  # fewer than 3 listed
        (["postgres", "k8s", "reactjs"], ["postgresql"], False),
        (["postgresql", "k8s", "reactjs"], ["postgres"], False),
        (["react", "reactjs", "react.js"], ["excel"], False),  # one skill, three spellings
        # Amendment 11: only names in the table that cards are drawn from count.
        ([*OUTSIDE, "sql", "go"], ["excel"], False),  # 2 of 10 count: too few to say
        ([*OUTSIDE[:6], *SKILLS[:4]], SKILLS[:2], False),  # 2 of 4, though only 2 of 10 names
        ([*OUTSIDE[:6], *SKILLS[:4]], SKILLS[4:6], True),  # none of 4
        ([*OUTSIDE[:6], "postgres", "k8s", "reactjs"], ["postgresql"], False),  # 1 of 3
        (["postgres", "k8s", "rust"], ["excel"], False),  # 2 count once the aliases are resolved
    ],
)
def test_skills(wanted: list[str], has: list[str], bad: bool) -> None:
    found = label(card(skills=has), posting(skills=wanted))
    assert found == score.CodeLabel(False, bad, ("few_skills",) if bad else ())


def test_the_skills_rule_as_written_counts_every_name() -> None:
    job = posting(skills=[*OUTSIDE[:6], *SKILLS[:4]])
    who = card(skills=SKILLS[:2])
    assert label(who, job).reasons == ()
    assert score.label_pair(who, job, RULES.as_written()).reasons == ("few_skills",)


def test_rules_can_be_built_without_files() -> None:
    table = {"any_case": {"weaving": ["loom work"]}}
    rules = score.Rules.build(CITIES, table, ["Loom Work", "dyeing", "spinning"])
    assert rules.counted == {"weaving", "dyeing", "spinning"}
    job = posting(skills=["weaving", "dyeing", "spinning", "sql"])
    assert score.label_pair(card(skills=["sql"]), job, rules).reasons == ("few_skills",)
    assert score.label_pair(card(skills=["loom work"]), job, rules).reasons == ()


def test_no_skill_on_any_card_is_left_out_of_the_count() -> None:
    assert len(score.card_skill_names(score.TABLES)) == 117
    assert RULES.counted
    for name in ("cards", "wide"):
        for one in load_cards(ROOT / f"evals/truth/{name}.jsonl"):
            assert RULES.skill_set(one.skills) <= RULES.counted, one.person_id


def test_a_card_is_read_through_the_same_places_as_a_conversation() -> None:
    chennai, mumbai = (posting(location=[place("India", c)]) for c in ("Chennai", "Mumbai"))
    stays = card(relocation=False, cities_ok=["Pune", "Mumbai"])
    assert label(stays, mumbai).reasons == ("location",)
    moves = card(relocation=True, cities_ok=["Pune"])
    assert not label(moves, chennai).bad
    assert label(moves, posting(location=[place("Germany", "Berlin")])).reasons == ("location",)
    named = card(relocation=True, cities_ok=["Pune", "Mumbai"])
    assert not label(named, mumbai).bad
    assert label(named, chennai).reasons == ("location",)
    for one in (stays, moves, named):
        assert score.card_limits(one, CITIES) == rc.state_limits(card_state(one, AT), CITIES)


def test_a_card_city_outside_the_table_matches_itself() -> None:
    who = card(home_city="Smallville", cities_ok=["Smallville"])
    assert not label(who, posting(location=[place(None, "smallville")])).bad
    assert label(who, posting(location=[place("India", "Pune")])).reasons == ("location",)


def test_a_card_whose_home_is_not_in_the_table() -> None:
    pune = posting(location=[place("India", "Pune")])
    for home in ("Whitefield", "India"):  # amendments 13 and 1
        assert not label(card(home_city=home, cities_ok=[], relocation=True), pune).bad
        stays = card(home_city=home, cities_ok=[], relocation=False)
        assert label(stays, pune).reasons == ("location",)


def test_all_reasons_are_listed_in_a_fixed_order() -> None:
    job = posting("Paytm", work_mode="onsite", skills=SKILLS[2:6], experience_years=years((6, None)))  # fmt: skip
    assert label(card(), job) == score.CodeLabel(
        True, True, ("work_mode", "excluded_company", "short_for_steady", "few_skills")
    )


def test_only_reference_fields_are_accepted() -> None:
    fields = {"pay": reference("pay", None, "not_stated", reader="model")}
    with pytest.raises(ValueError, match="reference"):
        score.Posting("invented:acme:1", "Acme", fields)


def test_postings_are_built_from_rows_of_every_reader() -> None:
    rows = [reference("work_mode", "onsite"), reference("work_mode", "remote", reader="model")]
    (job,) = score.postings([opening(1)], rows)
    assert (job.opening_id, job.company) == ("invented:acme:1", "Acme")
    assert {name: field.value for name, field in job.fields.items()} == {"work_mode": "onsite"}
    with pytest.raises(ValueError, match="no reference fields"):
        score.postings([opening(1)], rows[1:])
    with pytest.raises(ValueError, match="twice"):
        score.postings([opening(1)], [rows[0], rows[0]])


# --------------------------------------------------------------------------------------
# Properties
# --------------------------------------------------------------------------------------

CARDS = st.builds(
    card,
    years_experience=st.integers(0, 200).map(lambda n: n / 10),
    home_city=st.sampled_from(["Pune", "Bengaluru"]),
    relocation=st.booleans(),
    cities_ok=st.lists(st.sampled_from(["Pune", "Mumbai", "Chennai"]), max_size=2),
    work_modes_ok=st.lists(st.sampled_from(["onsite", "hybrid", "remote"]), min_size=1),
    pay_floor_lpa=st.none() | st.integers(1, 60).map(float),
    employment_types_ok=st.lists(st.sampled_from(["full_time", "contract"]), min_size=1),
    role_family=st.sampled_from(["software", "gtm"]),
    excluded_companies=st.lists(st.sampled_from(["Acme", "Paytm"]), max_size=2),
    stretch=st.sampled_from(["stretch", "steady"]),
    skills=st.lists(st.sampled_from(SKILLS), min_size=1, max_size=5),
)
LISTED = st.none() | st.lists(st.sampled_from([*SKILLS, "k8s", "golang"]), min_size=1, max_size=12)
JOBS = st.builds(
    lambda values, skills, company: posting(
        company, **values, **({"skills": skills} if skills else {})
    ),
    POSTINGS,
    LISTED,
    st.sampled_from(["Acme", "Other", None]),
)
FROM_FIELD = {
    "location": {"location"},
    "work_mode": {"work_mode"},
    "experience_years": {"experience", "short_for_steady", "far_over_maximum"},
    "pay": {"pay"},
    "employment_type": {"employment_type"},
    "role_family": {"role_family"},
    "skills": {"few_skills"},
}


@given(CARDS, JOBS)
def test_plainly_bad_implies_bad(who: SealedCard, job: score.Posting) -> None:
    found = label(who, job)
    assert found.bad == bool(found.reasons)
    assert found.plainly_bad == bool(set(found.reasons) & set(score.PLAIN_REASONS))
    assert found.bad or not found.plainly_bad


@given(CARDS, JOBS, st.sampled_from(["not_stated", "ambiguous"]))
def test_a_field_that_is_not_stated_never_makes_a_pair_bad(
    who: SealedCard, job: score.Posting, state: str
) -> None:
    for name, reasons in FROM_FIELD.items():
        value = job.fields[name].value if state == "ambiguous" and name in job.fields else None
        fields = {**job.fields, name: reference(name, value, state)}
        found = label(who, score.Posting(job.opening_id, job.company, fields))
        assert not reasons & set(found.reasons)
    silent = {name: reference(name, None, "not_stated") for name in FROM_FIELD}
    found = label(who, score.Posting(job.opening_id, "Other", silent))
    assert found == score.CodeLabel(False, False, ())


@given(CARDS, JOBS)
def test_the_reference_checker_agrees_when_it_reads_the_same_fields(
    who: SealedCard, job: score.Posting
) -> None:
    same = {name: merged(name, field.row()["value"]) for name, field in job.fields.items()}
    checks = rc.check_posting(card_state(who, AT), job.company, same, CITIES)
    reasons = set(label(who, job).reasons)
    for check in rc.CHECKS:
        if check != "experience":
            assert (check in reasons) == (checks.results[check] == "fail"), check
    # Conditions are ignored by the label and cannot be checked by the checker, so on
    # experience a plain contradiction and a fail also coincide.
    assert ("experience" in reasons) == (checks.results["experience"] == "fail")


# --------------------------------------------------------------------------------------
# How often the skills rule fires, for the dev people
# --------------------------------------------------------------------------------------


def test_dev_rates_count_both_readings() -> None:
    people = [card(person_id="p0001", skills=SKILLS[:2]), card(person_id="p0002", skills=["excel"])]
    jobs = [
        posting(role_family="software", skills=[*OUTSIDE[:6], *SKILLS[:4]]),
        posting(role_family="software", skills=[*OUTSIDE[:6], "sql"]),
        posting(role_family="gtm", skills=SKILLS[:4]),  # another kind of role
        posting(role_family="software", work_mode="onsite", skills=SKILLS[:4]),  # bad anyway
        posting(skills=SKILLS[:4]),  # the kind of role is not stated
    ]
    rates = score.dev_rates(people, jobs, RULES)
    assert (rates["people"], rates["openings"], rates["pairs"]) == (2, 5, 10)
    assert rates["bad_for_another_reason"] == 4
    assert rates["every_name_counted"] == {
        "skills_rule_fires": 2 + 5,
        "good_pairs": 1,
        "people_without_a_good_job": 1,
        "good_pairs_per_person": {"min": 0, "median": 0.5, "max": 1},
        "own_role": {"pairs": 4, "enough_skills": 4, "skills_rule_fires": 4, "share": 1.0},
    }
    assert rates["card_names_counted"] == {
        "skills_rule_fires": 4,
        "good_pairs": 3 + 1,
        "people_without_a_good_job": 0,
        "good_pairs_per_person": {"min": 1, "median": 2.0, "max": 3},
        "own_role": {"pairs": 4, "enough_skills": 2, "skills_rule_fires": 1, "share": 0.5},
    }


def test_dev_rates_refuse_everyone_else() -> None:
    wide = card(person_id="w0001", split=None)
    for other in (card(split="calibrate"), card(split="evaluate"), wide):
        with pytest.raises(ValueError, match="dev people only"):
            score.dev_rates([card(), other], [posting()], RULES)
    with pytest.raises(SystemExit):
        score.main(["evaluate"])


def test_dev_rates_with_nothing_to_divide_by() -> None:
    assert score.dev_rates([card()], [posting()], RULES)["card_names_counted"]["own_role"] == {
        "pairs": 0, "enough_skills": 0, "skills_rule_fires": 0, "share": None
    }  # fmt: skip


def test_the_dev_report_names_nobody(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        score, "load_dev", lambda settings: ([card()], [posting(skills=SKILLS)], RULES, {})
    )
    monkeypatch.setattr(score, "dev_report_path", lambda settings: tmp_path / "rates.json")
    assert score.main(["dev"]) == 0
    assert not (tmp_path / "rates.json").exists()
    assert score.main(["dev", "--write"]) == 0
    text = (tmp_path / "rates.json").read_text("utf-8")
    assert json.loads(text)["people"] == 1
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"
    assert "p0001" not in text + capsys.readouterr().out


# --------------------------------------------------------------------------------------
# In bulk
# --------------------------------------------------------------------------------------


@settings(max_examples=60)
@given(st.lists(CARDS, max_size=5), st.lists(JOBS, max_size=6))
def test_bulk_labels_equal_single_labels(who: list[SealedCard], jobs: list[score.Posting]) -> None:
    table = score.label_all(who, jobs, RULES)
    assert table.bad.shape == table.plainly_bad.shape == (len(who), len(jobs))
    for i, one in enumerate(who):
        for j, job in enumerate(jobs):
            assert table.pair(i, j) == label(one, job)


def test_the_wide_panel_takes_seconds() -> None:
    wide = load_cards(ROOT / "evals/truth/wide.jsonl")
    draw = np.random.default_rng(1)
    towns = ["Pune", "Mumbai", "Bengaluru", "Chennai", "Berlin"]
    jobs = []
    for number in range(700):
        low = int(draw.integers(0, 12))
        jobs.append(
            posting(
                number=number,
                location=[place(None, str(draw.choice(towns)))],
                work_mode=str(draw.choice(["onsite", "hybrid", "remote"])),
                experience_years=years((low, low + int(draw.integers(1, 6)))),
                pay=rupees(None, float(draw.integers(5, 90)) * LAKH),
                employment_type="full_time",
                role_family=str(draw.choice(["software", "data_ml", "other"])),
                skills=[str(s) for s in draw.choice(SKILLS, 6, replace=False)],
            )
        )
    start = time.perf_counter()
    table = score.label_all(wide, jobs, RULES)
    took = time.perf_counter() - start
    print(f"{table.bad.size} pairs in {took:.2f} s")
    assert table.bad.shape == (2000, 700)
    assert 0 < table.plainly_bad.sum() <= table.bad.sum() < table.bad.size
    assert took < 10
