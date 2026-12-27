"""Replay a proposed Pune exception before and after adding Jaipur."""

from collections.abc import Mapping

from morning_read.discovery.scope import ScopePlan
from morning_read.web.labs import Field, Output

TITLE = "Would hybrid work in Kochi too?"
INTRO = (
    "You want remote work in Pune and Kochi, but a hybrid job in Pune looks good. "
    "Choose where to make an exception, then see what happens when you add Jaipur tomorrow."
)
FIELDS = (
    Field(
        "scope",
        "Where would you accept hybrid work?",
        "local",
        (
            ("local", "Pune only"),
            ("current", "Pune and Kochi only"),
            ("future", "Every city I select, now and later"),
        ),
    ),
    Field(
        "action",
        "What happens to the exception?",
        "pending",
        (
            ("pending", "Leave it pending"),
            ("confirm", "Confirm today"),
            ("undo", "Confirm today, then undo after adding Jaipur"),
        ),
    ),
)


def _answer(allowed: bool) -> str:
    return "Yes" if allowed else "No"


def run(values: Mapping[str, str]) -> Output:
    start = ScopePlan()
    proposal = start.propose(values["scope"])
    action = values["action"]
    if action == "pending":
        today = start
        heading = "Pending · Remote only"
        summary = f"“{proposal.description}” Nothing changes while this proposal is pending."
    elif action == "confirm":
        today = start.confirm(proposal)
        heading = "Confirmed today"
        summary = proposal.description
    elif action == "undo":
        today = start.confirm(proposal)
        heading = "Undone tomorrow"
        summary = f"Undoing “{proposal.description}” keeps Jaipur and restores remote work only."
    else:
        raise ValueError("Choose whether to confirm the exception.")

    preview = proposal if action == "pending" else today
    tomorrow = today.add_city("Jaipur")
    if action == "undo":
        tomorrow = tomorrow.undo()
    elif action == "confirm":
        summary += (
            " Tomorrow's search includes hybrid jobs in Jaipur."
            if tomorrow.allows("Jaipur", "hybrid")
            else " Jaipur stays remote only when you add it tomorrow."
        )
    rows = tuple(
        (
            city,
            _answer(preview.allows(city, "hybrid")) if city in today.cities else "Not selected",
            _answer(tomorrow.allows(city, "hybrid")),
            _answer(tomorrow.allows(city, "remote")),
        )
        for city in tomorrow.cities
    )
    return Output(
        heading,
        summary,
        ("City", "Hybrid today", "Hybrid tomorrow", "Remote tomorrow"),
        rows,
        "The Kochi job is a hypothetical copy of the Pune job. "
        "Only city and work mode are checked. Each run starts fresh.",
    )
