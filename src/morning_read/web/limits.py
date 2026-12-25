"""What the demo says about its own limits. The sentences are about how it is built. Results and the
state of things come from the published files."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from morning_read.mornings import KNOWN_BIAS
from morning_read.web import evidence, words
from morning_read.web.changes import own_line
from morning_read.web.demo import Demo
from morning_read.web.report import Number, Report, find_metric


@dataclass(frozen=True)
class Card:
    """One thing that is still open. What it says is worked out from the published files."""

    title: str
    state: str
    detail: str
    done: Number | None = None
    planned: Number | None = None
    href: str = "/limits/figures"


def cards(demo: Demo) -> tuple[Card, ...]:
    return (
        _grades(demo.report),
        _hand_check(demo),
        Card(
            "Captured days", f"One, on {words.full_day(demo.capture_date)}",
            "All five mornings are rebuilt from it, so whether a job had closed when it was sent "
            "is not measurable here.",
        ),
        Card(
            "Real hiring outcomes", "Not measured", "Nothing here says who would have been hired."
        ),
    )  # fmt: skip


def _grades(report: Report | None) -> Card:
    title, found = "Grades from people", own_line(report, "human_labels")
    if found is None or found.value is None or found.n is None:
        return Card(title, evidence.NOT_MEASURED, "There is no report in this copy yet.")
    if not found.row.value:
        detail = "No grade has come back yet."
    else:
        # The report says beside each result how many grades were drawn, returned and lost.
        beside = find_metric(report, "bad_morning_rate", "human")
        detail = (beside[1].reason if beside else None) or "No result uses them yet."
    return Card(title, "", detail, found.value, found.n, found.href)


def _hand_check(demo: Demo) -> Card:
    files, line = demo.evidence, own_line(demo.report, "reference_fields_checked")
    title = "Fields checked by a person"
    done = evidence.number(files, evidence.FIELDS, "/checked_by_a_person/checked", "fields")
    planned = evidence.number(files, evidence.FIELDS, "/checked_by_a_person/planned", "fields")
    if done is None or planned is None:
        return Card(title, evidence.NOT_MEASURED, "There is no count in this copy yet.")
    if done.text == "0":
        detail = "The owner's hand check has not been done yet."
    elif done.text != planned.text:
        detail = "The owner's hand check is not finished."
    else:
        detail = "The owner's hand check is complete."
    return Card(title, "", detail, done, planned, line.href if line else "#status")


SECTIONS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    (
        "What the stated risk does not cover",
        (
            "New postings, new employers or new days are not covered.",
            "It promises nothing about any one person or group, or about a changed rule whose "
            "risk limit was not chosen again.",
            "It can be met by sending little. Read it beside the share of places filled.",
        ),
    ),
    (
        "What the change check does not cover",
        (
            "Margins do not add up safely. Several releases could each use the whole margin, so "
            "each one should also be compared with the original rule.",
            "Intervals describe these invented people, not real users.",
            "The interval for the effect as graded by people allows for differences between "
            "people but not between employers. When employers also vary, it contains the real "
            "effect less often than the 95% it is meant to.",
            "Harm that comes from one to three employers cannot trigger the two statistical "
            "rules on bad and good jobs. Only a broken rule, or the rule on empty mornings, can "
            "block it.",
            "The decisions are not random, so the log cannot say how a rule nobody ran would "
            "have done.",
        ),
    ),
    (
        "Grades from people",
        (
            "A grade that never comes back is treated as missing at "
            "random among jobs of its kind, which nobody can check. How many were drawn, returned "
            "and lost will stand beside every result that uses them.",
        ),
    ),
    ("How the mornings are rebuilt", KNOWN_BIAS),
    (
        "The postings",
        (
            "The set was frozen once and is not changed. A few jobs are listed more than once "
            "with nearly the same text, so one person can be sent the same job twice.",
            "Some postings have almost no text, are partly in another language, or say that they "
            "are always open and so may not be one real position.",
            "Every quote was checked to be in the text of its posting. That does not show that it "
            "supports what was read from it.",
            "Few postings state pay. A job that does not is shown with a line that says so.",
        ),
    ),
    (
        "The people",
        (
            "They are invented. Their conversations were written with the instruction to state "
            "every fact, and read by the same kind of model that wrote them. Real people are "
            "vaguer, so the reading scores are higher than real ones would be.",
            "The test of added cues, such as a career break, cannot tell an effect of the cue "
            "from two readers naming skills differently. Its people are few and its rows are not "
            "independent, so its interval is too narrow.",
        ),
    ),
    (
        "How fit is scored",
        (
            "By fixed rules in code, from a sealed description of each invented person. The code "
            "knows limits and facts. It cannot tell whether someone would like a job.",
            "A skill in a posting counts only if it is a name that the invented people could "
            "have. The plan reads more broadly. The table above has the count under each "
            "reading. The broad one measures how far two word lists differ, not a person.",
            "The test pairs for the model judge state their limits more firmly than "
            "ordinary conversations, so the judge may look a little better on them than it is.",
            "The agents that wrote the people and those that read them were kept apart by "
            "instructions and by what they were given. That they stayed blind is a matter of procedure, not proof.",
        ),
    ),
)  # fmt: skip
