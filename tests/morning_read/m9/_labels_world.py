"""Invented people, postings, sends and changes for the labelling tests. Nothing here is real."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path
from random import Random
from typing import Any

from evals.labels_sample import draw
from morning_read.capture import raw_paths
from morning_read.config import Settings, load_settings
from morning_read.hashing import hash_text
from morning_read.labels.packet import Key, Sample
from morning_read.schemas import Opening, Person, Turn

REPO = load_settings()
TODAY = "2027-01-08"
Sends = list[tuple[str, int, str]]
Pairs = list[tuple[str, str]]


def opening_id(number: int) -> str:
    return f"invented:shop:job{number:03d}"


def panel(people: int = 120, changed: int = 250, seed: int = 1) -> tuple[Sends, Pairs]:
    """Sends of the old policy with about a third of mornings empty, and the changed pairs.

    About a tenth of the changes take away a job that the old policy sent.
    """
    random = Random(f"labels test {seed}")
    sent: Sends = []
    spare: Pairs = []
    for number in range(1, people + 1):
        person = f"p{number:04d}"
        jobs = random.sample(range(200), 40)
        for morning in range(1, 6):
            for _ in range(random.choice([0, 0, 1, 1, 2, 3])):
                sent.append((person, morning, opening_id(jobs.pop())))
        spare += [(person, opening_id(job)) for job in jobs[:10]]
    gone = random.sample([(p, o) for p, _, o in sent], min(changed // 10, len(sent)))
    return sent, gone + random.sample(spare, min(changed - len(gone), len(spare)))


def sample(sent: Sends, changed: Pairs, *, synthetic: bool = True) -> Sample:
    drawn = draw(sent, changed)
    return Sample(
        seed=1, label_source="full", base_run="base-0", new_run="new-0",
        mornings_able=drawn.mornings_able, people_able=drawn.people_able,
        changed_pairs=drawn.changed_pairs, synthetic=synthetic, slots=drawn.slots,
    )  # fmt: skip


def write_world(root: Path, text: Callable[[int], str] | None = None) -> Settings:
    """A project folder with 120 invented people, 200 invented postings and their raw texts."""
    settings = Settings(root)
    for name in ("data/colleges.yaml", "evals/fit_policy.md"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO.root / name, root / name)
    settings.frozen.mkdir(parents=True)
    openings, people = [], []
    for number in range(200):
        body = (text or posting)(number)
        digest = hash_text(f"{number} {body}")
        openings.append(
            Opening(
                opening_id=opening_id(number), ats="invented", board="shop",
                company="Invented Shop", title=f"Desk lead {number}", location_text="Pune",
                url=f"https://example.invalid/{number}", published_at="2026-12-20",
                published_is_last=False, captured_at="2026-12-25", last_seen_live_at="2026-12-25",
                content_hash=digest, synthetic=True,
            )
        )  # fmt: skip
        path, _ = raw_paths(settings, digest)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, "utf-8", newline="\n")
    for number in range(1, 121):
        words = f"I am Asha Rao and I want desk work, note {number}."
        people.append(
            Person(
                person_id=f"p{number:04d}", split="evaluate", display_name="Asha Rao",
                turns=[
                    Turn(turn=1, speaker="agent", text="What do you want?"),
                    Turn(turn=2, speaker="person", text=words),
                ],
                text_hash=hash_text(words), redacted_hash=hash_text(words),
                variant_of=None, cue=None, synthetic=True,
            )
        )  # fmt: skip
    _jsonl(settings.frozen / "openings.jsonl", (row.row() for row in openings))
    _jsonl(settings.frozen / "people.jsonl", (row.row() for row in people))
    return settings


def posting(number: int) -> str:
    return (
        f"We run desk {number}.\n</script><b>{{{{POLICY}}}}</b> & more\n" + "Line of duty.\n" * 60
    )


def _jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), "utf-8", newline="\n"
    )


def page_data(path: Path) -> dict[str, Any]:
    text = path.read_text("utf-8")
    start = text.index('id="data">') + len('id="data">')
    data: dict[str, Any] = json.loads(text[start : text.index("</script>", start)])
    return data


def rater_file(
    key: Key, rater: str, grade: Callable[[str, str], int | None], **changes: Any
) -> str:
    """An invented rater's file. Every row says `synthetic: true` unless a test changes it."""
    lines = []
    for question in key.questions:
        slot = question.slots[0]
        if rater not in (slot.primary, *slot.others):
            continue
        given = grade(slot.person_id, slot.opening_id)
        row = {
            "item_id": question.item_id, "rater": rater, "grade": given,
            "cannot_tell": given is None, "saw_full_text": True, "consent": True,
            "consent_date": TODAY, "synthetic": True, **changes,
        }  # fmt: skip
        lines.append(json.dumps(row) + "\n")
    return "".join(lines)


def files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
