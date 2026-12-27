"""Compare two readings of a work preference against the same pair of jobs."""

from collections.abc import Mapping

from morning_read.discovery.hinglish import parse_hybrid
from morning_read.web.labs import Field, Output

TITLE = "Does “nahi” rule out hybrid work?"
INTRO = (
    "Two jobs differ only in where you work. Edit one Hindi-English phrase "
    "to see whether the hybrid job stays on the list."
)
_CHOICES = (("yes", "Yes, include hybrid"), ("no", "No, exclude hybrid"))
FIELDS = (
    Field(
        "phrase",
        "Work preference",
        "Hybrid possible nahi hai",
        hint="Compare “Hybrid possible nahi hai” with “Hybrid se problem nahi hai”. "
        "Then try “Hybrid possible hai” or “Hybrid possible hai if nearby”.",
        limit=120,
    ),
    Field("previous", "Include hybrid jobs before this message?", "yes", _CHOICES),
    Field(
        "answer",
        "If the phrase is unclear, should hybrid jobs be included?",
        "skip",
        (("skip", "Skip and keep the previous choice"), *_CHOICES),
    ),
)


def _row(step: str, include: bool, choice: str = "") -> tuple[str, ...]:
    action = choice or ("Include" if include else "Exclude")
    return step, action, "Shown", "Shown" if include else "Hidden"


def run(values: Mapping[str, str]) -> Output:
    reading = parse_hybrid(values["phrase"])
    previous = values["previous"] == "yes"
    answer = {"yes": True, "no": False, "skip": None}[values["answer"]]
    include = reading.allows_hybrid(previous, answer)
    rows = [_row("Before", previous)]
    if reading.baseline is not None:
        preview, action = {
            "add": (True, "Include"),
            "remove": (False, "Exclude"),
            "none": (previous, "Keep previous"),
        }[reading.baseline]
        if reading.baseline_unread:
            action += " with unread words"
        rows.append(_row("Existing rules (preview)", preview, action))

    heading = "Show both jobs" if include else "Show only the remote job"
    summary = reading.explanation
    if reading.decision == "ask":
        summary += " This example cannot check conditions such as distance."
        rows.append(_row("If skipped", reading.allows_hybrid(previous), "Keep previous"))
        if answer is None:
            heading = "Previous choice kept"
            state = "visible" if include else "hidden"
            summary += f" Skipping keeps your previous choice. The hybrid job stays {state}."
        else:
            rows.append(_row("Your answer", include))
            summary += " Your explicit answer sets the filter."
    else:
        rows.append(_row("Whole phrase", include))
        summary += " The wording is clear, so the follow-up answer has no effect."

    return Output(
        heading,
        summary,
        ("Step", "Hybrid choice", "Remote job", "Hybrid job"),
        tuple(rows),
        "This checks a short list of phrases. Only recognized phrases get a comparison "
        "with the existing rules. That preview never changes the filter.",
    )
