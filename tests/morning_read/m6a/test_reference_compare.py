"""The matcher's checks against the reference checker, both called as black boxes.

Two agents wrote them from one rulebook without reading each other's code, so a difference is a
bug in one of them (audit 2 finding 125). Two kinds of comparison:

- under a policy that makes the reference checker's own choices (one year short allowed for
  everyone, upper limits ignored), the two must agree on every check;
- under each shipped policy they may differ on experience only, and only for a reason that is
  the policy's to choose. `experience_reasons` works that reason out from the posting.

The random people and postings are invented and seeded. The real people are the 40 dev people.
"""

import ast
import os
import random
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

import pytest

from evals import reference_checks as rc
from evals import score, score_prefs
from evals.card_prefs import card_state, load_cards
from morning_read import checks
from morning_read.config import load_settings
from morning_read.corpus import read_openings
from morning_read.model_client import read_jsonl
from morning_read.policies import load_policies
from morning_read.prefs.state import PrefState, cities_allowed, current_state
from morning_read.schemas import MergedField, Policy, ReaderField

from .test_reference_checks import AT, CITIES, LAKH, ZERO, event, merged, place, rupees, years

SETTINGS = load_settings()
SEED = 20261225
FAST = os.environ.get("MR_FAST") == "1"
PEOPLE, POSTINGS = (150, 150) if FAST else (400, 400)
SHIPPED = load_policies(SETTINGS.root / "policies")

Fields = Mapping[str, MergedField] | Mapping[str, ReaderField]
Job = tuple[str, Fields]
"""Company and fields."""


def same_choices() -> Policy:
    """`base` with the reference checker's fixed choices (EVAL_PLAN 3.1)."""
    row = SHIPPED["base"].row()
    row["checks"]["experience"] |= {
        "short_tolerance_years": 1.0,
        "short_tolerance_who": "all",
        "over_rule": "ignore",
    }
    return Policy.model_validate(row)


SAME = same_choices()


def matcher(policy: Policy, state: PrefState, job: Job) -> dict[str, str]:
    posting = checks.Posting(content_hash=ZERO, company=job[0], fields=job[1])  # type: ignore[arg-type]
    found = checks.evaluate(policy, posting, state, CITIES.resolve)
    return {name: result.result for name, result in found.items()}


def reference(state: PrefState, job: Job) -> dict[str, str]:
    return {str(k): v for k, v in rc.check_posting(state, job[0], job[1], CITIES).results.items()}


def shown(state: PrefState, job: Job) -> str:
    values = {name: (f.state, f.row()["value"]) for name, f in job[1].items()}
    return f"person {state.content()['facts']}\\nposting {job[0]!r} {values}"


def disagreements(people: Iterable[PrefState], jobs: list[Job]) -> list[str]:
    """Every pair and check on which the two differ under the same choices."""
    found = []
    for state in people:
        for job in jobs:
            ours, theirs = reference(state, job), matcher(SAME, state, job)
            assert set(ours) == set(theirs)
            found += [
                f"{name}: matcher {theirs[name]}, reference {ours[name]}\\n{shown(state, job)}"
                for name in sorted(ours)
                if ours[name] != theirs[name]
            ]
    return found


def test_the_reference_checker_does_not_reach_the_matchers_checks() -> None:
    """Otherwise the comparison below, and the count of rule breaks, would be the matcher
    checking itself."""
    program = "import sys, evals.reference_checks; print(*sorted(sys.modules))"
    env = os.environ | {"PYTHONPATH": str(SETTINGS.root)}
    run = subprocess.run(
        [sys.executable, "-c", program],
        cwd=SETTINGS.root, env=env, capture_output=True, text=True, check=True,
    )  # fmt: skip
    loaded = set(run.stdout.split())
    assert "evals.reference_checks" in loaded
    matcher_side = {"checks", "engine", "gate", "exposure", "risk", "replay"}
    assert not loaded & {f"morning_read.{name}" for name in matcher_side}
    # An import inside a function would not have run above.
    tree = ast.parse((SETTINGS.root / "evals/reference_checks.py").read_text("utf-8"))
    named = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    named |= {a.name for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
    ours = {name for name in named if name.split(".")[0] in ("morning_read", "evals")}
    assert ours == {"morning_read.prefs.state", "morning_read.schemas", "morning_read.text"}


def report(found: list[str]) -> str:
    smallest = sorted(found, key=len)[:3]
    return f"{len(found)} disagreements; the smallest:\\n" + "\\n".join(smallest)


# --------------------------------------------------------------------------------------
# Invented people and postings
# --------------------------------------------------------------------------------------

# Cities and other spellings, places outside the table, countries, and names that are both.
CITY_NAMES = [
    "Pune", "Poona", "Bengaluru", "Bangalore", "blr", "Mumbai", "Navi Mumbai", "Chennai",
    "Berlin", "Singapore", "Whitefield", "white  FIELD", "Nowhereville", " Pune ", "Pune, India",
    "India", "Bharat", "Germany", "IN",
]  # fmt: skip
COUNTRY_NAMES = [None, None, "India", "India", "IN", "bharat", "Germany", "Deutschland",
                 "Singapore", "Atlantis", "Bengaluru", "Bangalore", "Berlin"]  # fmt: skip
COMPANY_NAMES = ["Acme", "ACME", " acme ", "Acme  Labs", "Acme Labs", "Paytm", "", "  "]
MODES = ["onsite", "hybrid", "remote"]
TYPES = ["full_time", "internship", "contract", "part_time"]
FAMILIES = ["software", "data_ml", "product", "gtm"]


def some(draw: random.Random, names: list[str], least: int = 0, most: int = 3) -> list[str]:
    return draw.sample(names, draw.randint(least, most))


def tenth(draw: random.Random, high: int) -> float:
    return draw.randint(0, high * 10) / 10


def invented_person(draw: random.Random, number: int) -> PrefState:
    events = []

    def say(name: str, value: Any, op: str = "set") -> None:
        changes: dict[str, Any] = {"op": op, "strength": draw.choice(["never", "prefer"])}
        # Now and then something that is not in force, and so must change nothing.
        if draw.random() < 0.1:
            changes |= draw.choice(
                [
                    {"status": "pending"},
                    {"status": "undone"},
                    {"valid_until": "2026-12-20", "at": "2026-12-01"},
                ]
            )
        events.append(event(name, value, len(events) + 1, **changes))

    if draw.random() < 0.7:
        say("home_city", draw.choice(CITY_NAMES))
    if draw.random() < 0.6:
        say("relocation", draw.random() < 0.6)
    for name, values in (
        ("cities_ok", CITY_NAMES),
        ("work_modes_ok", MODES),
        ("employment_types_ok", TYPES),
        ("role_families", FAMILIES),
        ("excluded_companies", COMPANY_NAMES[:-2]),
    ):
        if draw.random() < 0.5:
            say(name, some(draw, values))
        if draw.random() < 0.3:
            say(name, some(draw, values, least=1, most=2), draw.choice(["remove", "remove", "add"]))
    if draw.random() < 0.85:
        say("years_experience", tenth(draw, 12))
    if draw.random() < 0.7:
        say("pay_floor_lpa", float(draw.randint(5, 40)))
    if draw.random() < 0.5:
        say("stretch_ok", draw.random() < 0.5)
    draw.shuffle(events)
    return current_state(events, "p0001", AT)


def invented_place(draw: random.Random) -> dict[str, str | None]:
    country = draw.choice(COUNTRY_NAMES)
    city = draw.choice(CITY_NAMES) if country is None or draw.random() < 0.7 else None
    return place(country, city)


def invented_years(draw: random.Random) -> dict[str, Any]:
    options = []
    for _ in range(draw.randint(1, 3)):
        low = tenth(draw, 12) if draw.random() < 0.85 else None
        high = (low or 0.0) + tenth(draw, 5) if draw.random() < 0.5 else None
        options.append((low, high, "with a degree" if draw.random() < 0.3 else None))
    return years(*options, scope="skill" if draw.random() < 0.15 else "overall")


def invented_pay(draw: random.Random) -> dict[str, Any]:
    period = draw.choice(["year", "year", "year", "month", "week", "day", "hour"])
    low = draw.randint(3, 40) * LAKH / (12 if period == "month" else 1)
    shape = draw.choice(["range", "from", "up to"])
    pay = rupees(
        None if shape == "up to" else low,
        None if shape == "from" else low * draw.choice([1.0, 1.25, 1.5]),
        period,
    )
    return pay | {"currency": draw.choice(["INR"] * 5 + ["USD"])}


def invented_job(draw: random.Random) -> Job:
    values = {
        "location": [invented_place(draw) for _ in range(draw.randint(1, 3))],
        "work_mode": draw.choice(MODES),
        "experience_years": invented_years(draw),
        "pay": invented_pay(draw),
        "employment_type": draw.choice(TYPES),
        "role_family": draw.choice([*FAMILIES, "other"]),
    }
    fields = {}
    for name, value in values.items():
        state = draw.choices(["stated", "ambiguous", "not_stated", "absent"], [80, 7, 7, 6])[0]
        if state == "ambiguous" and draw.random() < 0.5:
            value = None
        if state != "absent":
            fields[name] = merged(name, None if state == "not_stated" else value, state)
    return draw.choice(COMPANY_NAMES), fields


@pytest.fixture(scope="module")
def world() -> tuple[list[PrefState], list[Job]]:
    draw = random.Random(SEED)
    people = [invented_person(draw, n) for n in range(PEOPLE)]
    return people, [invented_job(draw) for _ in range(POSTINGS)]


# --------------------------------------------------------------------------------------
# The comparison
# --------------------------------------------------------------------------------------


def test_the_two_checkers_agree_on_invented_pairs(
    world: tuple[list[PrefState], list[Job]],
) -> None:
    found = disagreements(*world)
    assert not found, report(found)


def test_the_invented_pairs_reach_every_rule(world: tuple[list[PrefState], list[Job]]) -> None:
    """Every result of every check, and the situation behind each amendment about checks."""
    people, jobs = world
    seen = Counter(
        (name, result)
        for state in people
        for job in jobs
        for name, result in reference(state, job).items()
    )
    assert set(seen) == {(n, r) for n in rc.CHECKS for r in ("pass", "fail", "unknown")}

    reached: Counter[str] = Counter()
    for state in people:
        allowed = cities_allowed(state)
        home = CITIES.resolve(state.get("home_city") or "")
        facts = state.facts
        only_out = [n for n, f in facts.items() if f.value is None and f.ruled_out]
        reached["1 home only"] += state.get("relocation") is False and home is not None
        reached["1 home is a country"] += home is not None and home.city is None
        reached["2 only ruled out"] += "role_families" in only_out
        reached["5 no years"] += state.get("years_experience") is None
        reached["9 only ruled-out cities"] += allowed is None and "cities_ok" in only_out
        reached["10 empty list"] += any(f.value == [] for f in facts.values())
        reached["12 ruled out, not in the table"] += "Whitefield" in (
            facts["cities_ok"].ruled_out if "cities_ok" in facts else ()
        )
        if allowed is not None and allowed.any_in_country:
            reached["1 anywhere at home"] += home is not None and home.city is not None
            reached["7 anywhere but one city"] += bool(allowed.ruled_out)
            reached["13 anywhere, home not known"] += home is None
    for _, fields in jobs:
        pay, wanted = rc.stated(fields, "pay"), rc.stated(fields, "experience_years")
        places = rc.stated(fields, "location") or []
        reached["3 open top"] += pay is not None and pay.max is None
        reached["4 one skill"] += wanted is not None and wanted.scope == "skill"
        reached["6 mode not stated"] += bool(places) and rc.stated(fields, "work_mode") is None
        reached["8 not in the table"] += any(p.city and not CITIES.resolve(p.city) for p in places)
        reached["14 country in the city slot"] += any(
            p.country is None and p.city == "India" for p in places
        )
        reached["15 city in the country slot"] += any(
            p.country in ("Bengaluru", "Bangalore") and p.city is None for p in places
        )
        reached["15 city in the country slot, and a city"] += any(
            p.country in ("Bengaluru", "Bangalore") and p.city for p in places
        )
        reached["finding 124"] += any(p.country and p.city == "India" for p in places)
    assert all(reached.values()), [name for name, count in reached.items() if not count]


def experience_reasons(policy: Policy, state: PrefState, job: Job) -> set[str]:
    """Why a policy may judge experience more strictly than the reference checker does."""
    rule, wanted = policy.checks.experience, rc.stated(job[1], "experience_years")
    has = state.get("years_experience")
    if has is None or wanted is None:
        return set()
    allowed = rule.short_tolerance_years
    if rule.short_tolerance_who == "opted_in" and state.get("stretch_ok") is not True:
        allowed = 0.0
    reasons = set()
    for option in wanted.alternatives:
        short = max(0.0, (option.min or 0.0) - has)
        if allowed + 1e-9 < short <= 1.0 + 1e-9:
            reasons.add("up to a year short, which this policy does not allow this person")
        over = has - option.max if option.max is not None else 0.0
        if rule.over_rule == "stated" and over > rule.over_tolerance_years + 1e-9:
            reasons.add("beyond a stated maximum, which only the policy looks at")
    return reasons


@pytest.mark.parametrize("name", sorted(SHIPPED))
def test_a_shipped_policy_differs_on_experience_only_and_for_a_named_reason(
    name: str, world: tuple[list[PrefState], list[Job]]
) -> None:
    people, jobs = world
    order = {"fail": 0, "unknown": 1, "pass": 2}
    used: Counter[str] = Counter()
    for state in people[:120]:
        for job in jobs[:120]:
            ours, theirs = reference(state, job), matcher(SHIPPED[name], state, job)
            differ = {check for check in ours if ours[check] != theirs[check]}
            if not differ:
                continue
            assert differ == {"experience"}, shown(state, job)
            assert order[theirs["experience"]] < order[ours["experience"]], shown(state, job)
            reasons = experience_reasons(SHIPPED[name], state, job)
            assert reasons, shown(state, job)
            used.update(reasons)
    assert any("maximum" in reason for reason in used)
    assert any("short" in reason for reason in used) == (name != "stretch-1y")


# --------------------------------------------------------------------------------------
# The 40 dev people on the frozen postings
# --------------------------------------------------------------------------------------


def frozen_jobs(name: str, record: type[MergedField] | type[ReaderField]) -> list[Job]:
    fields: dict[str, dict[str, Any]] = {}
    for row in read_jsonl(SETTINGS.data / "frozen" / name):
        if row["reader"] in ("merged", "reference"):
            fields.setdefault(row["content_hash"], {})[row["name"]] = record.model_validate(row)
    return [(o.company, fields[o.content_hash]) for o in read_openings(SETTINGS)]


@pytest.mark.parametrize(
    ("name", "record"), [("fields.jsonl", MergedField), ("reader_fields.jsonl", ReaderField)]
)
def test_the_two_checkers_agree_on_the_dev_people(name: str, record: Any) -> None:
    """As their conversations were read, by the recorded reader and by the rules, and as their
    cards say. The first file is what the matcher decides on, the second makes the labels."""
    cards = [c for c in load_cards(score.TRUTH / "cards.jsonl") if c.split == "dev"]
    readings = [one for both in score_prefs.read_dev(SETTINGS) for one in both]
    assert {one.person.split for one in readings} == {"dev"}
    assert (len(cards), len(readings)) == (40, 80)
    people = [card_state(card, AT) for card in cards] + [one.state for one in readings]
    found = disagreements(people, frozen_jobs(name, record)[:: 5 if FAST else 1])
    assert not found, report(found)
