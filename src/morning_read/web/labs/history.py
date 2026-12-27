"""Replay a dismissed opening against a remote-only search."""

from collections.abc import Mapping
from dataclasses import replace

from morning_read.discovery.history import Event, replay
from morning_read.web.labs import Field, Output

TITLE = "Why did this job come back?"
INTRO = (
    "You need remote work and dismissed a Support Engineer job at Oak. "
    "Set both terms to Fully remote. Compare a feed outage with Oak reopening the post."
)
_TERMS: dict[str, tuple[str, tuple[str, ...] | None]] = {
    "office": ("Five days a week in the office.", ("required office days",)),
    "remote": ("Fully remote. No office visits.", ()),
    "unknown": ("Work location to be confirmed.", None),
}
_MODES = (("office", "Office required"), ("remote", "Fully remote"))
FIELDS = (
    Field("original", "When you dismissed it", "office", _MODES),
    Field(
        "path",
        "What happened next?",
        "outage",
        (
            ("outage", "The feed went down and came back"),
            ("mirror", "Another board copied the post"),
            ("reopen", "Oak closed and reopened the post"),
            ("sibling", "Oak added a job with the same title"),
        ),
    ),
    Field("latest", "Latest terms", "remote", (*_MODES, ("unknown", "Location unclear"))),
)


def run(values: Mapping[str, str]) -> Output:
    path = values["path"]
    original = Event(
        1, "Oak", "P7", "Oak", "Support Engineer", *_TERMS[values["original"]], dismissed=True
    )
    middle = replace(original, day=2, dismissed=False)
    if path == "outage":
        middle = replace(middle, status="outage", quote="Feed outage.", blockers=None)
    elif path == "reopen":
        middle = replace(middle, status="closed", quote="Applications closed.", blockers=None)
    elif path == "mirror":
        middle = replace(middle, board="Mirror")

    quote, blockers = _TERMS[values["latest"]]
    latest = replace(
        middle,
        day=3,
        post_id="P8" if path == "sibling" else original.post_id,
        status="reopened" if path == "reopen" else "open",
        quote=f"Applications reopened. {quote}" if path == "reopen" else quote,
        blockers=blockers,
    )
    decisions = replay((original, middle, latest))
    last = decisions[-1]
    heading = "Keep this job hidden"
    if last.visible:
        heading = "Show the separate opening" if last.action == "new" else "Show this job again"
    summary = {
        "changed": "Oak now allows fully remote work. The office requirement is gone.",
        "new": "The title matches, but P8 is a different post and allows remote work.",
        "unknown": "Ask Oak whether office visits are required before showing this job.",
        "blocked": "The latest terms require office visits. You need fully remote work.",
        "reopened": "Oak explicitly reopened applications and allows fully remote work.",
        "repeat": "The terms are unchanged. Your dismissal still applies.",
    }.get(last.action, last.reason)
    if last.action == "repeat" and path == "outage":
        summary = "The job has the same terms after the outage. Your dismissal still applies."
    return Output(
        heading,
        summary,
        ("Day", "Source and post", "Evidence", "Decision"),
        tuple(
            (str(d.event.day), f"{d.event.board} {d.event.post_id}", d.event.quote, d.reason)
            for d in decisions
        ),
        "This example trusts Oak's post IDs and checks only remote work. "
        "A feed outage alone proves neither closure nor reopening.",
    )
