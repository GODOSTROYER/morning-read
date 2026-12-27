"""Replay a single shortlist place across two feed snapshots."""

from collections.abc import Mapping

from morning_read.discovery.drift import HYBRID_TEXT, REMOTE_TEXT, Opening, Replay, replay
from morning_read.web.labs import Field, Output

TITLE = "Did remote and hybrid swap?"
INTRO = (
    "See how a job with two office days can become the top remote pick. "
    "Swap the tags, then try changing the office requirements too."
)
FIELDS = (
    Field(
        "change",
        "Feed update",
        "swap",
        (
            ("swap", "Swap tags only"),
            ("policy", "Swap tags and office requirements"),
            ("rename", "Rename the work mode field"),
        ),
    ),
    Field(
        "mode",
        "Work preference",
        "remote",
        (("remote", "Remote only"), ("flexible", "Remote or hybrid")),
    ),
    Field(
        "backup",
        "Another opening",
        "writer",
        (("writer", "Include a remote Writer role"), ("none", "No backup")),
    ),
)


def _decision(key: str, result: Replay) -> str:
    if key in result.review:
        return "Selected, review" if key in result.final else "Review"
    if key in result.replacements:
        return "Refill"
    return "Selected" if key in result.final else "Left out"


def run(values: Mapping[str, str]) -> Output:
    change = values["change"]
    before = [Opening("Editor", "remote", REMOTE_TEXT), Opening("Producer", "hybrid", HYBRID_TEXT)]
    after = [
        Opening("Editor", "hybrid", HYBRID_TEXT if change == "policy" else REMOTE_TEXT),
        Opening("Producer", "remote", REMOTE_TEXT if change == "policy" else HYBRID_TEXT),
    ]
    if values["backup"] == "writer":
        writer = Opening("Writer", "remote", REMOTE_TEXT)
        before.append(writer)
        after.append(writer)
    if change == "rename":
        after = [Opening(job.id, None, job.text) for job in before]

    remote_only = values["mode"] == "remote"
    result = replay(before, after, remote_only=remote_only, limit=1)
    counts = result.after_counts
    if counts == result.before_counts:
        heading = f"Tag counts unchanged at {counts.remote} remote and {counts.hybrid} hybrid"
    else:
        heading = f"{counts.unknown} missing work mode tags"

    summary = [f"Yesterday's pick was {result.previous[0]}."]
    if result.exposed:
        summary.append(f"Tags alone pick {result.exposed[0]} despite required office days.")
    if result.lost:
        summary.append(f"Lost {result.lost[0]} before refill.")
    if result.replacements:
        summary.append(f"Final pick is {result.final[0]}, a backup whose tag matches the ad.")
    elif result.empty:
        summary.append("The slot stays empty.")
    else:
        summary.append(f"Final pick is {result.final[0]}.")

    if result.reversals:
        note = (
            "Both new tags contradict unchanged wording. Check the requirements with the "
            "employer before trusting either tag. The wording could be stale."
        )
    elif result.missing:
        note = "Check the renamed field. Wording alone cannot confirm remote work in this example."
    else:
        note = "Both policies changed with the tags. Confirm the current terms before applying."
    if not remote_only:
        note += " A flexible search keeps the original ranking."

    rows = tuple(
        (
            new.id,
            str(old.tag) if new.tag == old.tag else f"{old.tag} to {new.tag or 'missing'}",
            new.text,
            _decision(new.id, result),
        )
        for old, new in zip(before, after, strict=True)
    )
    return Output(
        heading,
        " ".join(summary),
        ("Role", "Tag change", "Today's wording", "Decision"),
        rows,
        note,
    )
