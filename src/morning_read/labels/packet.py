"""The rater packet: one offline page for each rater, and a key that only the owner keeps.

    work/labels/sample.json              the 240 slots, written by the sampler
    work/labels/owner_only/key.json      which question stands for which slots
    work/labels/for_raters/r1.html ...   what each rater gets

A page holds the person's words, the full posting text and the grading policy. It holds no
grade, no policy id and no decision, and also not which sample a pair is in, its chance of being
drawn, or who else grades it, because each of those would say why the pair was chosen. All of
that stays in the key, and the import puts it back.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from random import Random
from typing import Annotated, Any, Final, Literal, Self

from pydantic import Field, model_validator

from morning_read.capture import raw_text, removed_ids
from morning_read.config import SEED, Settings
from morning_read.corpus import read_openings
from morning_read.fields.read import Posting
from morning_read.hashing import hash_text
from morning_read.model_client import read_jsonl, write_file
from morning_read.schemas import (
    CANARY_PATTERN,
    Count,
    Morning,
    OpeningId,
    Person,
    PersonId,
    Record,
    Text,
)
from morning_read.text import load_colleges, person_text

RATERS: Final = ("r1", "r2", "r3")
PLANNED: Final = 240
"""Label slots in EVAL_PLAN section 2.4."""
Rater = Literal["r1", "r2", "r3"]

POLICY: Final = Path("evals") / "fit_policy.md"
TEMPLATE: Final = Path(__file__).with_name("templates") / "page.html"
FAST, CAREFUL = 450, 230
"""Words a minute when skimming and when reading, for the expected time on the consent sheet."""
SECONDS_PER_GRADE: Final = 15


class Slot(Record):
    """One of the label slots, with its place in the design. Owner only."""

    slot_id: Text
    sample: Literal["H1", "H2"]
    morning: Morning | None
    person_id: PersonId
    opening_id: OpeningId
    inclusion_prob: Annotated[float, Field(gt=0, le=1)]
    """For H1, of the whole morning. For H2, of the pair."""
    primary: Rater
    others: list[Rater]
    """The two other raters if the pair is graded three times, else empty."""

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.morning is None) != (self.sample == "H2"):
            raise ValueError("morning is set for H1 and null for H2")
        if self.others and sorted([self.primary, *self.others]) != list(RATERS):
            raise ValueError("a pair is graded by one rater or by all three")
        return self


class Sample(Record):
    """`work/labels/sample.json`."""

    seed: int
    label_source: Text
    """Labels behind the threshold that decided which jobs count as sent."""
    base_run: Text
    new_run: Text
    """The runs the slots were drawn from. Estimates must use the same two."""
    mornings_able: Count
    people_able: Count
    changed_pairs: Count
    synthetic: bool
    """Drawn from invented people and postings. Its pages can only make rows the import refuses."""
    slots: list[Slot]


class Question(Record):
    """One pair as raters meet it, and the slots its grade fills."""

    item_id: Text
    slots: list[Slot]


class Key(Record):
    """`work/labels/owner_only/key.json`."""

    synthetic: bool
    questions: list[Question]


@dataclass(frozen=True)
class Exported:
    pages: Mapping[str, Path]
    pairs: Mapping[str, int]
    """Pairs on each rater's page."""
    hours: Mapping[str, tuple[int, int]]
    slots: int
    without_text: int
    """Slots left out because the full posting text is not on this disk."""


def folder(settings: Settings) -> Path:
    return settings.work / "labels"


def sample_path(settings: Settings) -> Path:
    return folder(settings) / "sample.json"


def key_path(settings: Settings) -> Path:
    return folder(settings) / "owner_only" / "key.json"


def page_path(settings: Settings, rater: str) -> Path:
    return folder(settings) / "for_raters" / f"{rater}.html"


def write_json(path: Path, record: Record) -> None:
    write_file(path, json.dumps(record.row(), indent=1, sort_keys=True, ensure_ascii=False) + "\n")


def write_sample(settings: Settings, sample: Sample) -> Path:
    """Store the draw. Refused once a packet exists, whose grades would no longer fit."""
    _no_packet_yet(settings)
    path = sample_path(settings)
    write_json(path, sample)
    return path


def _no_packet_yet(settings: Settings) -> None:
    if key_path(settings).exists():
        raise ValueError(
            f"{key_path(settings)} exists, so pages may already be with raters. Move the folder "
            f"{folder(settings)} away first if you really want to start again"
        )


def read_key(settings: Settings) -> Key:
    path = key_path(settings)
    if not path.is_file():
        raise ValueError(f"{path} does not exist; run `mr labels export` on this computer first")
    return Key.model_validate_json(path.read_text("utf-8"))


def export(settings: Settings, *, payment: str, allow_missing: bool = False) -> Exported:
    """Write one page per rater and the owner's key.

    `payment` is the owner's own sentence for the consent sheet: whether the work is paid.
    """
    _no_packet_yet(settings)
    if not payment.strip():
        raise ValueError("say whether the raters are paid, for example 'This is not paid.'")
    path = sample_path(settings)
    if not path.is_file():
        raise ValueError(
            f"{path} does not exist. The slots are drawn from the first scored run of the 120 "
            "evaluation people; see docs/HANDOVER.md"
        )
    sample = Sample.model_validate_json(path.read_text("utf-8"))
    people = _people(settings)
    postings = _postings(settings)
    policy = (settings.root / POLICY).read_text("utf-8").strip()

    removed = removed_ids(settings)
    pairs: dict[tuple[str, str], list[Slot]] = {}
    without_text: list[Slot] = []
    for slot in sample.slots:
        if slot.opening_id in postings and slot.opening_id not in removed:
            pairs.setdefault((slot.person_id, slot.opening_id), []).append(slot)
        else:
            without_text.append(slot)
    if without_text and not allow_missing:
        raise ValueError(
            f"the full text is missing for {len(without_text)} of {len(sample.slots)} slots, such "
            f"as {without_text[0].opening_id}. Run `mr refetch`, or use --allow-missing to leave "
            "them without a label"
        )

    questions: dict[str, list[tuple[str, str, str]]] = {rater: [] for rater in RATERS}
    key = []
    for (person_id, opening_id), slots in sorted(pairs.items()):
        if len({(slot.primary, tuple(slot.others)) for slot in slots}) > 1:
            raise ValueError(f"{person_id} and {opening_id} have two different primary raters")
        parts = [person_id, opening_id, people[person_id], postings[opening_id].block, policy]
        item_id = "q" + hash_text("\x1f".join(parts)).removeprefix("sha256:")[:12]
        key.append(Question(item_id=item_id, slots=slots))
        for rater in (slots[0].primary, *slots[0].others):
            questions[rater].append((person_id, opening_id, item_id))

    pages: dict[str, str] = {}
    hours: dict[str, tuple[int, int]] = {}
    for name, asked in questions.items():
        groups = _groups(asked, people, postings, name)
        hours[name] = _hours(groups)
        page = _page(name, groups, policy, payment.strip(), hours[name], sample.synthetic)
        if CANARY_PATTERN.search(page):
            raise ValueError(f"the page of {name} holds a canary token; nothing was exported")
        pages[name] = page
    for name, page in pages.items():
        write_file(page_path(settings, name), page)
    write_json(key_path(settings), Key(synthetic=sample.synthetic, questions=key))
    return Exported(
        {rater: page_path(settings, rater) for rater in RATERS},
        {rater: len(asked) for rater, asked in questions.items()},
        hours,
        len(sample.slots),
        len(without_text),
    )


def _people(settings: Settings) -> dict[str, str]:
    """Each person's words, redacted exactly as the judge gets them."""
    colleges = load_colleges(settings.data / "colleges.yaml")
    rows = [Person.model_validate(row) for row in read_jsonl(settings.frozen / "people.jsonl")]
    return {row.person_id: person_text(row.turns, row.display_name, colleges) for row in rows}


def _postings(settings: Settings) -> dict[str, Posting]:
    """The postings whose full text is on this disk, by opening."""
    found = {}
    for opening in read_openings(settings):
        text = raw_text(opening.content_hash, settings)
        if text is not None:
            found[opening.opening_id] = Posting(
                opening.content_hash, text, opening.title, opening.location_text
            )
    return found


Group = dict[str, Any]


def _groups(
    asked: list[tuple[str, str, str]],
    people: Mapping[str, str],
    postings: Mapping[str, Posting],
    rater: str,
) -> list[Group]:
    """All postings of one person together, so their words are read once. Both orders are random."""
    random = Random(f"{SEED} labels order {rater}")
    of_person: dict[str, list[dict[str, str]]] = {}
    for person_id, opening_id, item_id in sorted(asked):
        posting = postings[opening_id]
        # The hash lets `mr remove` find pages that still hold a posting its employer withdrew.
        item = {"id": item_id, "posting": posting.block, "hash": posting.content_hash}
        of_person.setdefault(person_id, []).append(item)
    groups = [
        {"person": people[person_id], "items": of_person[person_id]} for person_id in of_person
    ]
    random.shuffle(groups)
    for group in groups:
        random.shuffle(group["items"])  # type: ignore[arg-type]
    return groups


def _hours(groups: list[Group]) -> tuple[int, int]:
    """Expected hours, from skimming to careful reading, counted on the real texts."""
    words = sum(
        len(group["person"].split()) + sum(len(i["posting"].split()) for i in group["items"])
        for group in groups
    )
    grading = sum(len(group["items"]) for group in groups) * SECONDS_PER_GRADE / 60
    low = max(1, round((words / FAST + grading) / 60))
    return low, max(low + 1, round((words / CAREFUL + grading) / 60))


def _page(
    rater: str,
    groups: list[Group],
    policy: str,
    payment: str,
    hours: tuple[int, int],
    synthetic: bool,
) -> str:
    # "<" is escaped, so that no text can close the script element it stands in.
    data = json.dumps(
        {"rater": rater, "groups": groups, "synthetic": synthetic},
        sort_keys=True,
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    fill = {
        "RATER": html.escape(rater),
        "COUNT": str(sum(len(group["items"]) for group in groups)),
        "HOURS": f"{hours[0]} to {hours[1]} hours",
        "PAYMENT": html.escape(payment),
        "POLICY": policy_html(policy),
        "DATA": data,
    }
    # One pass, so that nothing inside a posting is taken for a placeholder.
    return re.sub(r"\{\{([A-Z]+)\}\}", lambda m: fill[m[1]], TEMPLATE.read_text("utf-8"))


def policy_html(policy: str) -> str:
    """The grading policy, word for word, with its headings, lists and bold text."""

    def inline(text: str) -> str:
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(text))
        return re.sub(r"`(.+?)`", r"<strong>\1</strong>", text)

    out = []
    for block in re.split(r"\n\s*\n", policy.strip()):
        flat = " ".join(line.strip() for line in block.split("\n"))
        heading = re.match(r"(#+) (.+)", flat)
        if heading:
            level = min(len(heading[1]) + 2, 6)
            out.append(f"<h{level}>{inline(heading[2])}</h{level}>")
        elif block.startswith("- "):
            entries = [" ".join(e.split()) for e in re.split(r"(?:^|\n)- ", block) if e.strip()]
            out.append("<ul>" + "".join(f"<li>{inline(e)}</li>" for e in entries) + "</ul>")
        else:
            out.append(f"<p>{inline(flat)}</p>")
    return "\n".join(out)
