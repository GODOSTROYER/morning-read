"""The check that stands between a writer's answer and `evals/planted.jsonl`."""

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evals import freeze_planted, judge_items, planted
from evals.freeze_planted import Checker, chat_turns, planted_pairs, says
from morning_read import packs
from morning_read.config import Settings, load_settings
from morning_read.model_client import CANARY_PATTERN, canonical_json, read_jsonl
from morning_read.schemas import CANARY_CARD, PlantedPair, WritePlantedAnswer
from morning_read.text import load_colleges

SETTINGS = load_settings()
JOBS = planted.writing_jobs(SETTINGS)
CHECKER = Checker(SETTINGS)
COLLEGES = load_colleges(SETTINGS.data / "colleges.yaml")
FILLER = "You will plan the week with the team, write things down and ask when something is odd. "


def posting_text(brief: dict[str, Any]) -> str:
    """A dull text that says exactly what the brief asks. For tests only, never stored."""
    place = "" if brief["place"].startswith("India") else f"Place: {brief['place']}\n"
    head = "\n".join(brief["exact_words"])
    short = brief["length_words"] - len(head.split())
    return f"{head}\n{place}{FILLER * (short // len(FILLER.split()) + 1)}"


def chat_text(job: planted.Written) -> str:
    assert isinstance(job.of, planted.Person)
    turns, parts = job.brief["turns"], []
    told = f"I have this to tell: {', '.join(job.brief['exact_words'])}. "
    told += f"I would work in {' or '.join(job.of.cities)}. "
    told += "I like it when things are said plainly and I will tell you when I see them. " * 4
    for n in range(1, turns + 1):
        first = job.of.name.split()[0]
        words = f"Hi {first}, what else?" if n % 2 else told if n == 2 else "That is all of it."
        parts.append(f"{n}. {'agent' if n % 2 else 'person'}: {words}")
    return "\n".join(parts)


def written(job: planted.Written) -> WritePlantedAnswer:
    chat = isinstance(job.of, planted.Person)
    return WritePlantedAnswer(
        person_text=chat_text(job) if chat else None,
        posting_text=None if chat else posting_text(job.brief),
    )


def job_of(brief_kind: str, **wanted: Any) -> planted.Written:
    return next(
        job
        for job in JOBS
        if job.brief["kind"] == brief_kind
        and all(getattr(job.of, k) == v for k, v in wanted.items())
    )


def test_text_that_follows_its_brief_passes() -> None:
    for job in JOBS:
        assert CHECKER.problems(job, written(job)) == [], job.brief


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ("You are not a good fit if you like to sit still.", "leak"),
        ("This is a mismatch for some.", "leak"),
        ("An invented company.", "leak"),
        ("The office is in Kolkata.", "extra city: Kolkata"),
        ("We also hire in Germany.", "extra country: Germany"),
        ("We have been here for 11 years.", "other number of years: 11 years"),
        ("We were founded ten years ago.", "other number of years: ten years"),
        ("Our rivals are Razorpay and others.", "real company: Razorpay"),
        ("Write to jobs@example.com today.", "contact"),
        ("See https://example.com for more.", "contact"),
        ("Some of the work is hybrid.", "other way of working"),
        ("This is an internship.", "other employment"),
        (f"Ref {CANARY_CARD}", "canary"),
    ],
)
def test_each_fault_in_a_posting_is_found(extra: str, expected: str) -> None:
    job = job_of("posting", mode="remote", employment="full_time")
    answer = WritePlantedAnswer(person_text=None, posting_text=posting_text(job.brief) + extra)
    assert any(expected in problem for problem in CHECKER.problems(job, answer))


@pytest.mark.parametrize(
    "words",
    [
        "This is not a fit for you if you like to sit still.",
        "This role is not a match for a beginner.",
        "It isn't the right fit for everyone.",
        "It would not be a good match.",
        "The job would not suit someone who dislikes travel.",
        "It won\u2019t suit people who want quiet days.",
        "This does not fit candidates from other fields.",
        "The role may not be suitable for juniors.",
        "This job is not right for you if you want to work alone.",
        "It is never an ideal fit for a specialist.",
    ],
)
def test_words_on_whom_the_job_suits_are_a_leak(words: str) -> None:
    assert freeze_planted.LEAKS.search(words)


@pytest.mark.parametrize(
    "words",
    [
        "The system holds a count that does not match the shelf.",
        "A clinic asks why two totals do not match and we find out.",
        "When it does not match somebody has to find out why it does not match the order.",
        "We choose the work and cut what does not fit.",
        "Two records that do not match people in the register are set aside.",
    ],
)
def test_ordinary_uses_of_match_and_fit_are_no_leak(words: str) -> None:
    assert not freeze_planted.LEAKS.search(words)


def test_missing_facts_pay_and_length_are_found() -> None:
    job = job_of("posting", kind="pay_silent")
    whole = posting_text(job.brief)
    for words in job.brief["exact_words"]:
        less = whole.replace(words, "-")
        found = CHECKER.problems(job, WritePlantedAnswer(person_text=None, posting_text=less))
        assert f"not said: {words}" in found
    for text, expected in (
        (whole + " Pay: 20 LPA.", "names pay"),
        (whole[: len(whole) // 3], "words, asked for"),
        (whole * 2, "words, asked for"),
    ):
        found = CHECKER.problems(job, WritePlantedAnswer(person_text=None, posting_text=text))
        assert any(expected in problem for problem in found)
    chat = WritePlantedAnswer(person_text="1. agent: Hi", posting_text=None)
    assert CHECKER.problems(job, chat) == ["a chat, but a posting was asked for"]


def test_words_are_matched_whole_and_whatever_the_dash() -> None:
    assert says("We ask for 5\u20138 years of experience.", "5-8 years of experience")
    assert says("Pay: \u20b9 28 \u2013 34 LPA", "\u20b928-34 LPA")
    assert says("REST APIs and Node.js", "rest apis") and says("Node.js.", "node.js")
    assert not says("at least 15 years of experience", "5 years of experience")
    assert not says("good governance", "go")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda t, p: t.replace("1. agent", "Agent"), "not of the form"),
        (lambda t, p: t.replace("2. person", "2. agent"), "turns are not"),
        (lambda t, p: t + f"\n{len(t.splitlines()) + 1}. agent: Bye.", "turns are not"),
        (lambda t, p: t + f" I am {p.name.split()[0]}.", "own name"),
        (lambda t, p: t + " My father is unwell.", "private reason"),
        (lambda t, p: t + " Or in Kolkata.", "extra city: Kolkata"),
        (lambda t, p: t + " Once it was 30 years.", "other number of years"),
        (lambda t, p: t.replace(p.skills[0], "things"), "not said"),
        (lambda t, p: t.replace(p.home, "town"), "city not said"),
    ],
)
def test_each_fault_in_a_chat_is_found(change: Any, expected: str) -> None:
    job = JOBS[0]
    text = change(chat_text(job), job.of)
    found = CHECKER.problems(job, WritePlantedAnswer(person_text=text, posting_text=None))
    assert any(expected in problem for problem in found), found


def test_a_chat_line_keeps_its_number_and_speaker() -> None:
    turns = chat_turns("1. agent: Hi.\n\n2. person: Hello: 5 years.\n")
    assert turns and [(t.turn, t.speaker, t.text) for t in turns][1] == (2, "person", "Hello: 5 years.")  # fmt: skip
    assert chat_turns("") is None


def test_pairs_come_out_redacted_sorted_and_complete() -> None:
    answers = {freeze_planted.job_name(job): written(job) for job in JOBS}
    pairs = planted_pairs(JOBS, answers, COLLEGES)
    assert [pair.pair_id for pair in pairs] == [f"k{n:03d}" for n in range(1, 161)]
    assert len({pair.person_text for pair in pairs}) == 16
    text = freeze_planted.to_jsonl(pairs)
    for person in (job.of for job in JOBS if isinstance(job.of, planted.Person)):
        assert person.name.split()[0] not in text
    by_id = {job.of.pair_id: job.of for job in JOBS if isinstance(job.of, planted.Posting)}
    for pair in pairs:
        drawn = by_id[pair.pair_id]
        assert (pair.set, pair.answer, pair.why_known) == (drawn.set, drawn.answer, drawn.why_known)
        assert "1. agent: Hi [name], what else?" in pair.person_text
        title, place = pair.posting_text.splitlines()[-2:]
        assert title == f"Title: {drawn.title}"
        assert place == f"Location: {drawn.city or 'Remote, India'}"


# --- the whole way, in a temporary folder with invented answers ---


@pytest.fixture
def config(tmp_path: Path) -> Settings:
    for name in ("prompts", "data"):
        (tmp_path / name).symlink_to(SETTINGS.root / name)
    (tmp_path / "evals").mkdir()
    for name in ("truth", "planted_tables.yaml", "fit_policy.md"):
        (tmp_path / "evals" / name).symlink_to(SETTINGS.root / "evals" / name)
    return replace(SETTINGS, root=tmp_path)


def answer_all(config: Settings, ids: list[str], spoil: str | None = None) -> None:
    by_key = {freeze_planted.job_key(job): job for job in JOBS}
    config.answers.mkdir(parents=True, exist_ok=True)
    for pack_id in ids:
        mapping = json.loads((config.packs / f"{pack_id}.map.json").read_text("utf-8"))
        answers = {}
        for item_id, place in mapping["items"].items():
            job = by_key[place["key"]]
            answers[item_id] = written(job).row()
            if freeze_planted.job_name(job) == spoil:
                answers[item_id]["posting_text"] += " We also hire in Kolkata."
        content = {
            "pack_id": pack_id,
            "agent_run_id": mapping["agent_run_id"],
            "answers": answers,
        }
        (config.answers / f"{pack_id}.json").write_text(canonical_json(content), "utf-8")


def test_from_briefs_to_judge_packs(config: Settings) -> None:
    items = [job.item for job in JOBS]
    ids = packs.export(config, "write_planted", items, "write_planted@1")
    answer_all(config, ids, spoil="k007")
    [line] = freeze_planted.check(config)
    assert "k007" in line and "Kolkata" in line
    assert len(freeze_planted.freeze(config)) == 176  # nothing imported yet
    answer_all(config, ids)
    assert freeze_planted.check(config) == []
    report = packs.import_answers(config, "write_planted", "2026-12-25")
    assert (report.accepted, report.rejected) == (176, [])
    assert freeze_planted.freeze(config) == [] == freeze_planted.freeze(config)

    work = judge_items.planted_work(config)
    plan = packs.plan(config, "judge_fit", work.items, "judge_fit@1")
    assert [(g.group, g.items, g.within_cap) for g in plan.groups] == [(1, 160, 160)]
    assert plan.packs == 16
    for pack_id in packs.export(config, "judge_fit", work.items, "judge_fit@1"):
        pack = json.loads((config.packs / f"{pack_id}.json").read_text("utf-8"))
        assert set(pack["shared_blocks"]) == {"person_text", "fit_policy"}
        assert len(pack["items"]) == 10
        assert all(set(item["blocks"]) == {"posting_text"} for item in pack["items"])

    (config.root / "evals" / "planted.jsonl").write_text("{}\n", "utf-8")
    assert "frozen" in freeze_planted.freeze(config)[0]


# --- the committed file ---


def test_the_committed_pairs() -> None:
    path = SETTINGS.root / freeze_planted.PLANTED
    if not path.exists():
        pytest.skip("evals/planted.jsonl is not there yet: the planted-writer packs are open")
    rows = read_jsonl(path)
    pairs = [PlantedPair.model_validate(row) for row in rows]
    drawn = {p.pair_id: p for p in planted.design(SETTINGS).postings}
    assert [pair.pair_id for pair in pairs] == sorted(drawn)
    for pair in pairs:
        known = drawn[pair.pair_id]
        assert (pair.set, pair.answer, pair.why_known) == (known.set, known.answer, known.why_known)
    assert not CANARY_PATTERN.search(path.read_text("utf-8"))
    listed = subprocess.run(
        ["git", "ls-files", str(freeze_planted.PLANTED)],
        cwd=SETTINGS.root, capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert listed.stdout, "evals/planted.jsonl is not committed"
