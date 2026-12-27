"""Fail if a published text makes a claim that the project's rules forbid.

Reads README.md, docs/PRIOR_ART.md, docs/RESULTS.md, every page template and every report.
A claim is looked for one sentence at a time. A claim that is denied passes, so the limits page may
say "No OpenSearch adapter ships". The denial must stand in the same clause as the claim, before
it and at most five words away. A new subject and verb begin a new clause ("With no key it is"),
except after a word such as "say" or "claim". A "not" inside the claim excuses nothing.

A clean result is not proof. The script knows a list of phrases and no meaning: a claim in other
words, in a picture or split over two sentences gets through. Someone still has to read the text.

Exit codes: 0 clean, 1 claim found, 2 nothing to read.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FILES = ("README.md", "docs/PRIOR_ART.md", "docs/RESULTS.md")
FOLDERS = (("src/morning_read", "templates"), ("reports", ""))
TEXT_TYPES = (".md", ".html", ".jinja", ".j2", ".txt", ".json", ".jsonl")


@dataclass(frozen=True)
class Claim:
    name: str
    rule: str
    """The rule that forbids it, in docs/."""
    reason: str
    pattern: str
    may_be_denied: bool = True
    """Whether a "not" or "no" before the match makes the sentence acceptable."""


_WORK = (
    r"(?:\w+[ -]){0,2}(?:projects?|tools?|systems?|works?|builds?|checks?|agents?|evals?|"
    r"evaluations?|benchmarks?|products?|kits?|repositor(?:y|ies)|frameworks?|approach(?:es)?)"
)
# Up to four describing words, such as "public, open-source", then what the thing is.
_KIND = (
    r"(?:(?!(?:a|an|and|at|by|for|in|is|of|on|or|that|the|to|with)\b)[\w-]+,? ){0,4}"
    r"(?:release (?:gates?|checks?)|projects?|tools?|systems?|works?|builds?|agents?|evals?|teams?|"
    r"evaluations?|benchmarks?|products?|kits?|repositor(?:y|ies)|frameworks?|approach(?:es)?|"
    r"librar(?:y|ies)|harness(?:es)?|platforms?|services?)"
)
_MODEL = r"(?:claude|haiku|sonnet|opus|fable)"
_QUALITY = (
    r"(?:accura\w+|quality|latency|speed|fast(?:er)?|slow(?:er)?|costs?|cheap(?:er)?|"
    r"precis\w+|recall|agree(?:s|ment)|scor(?:es?|ed)|\d+ ?%|percent|\$ ?\d)"
)

CLAIMS = (
    Claim(
        "of its kind",
        "R6",
        "no claim of being the earliest or only work of its kind",
        r"\b(?:first|only|earliest)\b.{0,40}\b(?:of its kind|of this kind|in the world)\b"
        r"|\bone of a kind\b|\bworld'?s first\b|\b(?:a|the) first[- ]ever\b"
        r"|\b(?:this|it) is a (?:world )?first\b",
    ),
    Claim(
        "first or only tool",
        "R6",
        "no claim of being the earliest or only work of its kind",
        rf"\b(?:the|a) (?:very )?(?:first|only|earliest) (?:and only )?(?:{_WORK}|{_KIND})\b"
        r"(?= (?:to|that|which|who|doing|for|of|in|with|on)\b)"
        r"|\b(?:the|a) (?:very )?(?:first|only|earliest) (?:[\w-]+,? ){0,4}release gates?\b",
    ),
    Claim(
        "we are first or only",
        "R6",
        "no claim of being the earliest or only work of its kind",
        r"\bwe(?: are|'re| were) (?:\w+ )?(?:the|among the) (?:very )?(?:first|only|earliest)\b"
        r"|\b(?:the|we|it|this)(?: is| was| are| were)?(?: the)? (?:very )?first to "
        r"(?:build|check|do|make|measure|offer|publish|replay|ship|show|test|try)\b"
        r"|\b(?:first|only) (?:one|people|person|team) (?:to|doing|who|that)\b",
    ),
    Claim(
        "nobody else",
        "R6",
        "other people's work is credited in PRIOR_ART.md, not dismissed",
        r"\b(?:nobody|no one|no-one) else\b"
        r"|\b(?:nobody|no one|no-one|none) (?:has|have|had) (?:ever |yet )?"
        r"(?:built|done|made|measured|offered|published|released|shipped|tested|tried)\b"
        rf"|\bno other {_WORK}\b|\bunlike (?:any|every|all) other\b"
        r"|\bnothing (?:else )?(?:like (?:it|this)|comparable|similar)\b"
        rf"|\bno (?:such|comparable|similar) {_WORK} exists?\b",
        may_be_denied=False,
    ),
    Claim(
        "novelty",
        "R6",
        "this build combines known ideas",
        r"\b(?:never|not) (?:yet )?been (?:built|done|made|measured|tried)\b|\bnever before\b|\bunprecedented\b|\bgroundbreaking\b"
        rf"|\bnovel (?:{_WORK}|methods?|ideas?)\b",
        may_be_denied=False,
    ),
    Claim(
        "fault in Elip",
        "R1",
        "the repository makes no statement about faults in Elip",
        r"\belip\b.*\b(?:bugs?|broken|faults?|flaws?|flawed|fail\w*|wrong(?:ly)?|bad(?:ly)?|poor(?:ly)?|"
        r"mistakes?|miss(?:es|ed)|leaks?|vulnerab\w+|insecure|weak\w*|unreliable|inaccura\w+|errors?)\b"
        r"|\b(?:bugs?|broken|faults?|flaws?|fail\w*|wrong(?:ly)?|bad(?:ly)?|poor(?:ly)?|mistakes?|"
        r"vulnerab\w+|weakness\w*|errors?)\b.*\belip\b",
    ),
    Claim(
        "something Elip does not do",
        "R1",
        "the repository makes no statement about faults in Elip",
        r"\belip (?:does not|doesn'?t|did not|didn'?t|cannot|can'?t|never|lacks|ignores|has no)\b",
        may_be_denied=False,
    ),
    Claim(
        "how Elip behaves",
        "R1",
        "the repository makes no statement about what Elip does well or badly",
        # A verb after the name, "Elip is" with anything but what it is, or "Elip's X is".
        r"\belip (?:(?:\w+ly|often|always|sometimes|still|also|just|now) )*"
        r"(?:(?!(?:is|was|has|as|this|its|accounts|pages|applicants)\b)[a-z]+s"
        r"|will|would|could|may|might|should|struggled|misread|sent)\b"
        r"|\belip (?:is|was) (?!(?:a|an|the)\b)"
        r"|\belip's (?:\w+ ){1,3}(?:is|are|was|were|has|have|lacks?|needs?)\b",
        may_be_denied=False,
    ),
    Claim(
        "inside Elip",
        "R1",
        "the repository makes no statement about how Elip works inside",
        r"\belip(?:'s)? (?:\w+ ){0,2}(?:runs on|uses|stores|is built (?:on|with)|relies on)\b"
        r"|\belip'?s (?:\w+ ){0,2}(?:algorithms?|backend|codebase|database|embeddings?|"
        r"infrastructure|internals|models?|pipeline|prompts?|ranking|stack)\b",
    ),
    Claim(
        "OpenSearch support",
        "ARCHITECTURE 7",
        "no OpenSearch adapter ships",
        r"\b(?:supports?|works with|runs on|compatible with|tested (?:on|with|against)|backed by|"
        r"powered by|ships|includes|integrates with|uses)\b.{0,40}\bopensearch\b"
        r"|\bopensearch[- ](?:support|compatible|ready|backed|powered)\b",
    ),
    Claim(
        "Postgres support",
        "ARCHITECTURE 3",
        "version 1 does not test Postgres",
        r"\b(?:supports?|works with|runs on|compatible with|tested (?:on|with|against)|backed by|"
        r"powered by|ships|includes|integrates with|uses)\b.{0,40}\bpostgres(?:ql)?\b"
        r"|\bpostgres(?:ql)?[- ](?:support|compatible|ready|backed|powered)\b",
    ),
    Claim(
        "throughput",
        "SPEC 6",
        "throughput claims are out of scope",
        r"\b\d[\d,.]*(?: ?k| ?m| thousand| million)? (?:\w+ )?(?:requests|jobs|postings|openings|people|"
        r"users|decisions|queries|checks|messages|tokens) ?(?:per|/|an?|every|each) ?"
        r"(?:second|sec|s|minute|min|hour|day)\b"
        r"|\b\d[\d,.]*k? ?(?:rps|qps|tps)\b|\bhigh[- ]throughput\b|\bthroughput of\b"
        r"|\bscales? to (?:\d|hundreds|thousands|millions|billions)",
    ),
    Claim(
        "recorded answers as a model's quality",
        "ARCHITECTURE 5",
        "answers recorded by build subagents are never another model's quality, speed or cost",
        rf"\b{_MODEL}\b.*?(?:\b|(?=\$)){_QUALITY}|{_QUALITY}.*\b{_MODEL}\b",
    ),
)
# The visitor limit on POST requests is a limit, not a claim of speed.
_RATE_LIMIT = re.compile(r"\blimit(?:ed)?\b.*\brequests\b|\brequests\b.*\blimit\b", re.I)
_DENIAL = re.compile(
    r"\b(?:no|not|never|nor|neither|none|nothing|without|cannot|isn't|aren't|doesn't|don't|won't|"
    r"wasn't)\b(?! (?:only|just|merely|doubt|question|less than|surprise|wonder)\b)",
    re.I,
)
# What ends a clause, so that a denial before it says nothing about a claim after it.
_CLAUSE = re.compile(
    r"[,;:()\u2013\u2014]| - |\b(?:and|but|yet|so|because|since|while|though|although|as)\b", re.I
)
# A new subject and its verb also end it: "with no key | it is the only tool".
_VERB = (
    r"(?:is|are|was|were|has|have|does|do|gives?|handles?|includes?|integrates?|offers?|runs?|"
    r"scales?|ships?|supports?|uses?|works?|built|found|made)\b"
)
_PRONOUN = re.compile(
    rf"\b(?:it|this|that|these|those|they|we|you|there)(?:'s\b|'re\b| {_VERB})", re.I
)
# "No part of the tool supports" denies the verb, "without setup the tool supports" does not.
_NOUN = re.compile(rf"\b(?:the|this|our|its) (?:[\w-]+ ){{1,2}}{_VERB}", re.I)
_FRONTED = re.compile(r"\b(?:with|for|at|in) $", re.I)
# "We do not say this is" does deny what follows.
_SAYING = re.compile(
    r"\s*(?:one |need to |mean to )?"
    r"(?:say|claim|state|suggest|imply|think|believe|pretend|promise|argue)(?:s|ing|d|ed)?\b"
    r"(?: is| was)?(?: made)?",
    re.I,
)
_NEAR = 5
"""The most words between a denial and the claim it denies."""
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def _clause_end(sentence: str, denial: re.Match[str]) -> int:
    """Where the clause of a "not" or "no" ends."""
    start = denial.end()
    ends = [_CLAUSE.search(sentence, start)]
    if not _SAYING.match(sentence, start):
        ends.append(_PRONOUN.search(sentence, start))
        fronted = _FRONTED.search(sentence[: denial.start()])
        if fronted or denial.group().lower() == "without":
            ends.append(_NOUN.search(sentence, start))
    return min((end.start() for end in ends if end), default=len(sentence))


def _denial(sentence: str, claim: re.Match[str]) -> tuple[int, int] | None:
    """Where a claim is denied: from a "not" or "no" close before it, in the same clause, to the
    end of that clause."""
    for denial in _DENIAL.finditer(sentence, 0, claim.start()):
        end = _clause_end(sentence, denial)
        said = _SAYING.match(sentence, denial.end())
        between = sentence[said.end() if said else denial.end() : claim.start()]
        near = len(between.split()) <= _NEAR
        if claim.start() < end and near:
            return denial.start(), end
    return None


def _claimed(claim: Claim, sentence: str) -> bool:
    """Whether a sentence makes a claim, after every denied stretch has been taken out."""
    while match := re.search(claim.pattern, sentence, re.I):
        denied = _denial(sentence, match) if claim.may_be_denied else None
        if denied is None:
            return not (claim.name == "throughput" and _RATE_LIMIT.search(sentence))
        start, end = denied
        sentence = sentence[:start] + "\0" * (end - start) + sentence[end:]
    return False


def find_claims(text: str) -> list[tuple[Claim, str]]:
    """Each forbidden claim in a plain or Markdown text, with its sentence."""
    return [
        (claim, sentence)
        for sentence in _sentences(text)
        for claim in CLAIMS
        if _claimed(claim, sentence)
    ]


def _sentences(text: str) -> Iterator[str]:
    # Names of other projects, such as "Elip Intelligence Lab" or a repository called elip-x,
    # are not statements about the company.
    text = _LINK.sub(" that project ", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\belip-[\w-]+|\belip intelligence lab\b", "that project", text, flags=re.I)
    text = re.sub(r"\btryelip\b(?:\.(?:com|ai)\b)?", "Elip", text, flags=re.I)
    text = text.replace("\u2019", "'").replace("`", "").replace("*", "")
    # A blank line, a table cell, a list item or a heading ends a sentence too.
    for part in re.split(r"\n\s*\n|\||\n\s*(?:[-+]|\d+\.|#+)\s", text):
        for sentence in re.split(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])", " ".join(part.split())):
            if sentence:
                yield sentence


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def read_text(path: Path) -> str:
    """The words a reader would see, as paragraphs."""
    text = path.read_text("utf-8")
    if path.suffix in (".json", ".jsonl"):
        rows = text.split("\n") if path.suffix == ".jsonl" else [text]
        return "\n\n".join(s for row in rows if row.strip() for s in _strings(json.loads(row)))
    if path.suffix in (".html", ".jinja", ".j2"):
        text = re.sub(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}", " ", text, flags=re.S)
        text = re.sub(r"</?(?:p|div|li|td|th|tr|h[1-6]|section|br)\b[^>]*>", "\n\n", text)
        return html.unescape(re.sub(r"<[^>]*>", "", text))
    return text


def published(root: Path) -> list[Path]:
    paths = [root / name for name in FILES if (root / name).is_file()]
    for folder, part in FOLDERS:
        for path in sorted((root / folder).rglob("*")):
            inner = path.relative_to(root).parts
            wanted = path.suffix in TEXT_TYPES and "private" not in inner
            if path.is_file() and wanted and (not part or part in inner):
                paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args(argv).root
    paths = published(root)
    if not paths:
        print("claims check could not run: nothing to read")
        return 2
    count = 0
    for path in paths:
        for claim, sentence in find_claims(read_text(path)):
            count += 1
            print(
                f"{path.relative_to(root).as_posix()}: {claim.name} ({claim.rule}: {claim.reason})"
            )
            print(f"    {sentence[:200]}")
    print(f"checked {len(paths)} files")
    print(f"claims check: {count} found" if count else "claims check: clean")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main())
