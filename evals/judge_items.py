"""What the judge is asked, in which order, and how the answers are found again.

    python -m evals.judge_items planted     # group 1: the 160 planted pairs

`build` is the one way to make judge items. It takes lists of (group, person, opening) and applies
the rules of docs/EVAL_PLAN.md section 2.2: the order of the groups, the cap, no pair twice, no
pair that is plainly bad by code, and the repeats. It never looks at a grade.
"""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, NamedTuple

from evals.freeze_planted import PLANTED
from morning_read.config import SEED, Settings, load_settings
from morning_read.model_client import (
    TASKS,
    fixture_key,
    hash_text,
    read_jsonl,
)
from morning_read.packs import WorkItem, write_items
from morning_read.recordings import RecordingStore
from morning_read.schemas import JudgeGradeStored, PlantedPair

JUDGE_FIT: Final = "judge_fit@1"
POLICY: Final = Path("evals") / "fit_policy.md"

GROUPS: Final[Mapping[int, str]] = {
    1: "planted pairs",
    2: "repeats",
    3: "pairs the checks removed",
    4: "identity-cue swaps",
    5: "evaluation slates under base",
    6: "calibration slates under base",
    7: "evaluation slates under stretch-1y",
    8: "calibration slates under stretch-1y",
    9: "slates under stretch-1y-opt-in",
    10: "slates under pay-unstated-holds",
}
REPEATS: Final = 2
REPEATED_FROM: Final = (5, 6)
SLATES: Final = range(5, 11)
"""Groups made of slates. A pair in them that is plainly bad by code needs no judge."""
REPEAT_COUNT: Final = 100
REPEATS_PER_PERSON: Final = 5
CAP: Final = TASKS["judge_fit"].cap or 4000


class Pair(NamedTuple):
    person_id: str
    opening_id: str


class Asked(NamedTuple):
    """One question to the judge."""

    group: int
    person_id: str
    opening_id: str
    replicate: int = 0


@dataclass(frozen=True)
class PostingText:
    """`content_hash` identifies the posting; `text` is exactly what the judge reads."""

    content_hash: str
    text: str


@dataclass(frozen=True)
class GroupCount:
    group: int
    name: str
    given: int
    """Different pairs in the list for this group."""
    plainly_bad: int
    already: int
    """In an earlier group as well, so not asked again."""
    no_text: int
    """The person's or the posting's text is not on this disk."""
    kept: int
    cut: int
    """Left out because the cap was reached."""


@dataclass(frozen=True)
class JudgeWork:
    asked: list[Asked]
    items: list[WorkItem]
    """One per entry of `asked`, in the same order."""
    counts: list[GroupCount]

    @property
    def cap_bound(self) -> bool:
        return any(row.cut for row in self.counts)

    def table(self) -> str:
        head = f"{'group':44}{'given':>7}{'bad':>6}{'again':>7}{'no text':>9}{'kept':>6}{'cut':>6}"
        rows = [
            f"{row.group:>2} {row.name:41}{row.given:>7}{row.plainly_bad:>6}{row.already:>7}"
            f"{row.no_text:>9}{row.kept:>6}{row.cut:>6}"
            for row in self.counts
        ]
        return "\n".join([head, *rows, f"judged pairs: {len(self.asked)} of at most {CAP}"])


def rank(seed: int, *parts: str) -> str:
    """A place in a random order that does not depend on what else is in the list."""
    return hashlib.sha256("\x1f".join([str(seed), *parts]).encode("utf-8")).hexdigest()


def judge_refs(person: str, posting: PostingText, policy: str) -> dict[str, str]:
    return {
        "person": hash_text(person),
        "posting": posting.content_hash,
        "posting_text": hash_text(posting.text),
        "fit_policy": hash_text(policy),
    }


def build(
    lists: Iterable[tuple[int, str, str]],
    people: Mapping[str, str],
    postings: Mapping[str, PostingText],
    fit_policy: str,
    plainly_bad: Collection[tuple[str, str]] = frozenset(),
    *,
    cap: int = CAP,
    seed: int = SEED,
) -> JudgeWork:
    """Judge items from (group, person id, opening id) rows, in any order.

    Always pass every group known so far, also those already judged: the cap counts them, and
    export leaves out what has an answer. `people` holds redacted texts, the variants with a cue
    under their own ids. Group 2 is drawn here, once groups 5 and 6 are both given.
    """
    given: dict[int, set[Pair]] = {}
    for group, person_id, opening_id in lists:
        if group not in GROUPS or group == REPEATS:
            raise ValueError(f"group {group} cannot be given; groups are 1 and 3 to 10")
        given.setdefault(group, set()).add(Pair(person_id, opening_id))
    missing = [group for group in REPEATED_FROM if group not in given]
    if len(missing) == 1:
        raise ValueError(f"group {missing[0]} is missing: repeats are drawn from both 5 and 6")

    # What each group would hold with no cap.
    counts: dict[int, dict[str, int]] = {}
    wanted: dict[int, list[Pair]] = {}
    seen: set[Pair] = set()
    for group in sorted(given):
        bad = {pair for pair in given[group] if group in SLATES and pair in plainly_bad}
        again = (given[group] - bad) & seen
        rest = given[group] - bad - again
        silent = {p for p in rest if p.person_id not in people or p.opening_id not in postings}
        wanted[group] = sorted(rest - silent, key=lambda pair: rank(seed, "judge", *pair))
        seen |= rest
        counts[group] = {
            "given": len(given[group]),
            "plainly_bad": len(bad),
            "already": len(again),
            "no_text": len(silent),
        }

    # Fill in the order of the table. Room for the repeats is kept before their source is cut.
    reserve = 0 if missing else REPEAT_COUNT
    kept = _fill(wanted, reserve, cap)
    repeats = _repeats(kept, seed)
    if len(repeats) < reserve:
        kept = _fill(wanted, len(repeats), cap)
    if not missing:
        kept[REPEATS] = repeats
        wanted[REPEATS] = repeats
        counts[REPEATS] = {"given": len(repeats), "plainly_bad": 0, "already": 0, "no_text": 0}

    asked = [
        Asked(group, *pair, replicate=int(group == REPEATS))
        for group in sorted(kept)
        for pair in kept[group]
    ]
    # One random order over all groups, so that a pack's order shows nothing.
    asked.sort(key=lambda one: rank(seed, "order", *one[1:3], str(one.replicate)))
    return JudgeWork(
        asked=asked,
        items=[item_of(one, people, postings, fit_policy) for one in asked],
        counts=[
            GroupCount(
                group,
                GROUPS[group],
                **counts[group],
                kept=len(kept[group]),
                cut=len(wanted[group]) - len(kept[group]),
            )
            for group in sorted(counts)
        ],
    )


def _fill(wanted: Mapping[int, list[Pair]], repeats: int, cap: int) -> dict[int, list[Pair]]:
    kept, room = {}, cap
    for group in sorted({*wanted, REPEATS}):
        if group == REPEATS:
            room -= min(room, repeats)
            continue
        kept[group] = wanted[group][:room]
        room -= len(kept[group])
    return kept


def _repeats(kept: Mapping[int, list[Pair]], seed: int) -> list[Pair]:
    """A hundred kept slate pairs to ask twice: people at random, up to five pairs of each.

    Single pairs of a hundred people would need nearly a hundred packs of one posting each,
    which would also look unlike any other pack.
    """
    of_person: dict[str, list[Pair]] = {}
    for group in REPEATED_FROM:
        for pair in kept.get(group, []):
            of_person.setdefault(pair.person_id, []).append(pair)
    order = sorted(of_person, key=lambda person_id: rank(seed, "repeat", person_id))
    ranked = [
        sorted(of_person[person_id], key=lambda pair: rank(seed, "repeat", *pair))
        for person_id in order
    ]
    first = [pair for pairs in ranked for pair in pairs[:REPEATS_PER_PERSON]]
    rest = [pair for pairs in ranked for pair in pairs[REPEATS_PER_PERSON:]]
    return [*first, *rest][:REPEAT_COUNT]


def item_of(
    one: Asked, people: Mapping[str, str], postings: Mapping[str, PostingText], policy: str
) -> WorkItem:
    person, posting = people[one.person_id], postings[one.opening_id]
    return WorkItem(
        {"person_text": person, "posting_text": posting.text, "fit_policy": policy},
        judge_refs(person, posting, policy),
        replicate=one.replicate,
        group=one.group,
    )


def grades(
    settings: Settings, work: JudgeWork, prompt_version: str = JUDGE_FIT
) -> dict[Asked, JudgeGradeStored | None]:
    """The recorded grade of every question. None where the judge gave no usable answer."""
    store = RecordingStore(settings.fixtures)
    found = {}
    for one, item in zip(work.asked, work.items, strict=True):
        key = fixture_key("judge_fit", prompt_version, item.input_refs, item.replicate)
        row = store.find("judge_fit", key)
        found[one] = None if row is None else JudgeGradeStored.model_validate(row.response)
    return found


# --------------------------------------------------------------------------------------
# Group 1
# --------------------------------------------------------------------------------------


def load_policy(settings: Settings) -> str:
    """The `fit_policy` block. Its hash is part of every key."""
    return (settings.root / POLICY).read_text("utf-8").strip()


def load_planted(settings: Settings) -> list[PlantedPair]:
    return [PlantedPair.model_validate(row) for row in read_jsonl(settings.root / PLANTED)]


def planted_inputs(
    pairs: Sequence[PlantedPair],
) -> tuple[list[tuple[int, str, str]], dict[str, str], dict[str, PostingText]]:
    """Lists, people and postings of group 1, to add to those of the other groups.

    A planted person's id is the hash of their text; a planted opening's id is the pair id.
    """
    lists = [(1, hash_text(pair.person_text), pair.pair_id) for pair in pairs]
    people = {hash_text(pair.person_text): pair.person_text for pair in pairs}
    postings = {
        pair.pair_id: PostingText(hash_text(pair.posting_text), pair.posting_text) for pair in pairs
    }
    return lists, people, postings


def planted_work(settings: Settings) -> JudgeWork:
    return build(*planted_inputs(load_planted(settings)), load_policy(settings))


def main(argv: Sequence[str]) -> int:
    if list(argv) != ["planted"]:
        print(__doc__)
        return 2
    settings = load_settings()
    work = planted_work(settings)
    if not work.items:
        print(f"not ready: {PLANTED} does not exist. Run python -m evals.freeze_planted freeze")
        return 1
    write_items(settings, "judge_fit", work.items)
    print(work.table())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
