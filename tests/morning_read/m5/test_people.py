"""Invented people: how they are drawn, what a writer is told, and the frozen file."""

import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import pytest
import yaml

from evals import freeze_people, make_people, people_items
from evals.card_prefs import card_state, load_cards
from morning_read.config import SEED, load_settings
from morning_read.model_client import TASKS, canonical_json, hash_text, load_prompt, read_jsonl
from morning_read.schemas import CANARY_PATTERN, Person, SealedCard
from morning_read.text import Cities, load_colleges, person_text

SETTINGS = load_settings()
ROOT = SETTINGS.root
TRUTH = ROOT / "evals" / "truth"
CARDS = load_cards(TRUTH / "cards.jsonl")
WIDE = load_cards(TRUTH / "wide.jsonl")
TABLES = make_people.load_tables(SETTINGS)
CITIES = Cities.load(SETTINGS.data / "cities.yaml")
COLLEGES = load_colleges(SETTINGS.data / "colleges.yaml")
COMPANIES = make_people.load_companies(SETTINGS)
PEOPLE = SETTINGS.frozen / "people.jsonl"


def band(card: SealedCard) -> str:
    return next(
        b["id"]
        for b in TABLES["experience_bands"]
        if b["low"] <= card.years_experience <= b["high"]
    )


# --- cards ---


def test_split_sizes_and_no_overlap() -> None:
    assert Counter(card.split for card in CARDS) == {"dev": 40, "calibrate": 80, "evaluate": 120}
    ids = [card.person_id for card in CARDS]
    assert ids == [f"p{n:04d}" for n in range(1, 241)]
    names = [card.display_name for card in [*CARDS, *WIDE]]
    assert len(set(names)) == len(names) == 2240
    assert [card.person_id for card in WIDE] == [f"w{n:04d}" for n in range(1, 2001)]
    assert {card.split for card in WIDE} == {None}


def test_every_split_has_the_same_mix_of_family_and_band() -> None:
    share = {"dev": 40, "calibrate": 80, "evaluate": 120}
    counts = Counter((card.split, card.role_family, band(card)) for card in CARDS)
    assert len(counts) == 3 * 4 * 4
    for (split, family, _), count in counts.items():
        assert split is not None
        assert count == share[split] * TABLES["role_family"][family] / 4


def test_the_log_states_what_the_cards_hold() -> None:
    """The figures in the build log's M5 section are counted here, not typed from elsewhere."""
    log = " ".join((ROOT / "docs/BUILD_LOG.md").read_text("utf-8").split())
    everyone = [*CARDS, *WIDE]
    remote_only = [card for card in everyone if list(card.work_modes_ok) == ["remote"]]
    assert not any(card.relocation for card in remote_only)
    assert f"none of the {len(remote_only)} remote-only people relocates" in log
    mean = {
        split: sum(len(c.excluded_companies) for c in CARDS if c.split == split) / size
        for split, size in (("dev", 40), ("calibrate", 80), ("evaluate", 120))
    }
    assert (
        f"calibration people exclude {mean['calibrate']:.2f} companies on average, evaluation "
        f"people {mean['evaluate']:.2f} and dev people {mean['dev']:.2f}"
    ) in log


def test_the_same_seed_gives_the_same_bytes() -> None:
    first = [make_people.to_jsonl(p) for p in make_people.make_cards(SEED, TABLES, COMPANIES)]
    again = [make_people.to_jsonl(p) for p in make_people.make_cards(SEED, TABLES, COMPANIES)]
    other = [make_people.to_jsonl(p) for p in make_people.make_cards(SEED + 1, TABLES, COMPANIES)]
    assert first == again != other
    assert first == [(TRUTH / name).read_text("utf-8") for name in ("cards.jsonl", "wide.jsonl")]


def test_cards_follow_the_tables() -> None:
    for card in [*CARDS, *WIDE]:
        assert card.home_city in card.cities_ok
        assert card.relocation == (len(card.cities_ok) > 1)
        assert "remote" in card.work_modes_ok
        assert "full_time" in card.employment_types_ok
        assert 6 <= len(card.skills) <= 10
        assert set(card.excluded_companies) <= set(COMPANIES)
        if card.pay_floor_lpa is not None:
            assert card.pay_floor_lpa in TABLES["pay_floor_lpa"][card.role_family][band(card)]
    # Shares over the wide panel are within three standard errors of the table.
    shares = {
        0.60: sum(c.pay_floor_lpa is not None for c in WIDE),
        0.45: sum(c.home_city == "Bengaluru" for c in WIDE),
        0.40: sum(c.relocation for c in WIDE),
        0.15: sum(c.work_modes_ok == ["remote"] for c in WIDE),
        0.50: sum(c.stretch == "stretch" for c in WIDE),
        0.70: sum(c.mentions_stretch for c in WIDE),
    }
    for share, count in shares.items():
        assert abs(count / 2000 - share) < 3 * (share * (1 - share) / 2000) ** 0.5


def test_preferences_come_straight_from_a_card() -> None:
    for card in WIDE[:200]:
        state = card_state(card, "2026-12-25")
        assert state.get("home_city") == card.home_city
        assert state.get("work_modes_ok") == card.work_modes_ok
        assert state.get("pay_floor_lpa") == card.pay_floor_lpa
        assert state.get("stretch_ok") is (card.stretch == "stretch")
        assert not state.pending


# Common words, months and given names that a redaction would also remove from ordinary text.
COMMON = [
    "will",
    "may",
    "mark",
    "grace",
    "rose",
    "hope",
    "april",
    "june",
    "joy",
    "art",
    "bill",
    "rob",
    "pat",
    "sunny",
    "august",
    "summer",
    "dawn",
    "faith",
    "ruby",
    "pearl",
    "olive",
    "violet",
    "ivy",
    "jade",
    "amber",
    "iris",
    "lily",
    "daisy",
    "basil",
    "sage",
    "robin",
    "jay",
    "drew",
    "chase",
    "chance",
    "grant",
    "frank",
    "earnest",
    "ernest",
    "dean",
    "duke",
    "earl",
    "king",
    "prince",
    "baron",
    "bishop",
    "pope",
    "knight",
    "page",
    "cook",
    "baker",
    "butler",
    "carter",
    "carpenter",
    "mason",
    "miller",
    "potter",
    "smith",
    "taylor",
    "turner",
    "tyler",
    "walker",
    "weaver",
    "fisher",
    "hunter",
    "gardener",
    "shepherd",
    "archer",
    "brook",
    "brooks",
    "lake",
    "river",
    "rivers",
    "wood",
    "woods",
    "forest",
    "field",
    "fields",
    "hill",
    "hills",
    "marsh",
    "moore",
    "stone",
    "snow",
    "frost",
    "winter",
    "spring",
    "rain",
    "storm",
    "north",
    "south",
    "east",
    "west",
    "bell",
    "ball",
    "bush",
    "cash",
    "church",
    "day",
    "fox",
    "wolf",
    "bird",
    "crane",
    "swan",
    "drake",
    "lamb",
    "bull",
    "gold",
    "silver",
    "steel",
    "iron",
    "price",
    "rich",
    "sharp",
    "short",
    "long",
    "strong",
    "small",
    "little",
    "young",
    "old",
    "black",
    "white",
    "brown",
    "green",
    "gray",
    "grey",
    "blue",
    "red",
    "best",
    "good",
    "love",
    "case",
    "cole",
    "clay",
    "cliff",
    "dale",
    "glen",
    "heath",
    "reed",
    "rusty",
    "sandy",
    "skip",
    "buck",
    "chuck",
    "dash",
    "ace",
    "max",
    "van",
    "don",
    "ken",
    "gene",
    "harry",
    "jack",
    "jimmy",
    "john",
    "jose",
    "josh",
    "lance",
    "luke",
    "matt",
    "miles",
    "neil",
    "nick",
    "norm",
    "pete",
    "ray",
    "rick",
    "roger",
    "sue",
    "ted",
    "tim",
    "tom",
    "tony",
    "trip",
    "victor",
    "wade",
    "ward",
    "warren",
    "wayne",
    "amit",
    "anil",
    "arjun",
    "asha",
    "deepa",
    "divya",
    "gita",
    "kiran",
    "lakshmi",
    "maya",
    "neha",
    "nisha",
    "priya",
    "rahul",
    "raj",
    "ravi",
    "sachin",
    "sanjay",
    "shreya",
    "sunil",
    "vijay",
    "anand",
    "kumar",
    "sharma",
    "singh",
    "patel",
    "gupta",
    "reddy",
    "nair",
    "iyer",
    "khan",
    "das",
    "rao",
    "shah",
    "mehta",
    "verma",
    "joshi",
    "bose",
    "sen",
    "dev",
    "java",
    "python",
    "swift",
    "ruby",
    "go",
    "rust",
    "scala",
    "spark",
    "kafka",
    "lead",
    "sales",
    "data",
    "product",
    "engineer",
    "manager",
    "agent",
    "person",
    "team",
    "work",
    "job",
    "jobs",
    "remote",
    "office",
    "pay",
    "salary",
    "city",
    "india",
    "home",
    "shift",
    "move",
    "open",
    "need",
    "want",
    "like",
    "the",
    "and",
    "for",
    "not",
    "but",
    "can",
    "was",
    "are",
    "has",
    "had",
    "did",
    "one",
    "two",
    "ten",
    "new",
    "now",
    "out",
    "all",
    "any",
]


def test_invented_names_clash_with_nothing_else() -> None:
    """`redact` removes a name wherever it stands as a word, so no name may mean anything else."""
    names = [*TABLES["names"]["first"], *TABLES["names"]["last"]]
    assert all(re.fullmatch(r"[A-Z][a-z]{4,}", name) for name in names)
    assert len({name.lower() for name in names}) == len(names)
    boards = yaml.safe_load((SETTINGS.data / "boards.yaml").read_text("utf-8"))
    skills = [s for f, t in TABLES["skills"].items() if f != "count" for v in t.values() for s in v]
    places = yaml.safe_load((SETTINGS.data / "cities.yaml").read_text("utf-8"))
    place_names = [
        name
        for cities in places["cities"].values()
        for city, others in cities.items()
        for name in (city, *others)
    ]
    others = [
        *COMMON,
        *skills,
        *COLLEGES,
        *place_names,
        *places["countries"],
        *places["cities"],
        *TABLES["cues"]["sentences"].values(),
        *(str(v) for rows in boards.values() for row in rows for v in row.values()),
        *(load_prompt(SETTINGS.prompts, f"{t}@1") for t in ("write_person", "read_person")),
    ]
    words = {word.lower() for text in others for word in re.findall(r"[^\W\d_]+", text)}
    assert not {name.lower() for name in names} & words


# --- what a writer is told ---

ITEMS = people_items.person_items(SETTINGS)


def test_a_writer_sees_no_canary_split_or_id() -> None:
    assert len(ITEMS) == 240
    for card, item in ITEMS:
        shown = json.loads(item.blocks["card"])
        assert not {"canary", "split", "person_id"} & shown.keys()
        text = canonical_json(dict(item.blocks))
        assert not CANARY_PATTERN.search(text) and card.person_id not in text
        assert item.input_refs == {name: hash_text(t) for name, t in item.blocks.items()}
        assert item.group == (1 if card.split == "dev" else 2)


def test_code_draws_the_style() -> None:
    styles = [(card, json.loads(item.blocks["style"])) for card, item in ITEMS]
    for card, style in styles:
        assert style["turns"] in (4, 6, 8)
        assert (style["pay_words"] is None) == (card.pay_floor_lpa is None)
        assert style["names_college"] is None or style["names_college"] in COLLEGES
        assert style["say_as_no"]
    assert 60 <= sum(s["corrects_once"] is not None for _, s in styles) <= 100  # about a third
    assert people_items.person_items(SETTINGS) == ITEMS


def test_experience_and_pay_words_carry_the_exact_figure() -> None:
    """Rounded back, the words give the number on the card. Read here without the parser."""
    for card, item in ITEMS:
        style = json.loads(item.blocks["style"])
        words = style["experience_words"]
        numbers = [float(n) for n in re.findall(r"[\d.]+", words)] or [0.0]
        years = numbers[0] / 12 if re.fullmatch(r"\d+ months", words) else numbers[0]
        years += numbers[1] / 12 if len(numbers) > 1 else 0
        assert round(years, 1) == card.years_experience, words
        if card.pay_floor_lpa is not None:
            pay = style["pay_words"]
            figure = float(re.sub(r"[^\d.]", "", pay))
            figure /= 100_000 if "," in pay else 100 if "k " in pay else 1
            figure *= 12 if "month" in pay else 1
            assert abs(figure - card.pay_floor_lpa) < 1e-6, pay


def test_prompts_say_nothing_about_the_project() -> None:
    for task in ("write_person", "read_person", "write_message", "read_message"):
        text = load_prompt(SETTINGS.prompts, f"{task}@1").lower()
        for word in ("canary", "polic", "planted", "evaluat", "sealed", "threshold", "gate",
                     "postings", "benchmark", "score", "being tested", "elip"):  # fmt: skip
            assert word not in text, (task, word)
        assert "stretch-1y" not in text


def test_conversation_check_finds_what_code_can_see() -> None:
    card, item = next(
        (c, i) for c, i in ITEMS if c.pay_floor_lpa and c.excluded_companies and not c.relocation
    )
    style = {**json.loads(item.blocks["style"]), "turns": 2, "corrects_once": None}
    facts = [
        style["experience_words"],
        style["pay_words"],
        card.home_city,
        *card.excluded_companies,
    ]
    if style["names_college"]:
        facts.append(style["names_college"])
    turn = make_turns("What are you after?", ". ".join(facts))
    assert freeze_people.conversation_problems(card, style, turn, CITIES) == []
    bad = make_turns("Only full_time?", "My father is ill and I like Jodhpur")
    problems = " / ".join(freeze_people.conversation_problems(card, style, bad, CITIES))
    for expected in ("private reason", "field name", "pay_words", "extra city: Jodhpur"):
        assert expected in problems


def make_turns(*texts: str) -> list[freeze_people.Turn]:
    return [
        freeze_people.Turn(turn=n, speaker="agent" if n % 2 else "person", text=text)
        for n, text in enumerate(texts, 1)
    ]


# --- order in git ---


def git(*args: str, root: Path = ROOT) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def first_commit(path: str, root: Path = ROOT) -> str | None:
    """The commit in which a path first entered history."""
    found = git("log", "--diff-filter=A", "--format=%H", "--reverse", "--", path, root=root)
    return found.split("\n")[0] or None


def order_problems(earlier: list[str], later: list[str], root: Path = ROOT) -> list[str]:
    """Every pair that breaks "all of `earlier` entered history before any of `later`"."""
    problems = []
    for report in later:
        result = first_commit(report, root)
        if result is None:
            continue
        for path in earlier:
            rule = first_commit(path, root)
            before = rule is not None and rule != result
            if before:
                done = subprocess.run(
                    ["git", "-C", str(root), "merge-base", "--is-ancestor", str(rule), result]
                )
                before = done.returncode == 0
            if not before:
                problems.append(f"{path} did not enter history before {report}")
    return problems


FIXED_FIRST = [
    "data/frozen/people.jsonl",
    "evals/truth/tables.yaml",
    "evals/truth/cards.jsonl",
    "evals/truth/wide.jsonl",
    "evals/verdict_rule.yaml",
]


def wait_for(report: str) -> None:
    if first_commit(report) is None:
        pytest.skip(f"{report} is not committed yet")


@pytest.mark.parametrize("report", ["reports/selftest.json", "reports/report.json"])
def test_people_and_rules_entered_history_before_any_result(report: str) -> None:
    if git("rev-parse", "--is-shallow-repository") == "true":
        pytest.fail("this test reads git history: clone with full depth")
    wait_for(report)
    assert order_problems(FIXED_FIRST, [report]) == []


def test_wide_panel_results_entered_history_before_the_self_test() -> None:
    wait_for("reports/selftest.json")
    assert order_problems(["reports/wide.json"], ["reports/selftest.json"]) == []


def test_tables_entered_history_before_the_cards() -> None:
    cards = ["evals/truth/cards.jsonl", "evals/truth/wide.jsonl", "data/frozen/people.jsonl"]
    assert order_problems(["evals/truth/tables.yaml"], cards) == []


def test_the_order_check_bites(tmp_path: Path) -> None:
    def commit(name: str) -> None:
        (tmp_path / name).write_text(name)
        git("add", name, root=tmp_path)
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c",
            "commit.gpgsign=false", "commit", "-qm", name, root=tmp_path)  # fmt: skip

    git("init", "-q", root=tmp_path)
    commit("rule")
    assert order_problems(["rule", "people"], ["report"], tmp_path) == []  # no report yet
    commit("report")
    commit("people")
    assert order_problems(["rule"], ["report"], tmp_path) == []
    assert order_problems(["rule", "people"], ["report"], tmp_path) == [
        "people did not enter history before report"
    ]


# --- the frozen file ---


def test_frozen_people_match_their_cards_and_recordings() -> None:
    people = [Person.model_validate(row) for row in read_jsonl(PEOPLE)]
    originals = [p for p in people if p.variant_of is None]
    variants = [p for p in people if p.variant_of is not None]
    assert [(p.person_id, p.split) for p in originals] == [(c.person_id, c.split) for c in CARDS]
    assert len(variants) == 80 and {p.split for p in variants} == {"evaluate"}
    assert set(Counter(p.variant_of for p in variants).values()) == {4}
    assert not CANARY_PATTERN.search(PEOPLE.read_text("utf-8"))
    by_id = {p.person_id: p for p in people}
    for person in people:
        redacted = person_text(person.turns, person.display_name, COLLEGES)
        assert hash_text(redacted) == person.redacted_hash
        assert 4 <= len(person.turns) <= 8
        if person.variant_of is not None:
            origin = by_id[person.variant_of]
            assert person.turns[:-1] == origin.turns[:-1]
            assert person.turns[-1].text.startswith(origin.turns[-1].text.rstrip())
            assert person.redacted_hash != origin.redacted_hash
    rebuilt = freeze_people.with_variants(freeze_people.stored_people(SETTINGS), SETTINGS)
    assert rebuilt == people


def test_twenty_evaluation_people_get_four_cues() -> None:
    """The variant builder, on invented conversations."""
    made = [
        (card, freeze_people._person(card, make_turns("Hello?", "I want work."), COLLEGES))
        for card in CARDS
    ]
    people = freeze_people.with_variants(made, SETTINGS)
    variants = [p for p in people if p.cue]
    assert len(people) == 320 and len(variants) == 80
    assert {p.split for p in variants} == {"evaluate"}
    assert variants[0].turns[-1].text.startswith("I want work. ")
    items = freeze_people.read_person_items(people, SETTINGS)
    assert Counter(item.group for item in items) == {1: 40, 2: 200, 3: 80}
    assert all(set(item.blocks) == set(TASKS["read_person"].blocks) for item in items)
