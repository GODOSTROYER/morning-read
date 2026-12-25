"""Check what the writers sent back and freeze it as `evals/planted.jsonl`.

    python -m evals.freeze_planted check     # answers not yet imported: what is wrong
    python -m evals.freeze_planted freeze    # the same for imported answers, then the file

Run `check` before `mr packs import`: an answer can be written again only while its pack is open.
`freeze` writes nothing unless all 16 chats and all 160 postings are there and pass. Nothing here
writes or repairs a text.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from evals.make_people import load_companies
from evals.planted import Person, Posting, Written, writing_jobs
from morning_read.config import Settings, load_settings
from morning_read.fields.read import Posting as Listing
from morning_read.model_client import (
    CANARY_PATTERN,
    FixtureStore,
    canonical_json,
    fixture_key,
    hash_text,
    read_jsonl,
    write_file,
)
from morning_read.prefs.private import is_private
from morning_read.schemas import PlantedPair, Turn, WritePlantedAnswer
from morning_read.text import Cities, canonical_text, load_colleges, person_text

WRITE_PLANTED: Final = "write_planted@1"
PLANTED: Final = Path("evals") / "planted.jsonl"
SHORTEST, LONGEST = 0.6, 1.7
"""Accepted length of a posting, as shares of the length the brief asked for."""
CHAT_WORDS: Final = (70, 450)

# Words that would hand a grader the answer, or show that the text was made to order. "Fit" and
# "match" count only where they say whom the job suits: "two totals do not match" is no leak.
_NOT: Final = r"(?:\b(?:not|never|hardly)|n['\u2019]t) (?:be )?"
_WHOM: Final = (
    r"(?:you|some(?:one|body)|any(?:one|body)|every(?:one|body)|people|persons?|candidates?"
    r"|applicants?|those|juniors?|seniors?|beginners?|(?:a|the) (?:person|candidate|applicant))\b"
)
LEAKS: Final = re.compile(
    rf"{_NOT}(?:an?|the) (?:\w+ )?(?:fit|match)\b"
    rf"|{_NOT}(?:suit|fit) {_WHOM}"
    rf"|{_NOT}(?:suitable|suited|right|ideal|meant) (?:for|to) {_WHOM}"
    r"|\b(?:bad|poor|wrong) (?:fit|match) for\b"
    r"|\b(?:mis-?match|deal-?breaker|careful friend|worth sending|borderline|planted|canary)\b"
    r"|\b(?:invented|fictional|fictitious|made-up|imaginary|synthetic) (?:\w+ )?"
    r"(?:company|person|posting|job|role)\b"
    r"|\b(?:the|this) brief (?:asks|says|states)\b|\bexact_words\b|\bplanted_brief\b"
    r"|\bthis candidate\b",
    re.I,
)
CONTACT: Final = re.compile(r"https?://|\bwww\.|\S@\w+\.\w|\+91|\b\d{10}\b|\b\d{6}\b")
FIELD_NAMES: Final = re.compile(
    r"\b(?:full_time|part_time|data_ml|skills_needed|skills_welcome|facts_stand|also_include)\b"
)
KNOWN_EMPLOYERS: Final = (
    "Google", "Microsoft", "Amazon", "Flipkart", "Infosys", "Wipro", "Accenture", "Swiggy",
    "Zomato", "PhonePe", "Freshworks", "Zoho", "Deloitte", "Capgemini", "Cognizant",
)  # fmt: skip
_NUMBER: Final = (
    r"(?:\d+(?:\.\d+)?|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty)"
)
YEARS: Final = re.compile(
    rf"\b{_NUMBER}\s*\+?\s*(?:(?:-|to|and)\s*{_NUMBER}\s*\+?\s*)?(?:-\s*)?(?:years?|yrs?)\b"
)
PAY: Final = re.compile(r"₹|\blpa\b|\blakhs?\b|\binr\b|\bcrores?\b|\b\d+\s?l\b")
OTHER_MODE: Final[Mapping[str, re.Pattern[str]]] = {
    "onsite": re.compile(r"\bhybrid\b(?! cloud)|\bremote(?:ly)?\b|\b(?:work|working) from home\b"),
    "hybrid": re.compile(
        r"\b(?:fully|100%|entirely) remote\b|\bfive days a week\b|\bremote-first\b"
    ),
    "remote": re.compile(
        r"\bhybrid\b(?! cloud)|\bon-?\s?site\b|\b(?:in|from|at) (?:the|our) office\b"
    ),
}
OTHER_EMPLOYMENT: Final[Mapping[str, re.Pattern[str]]] = {
    "full_time": re.compile(
        r"\binternships?\b|\bpart-time\b|\bfixed-term\b|\bmonth contract\b|\bcontract (?:role|position|job)\b"
    ),
    "contract": re.compile(r"\binternships?\b|\bpart-time\b|\bpermanent (?:role|position|job)\b"),
    "internship": re.compile(r"\bpermanent (?:role|position|job)\b|\bmonth contract\b"),
}


def flat(text: str) -> str:
    """One spelling for the things writers vary without meaning to: case, dashes, spaces, commas."""
    text = unicodedata.normalize("NFC", text).casefold()
    text = re.sub("[\u2010-\u2015\u2212]", "-", text).replace(",", "")
    text = " ".join(text.split())
    return re.sub(r"₹ ", "₹", re.sub(r"(?<=\d) ?- ?(?=[\d₹])", "-", text))


def says(text: str, words: str) -> bool:
    """Whether a text holds these words as whole words, so "5 years" is not found in "15 years"."""
    return bool(re.search(rf"(?<![\w.]){re.escape(flat(words))}(?!\w)", flat(text)))


def _common_problems(text: str, brief: Mapping[str, Any], real: Sequence[str]) -> list[str]:
    problems = [f"not said: {words}" for words in brief["exact_words"] if not says(text, words)]
    if CANARY_PATTERN.search(text):
        problems.append("holds a canary")
    for what, pattern in (("leak", LEAKS), ("contact", CONTACT), ("field name", FIELD_NAMES)):
        found = pattern.search(text)
        if found:
            problems.append(f"{what}: {found.group()}")
    asked = {flat(words) for words in brief["exact_words"]}
    for company in (*real, *KNOWN_EMPLOYERS):
        # A tool may share its maker's name, as "mongodb" does.
        if flat(company) not in asked and re.search(rf"(?<!\w){re.escape(company)}(?!\w)", text):
            problems.append(f"real company: {company}")
    return problems


def _other_years(text: str, said: str) -> list[str]:
    rest = flat(text).replace(flat(said), " ")
    found = {match.strip() for match in YEARS.findall(rest)} - {"1 year"}  # "up to 1 year more"
    return [f"other number of years: {words}" for words in sorted(found)]


def posting_problems(
    posting: Posting, brief: Mapping[str, Any], text: str, cities: Cities, real: Sequence[str]
) -> list[str]:
    """What a posting got wrong, as far as code can tell. Empty when all is well."""
    problems = _common_problems(text, brief, real)
    problems += _other_years(text, brief["experience"])
    places = [mention.place for mention in cities.find(text)]
    named = {place.city for place in places if place.city}
    if posting.city and posting.city not in named:
        problems.append(f"city not said: {posting.city}")
    problems += [f"extra city: {city}" for city in sorted(named - {posting.city or ""})]
    abroad = {place.country for place in places} - {"India", None}
    problems += [f"extra country: {country}" for country in sorted(map(str, abroad))]
    plain = flat(text)
    if brief["pay"] is None and PAY.search(plain):
        problems.append("names pay, and the brief has none")
    for what, table, own in (
        ("way of working", OTHER_MODE, posting.mode),
        ("employment", OTHER_EMPLOYMENT, posting.employment),
    ):
        found = table[own].search(plain)
        if found:
            problems.append(f"other {what}: {found.group()}")
    words, asked = len(text.split()), brief["length_words"]
    if not SHORTEST * asked <= words <= LONGEST * asked:
        problems.append(f"{words} words, asked for {asked}")
    return problems


LINE: Final = re.compile(r"(\d+)\. (agent|person): (\S.*)")


def chat_turns(text: str) -> list[Turn] | None:
    """The turns of a chat written as numbered lines, or None if a line has another form."""
    lines = [LINE.fullmatch(line.strip()) for line in text.strip().splitlines() if line.strip()]
    if not lines or not all(lines):
        return None
    return [
        Turn.model_validate({"turn": int(m[1]), "speaker": m[2], "text": m[3]}) for m in lines if m
    ]


def chat_problems(
    person: Person, brief: Mapping[str, Any], text: str, cities: Cities, real: Sequence[str]
) -> list[str]:
    """What a chat got wrong, as far as code can tell."""
    turns = chat_turns(text)
    if turns is None:
        return ["a line is not of the form '2. person: ...'"]
    said = " ".join(turn.text for turn in turns if turn.speaker == "person")
    problems = _common_problems(said, brief, real)
    problems += [f"agent: {p}" for p in _common_problems(_asked(turns), {"exact_words": []}, real)]
    order = [(n, "agent" if n % 2 else "person") for n in range(1, brief["turns"] + 1)]
    if [(turn.turn, turn.speaker) for turn in turns] != order:
        problems.append(f"turns are not 1 to {brief['turns']}, agent first and then in turn")
    problems += _other_years(said, brief["exact_words"][0])
    named = {mention.place.city for mention in cities.find(said) if mention.place.city}
    problems += [f"city not said: {city}" for city in person.cities if city not in named]
    problems += [f"extra city: {city}" for city in sorted(named - set(person.cities))]
    if person.pay_floor is None and PAY.search(flat(said)):
        problems.append("names pay, and the brief has none")
    if is_private(said):
        problems.append("gives a private reason")
    if any(says(said, part) for part in person.name.split()):
        problems.append("the person says their own name")
    words = len(text.split())
    if not CHAT_WORDS[0] <= words <= CHAT_WORDS[1]:
        problems.append(f"{words} words, expected {CHAT_WORDS[0]} to {CHAT_WORDS[1]}")
    return problems


def _asked(turns: Sequence[Turn]) -> str:
    return " ".join(turn.text for turn in turns if turn.speaker == "agent")


class Checker:
    def __init__(self, settings: Settings) -> None:
        self.cities = Cities.load(settings.data / "cities.yaml")
        self.real = load_companies(settings)

    def problems(self, job: Written, answer: WritePlantedAnswer) -> list[str]:
        if isinstance(job.of, Posting):
            if answer.posting_text is None:
                return ["a chat, but a posting was asked for"]
            return posting_problems(job.of, job.brief, answer.posting_text, self.cities, self.real)
        if answer.person_text is None:
            return ["a posting, but a chat was asked for"]
        return chat_problems(job.of, job.brief, answer.person_text, self.cities, self.real)


# --------------------------------------------------------------------------------------
# The frozen pairs
# --------------------------------------------------------------------------------------


def job_name(job: Written) -> str:
    return job.of.pair_id if isinstance(job.of, Posting) else job.of.key


def job_key(job: Written) -> str:
    return fixture_key("write_planted", WRITE_PLANTED, job.item.input_refs)


def planted_pairs(
    jobs: Sequence[Written], answers: Mapping[str, WritePlantedAnswer], colleges: Sequence[str]
) -> list[PlantedPair]:
    """The pairs in id order. `answers` is by person key and pair id.

    The chat is redacted exactly as for `read_person`. The posting has the two last lines that
    every posting shown to a reader has: its title and place, as a job board lists them.
    """
    chats = {}
    for job in jobs:
        if isinstance(job.of, Person):
            turns = chat_turns(answers[job.of.key].person_text or "")
            assert turns is not None  # checked before
            chats[job.of.key] = person_text(turns, job.of.name, colleges)
    pairs = []
    for job in jobs:
        if isinstance(job.of, Posting):
            text = canonical_text(answers[job.of.pair_id].posting_text or "")
            place = job.of.city or "Remote, India"
            block = Listing(hash_text(text), text, job.of.title, place).block
            pairs.append(
                PlantedPair.model_validate(
                    {
                        "pair_id": job.of.pair_id,
                        "set": job.of.set,
                        "answer": job.of.answer,
                        "person_text": chats[job.of.person.key],
                        "posting_text": block,
                        "why_known": job.of.why_known,
                        "synthetic": True,
                    }
                )
            )
    return sorted(pairs, key=lambda pair: pair.pair_id)


def to_jsonl(pairs: Sequence[PlantedPair]) -> str:
    return "".join(canonical_json(pair.row()) + "\n" for pair in pairs)


# --------------------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------------------


def check(settings: Settings) -> list[str]:
    """Problems in answer files that wait for import, by pack and item."""
    checker, jobs = Checker(settings), {job_key(job): job for job in writing_jobs(settings)}
    lines = []
    for path in sorted(settings.answers.glob("planted-writer-*.json")):
        mapping = json.loads((settings.packs / f"{path.stem}.map.json").read_text("utf-8"))
        try:
            answers = json.loads(path.read_text("utf-8"))["answers"]
        except (ValueError, KeyError, TypeError):
            lines.append(f"{path.stem}: not a complete answer file")
            continue
        for item_id, place in sorted(mapping["items"].items()):
            job = jobs.get(place["key"])
            if job is None:
                continue
            try:
                answer = WritePlantedAnswer.model_validate(answers.get(item_id))
            except ValueError:
                lines.append(f"{path.stem} {item_id} {job_name(job)}: wrong shape or missing")
                continue
            for problem in checker.problems(job, answer):
                lines.append(f"{path.stem} {item_id} {job_name(job)}: {problem}")
    return lines


def freeze(settings: Settings) -> list[str]:
    """Write `evals/planted.jsonl`, or return what stands in the way."""
    checker, store = Checker(settings), FixtureStore(settings.fixtures)
    jobs, answers, lines = writing_jobs(settings), {}, []
    for job in jobs:
        found = store.find("write_planted", job_key(job))
        if found is None:
            lines.append(f"{job_name(job)}: no recorded answer")
            continue
        answer = WritePlantedAnswer.model_validate(found.response)
        answers[job_name(job)] = answer
        lines += [f"{job_name(job)}: {problem}" for problem in checker.problems(job, answer)]
    if lines:
        return lines
    pairs = planted_pairs(jobs, answers, load_colleges(settings.data / "colleges.yaml"))
    path = settings.root / PLANTED
    old = read_jsonl(path)
    if old and old != [pair.row() for pair in pairs]:
        return [f"{PLANTED} exists with other contents. It is frozen and was not replaced."]
    write_file(path, to_jsonl(pairs))
    return []


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("check", "freeze"):
        print(__doc__)
        return 2
    lines = (check if argv[0] == "check" else freeze)(load_settings())
    if lines:
        print("\n".join(lines))
        return 1
    print("no problems found" if argv[0] == "check" else f"{PLANTED}: 160 pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
