"""What the demo says about its own limits. The sentences are about how it is built. Results and the
state of things come from the published files."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from morning_read.mornings import KNOWN_BIAS
from morning_read.web import evidence, names, words
from morning_read.web.changes import own_line
from morning_read.web.demo import Demo
from morning_read.web.report import Figure, Number, Report, find_metric

NOT_COUNTED: Final = "Not in the report yet"


@dataclass(frozen=True)
class Card:
    """One thing that is still open. What it says is worked out from the published files."""

    title: str
    state: str
    detail: str
    done: Number | None = None
    planned: Number | None = None
    href: str = "/limits/figures"
    unit: str = ""
    """What `done` counts, where nothing was planned."""


def cards(demo: Demo) -> tuple[Card, ...]:
    return (
        _grades(demo.report),
        _hand_check(demo),
        _runs(demo.report),
        Card(
            "Captured days", f"One, on {words.full_day(demo.capture_date)}",
            "All five mornings are rebuilt from it, so whether a job had closed when it was sent "
            "is not measurable here.",
        ),
        Card(
            "Real hiring outcomes", "Not measured", "Nothing here says who would have been hired."
        ),
    )  # fmt: skip


@dataclass(frozen=True)
class Simulated:
    """Whether an engineering target held in the simulation."""

    file: str
    gate: str
    title: str
    source: str
    state: str
    not_built: tuple[str, ...]
    """The cases that could not be built, in plain words."""


_GATES: Final = {
    "false_block": "Harmless changes are seldom blocked",
    "false_ship": "Changes with harm at the margin are seldom shipped",
}
_STATES: Final = {
    "met": "Met",
    "missed": "MISSED",
    "not reachable": "Not shown. Some cases could not be built, so this has not been passed",
}


def simulated(files: evidence.Files) -> tuple[Simulated, ...]:
    """Both targets, with assumed and with measured variances. A target with a case that could not
    be built is neither met nor missed."""
    found = []
    for file, source in (
        (evidence.SIMULATION, evidence.ASSUMED),
        (evidence.POWER, evidence.MEASURED),
    ):
        assumed = (files.get(file) or {}).get("assumptions", {})
        states = assumed.get("gates", {})
        cases = tuple(
            f"{names.metric_title(row['id'])}, {row['changed_per_week']} changed jobs a week"
            for row in assumed.get("not_reachable", ())
        )
        for gate, title in _GATES.items():
            state = states.get(gate)
            said = evidence.NOT_MEASURED if state is None else _STATES.get(state, str(state))
            found.append(
                Simulated(
                    file, gate, title, source, said, cases if state == "not reachable" else ()
                )
            )
    return tuple(found)


def stress(report: Report | None) -> tuple[tuple[str, Figure], ...]:
    """The risk limit tried on days and employers it was not chosen on."""
    rows = (
        ("Mornings with a bad job", "stress.bad_morning_rate"),
        ("Mornings with no job", "stress.empty_mornings"),
    )
    return tuple(
        (title, found)
        for title, name in rows
        if (found := own_line(report, name, "full") or own_line(report, name))
    )


def _runs(report: Report | None) -> Card:
    """Each look at the people tested makes the next result a little less independent. The row
    counts lines, and one run adds a line for each rule and way of scoring."""
    title, found = "Scorings of the people tested", own_line(report, "evaluation_runs")
    if found is None:
        return Card(title, NOT_COUNTED, "Every scoring is on record with its date and reason.")
    detail = f"{_sentence(found.row.reason)}."
    if found.value is None:
        return Card(title, _sentence(found.missing), detail)
    return Card(title, "", detail, found.value, None, found.href, found.row.unit)


def _sentence(text: str | None) -> str:
    return f"{text[:1].upper()}{text[1:]}" if text else "No reason is given"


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
    return Card(title, "", detail, done, planned, line.href if line else "#hand_check")


SECTIONS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    (
        "What the stated risk does not cover",
        (
            "New postings, new employers or new days are not covered.",
            "It promises nothing about any one person or group, or about a changed rule whose "
            "risk limit was not chosen again.",
            "It can be met by sending little. Read it beside the share of places filled.",
            "It holds on average over many draws of people, so a correct procedure still lands "
            "above the target on some of them.",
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
            "The simulated rates assume correct grades. With the weakest model judge that would be "
            "accepted, harm at the margin for bad jobs is blocked less often. The table above has "
            "both rates.",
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
            "A grade that never comes back is treated as missing at random, as if lost by chance. The sample "
            "does not sort jobs into kinds, so nothing corrects for the kind of job that was lost.",
            "Some grades are not lost by chance: those of postings that closed or changed. A "
            "morning with more jobs is also more likely to lose one.",
            "How many were drawn, returned and lost will stand beside every result that uses them.",
            "With fewer grades, the interval contains the truth less often than it is meant to. "
            "The table above has the rate for half of them, as after a rater withdraws.",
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
            "In some jobs the way of working in the listing contradicts the text. The listing "
            "counts, so such a job can be wrongly set aside for someone who works only from home or "
            "only partly in an office. The table above has how many.",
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
            "independent, so its interval is too narrow. It can claim neither an effect of a cue "
            "nor that there is none.",
            "The reading task was easy. Many conversations share turns of phrase, because one kind "
            "of model wrote them all from the same instructions.",
            "How firmly someone meant a limit is not read reliably. The recorded reader took some "
            "hard limits for mere wishes. So no check becomes looser because a limit sounds soft.",
            "The groups of people were drawn from the same tables and still differ a little by "
            "chance, for example in how many companies they leave out.",
        ),
    ),
    (
        "What visitors type",
        (
            "Simple rules read it, not a model. They know cities, ways of working, moving, pay, "
            "kinds of employment and years. They skip skills and kinds of role, and they quote "
            "companies to leave out without applying them. The form covers kinds of role and companies.",
            "A job type, a way of working or a city that the rules read wrongly can pass "
            "without a remark. The table above has how often a limit was lost that way.",
            "A private reason can be missed. It is found by a list of words and by how reasons "
            "usually begin, so one in other words can be kept in the quote or shown back.",
            "A reason that begins with “as I”, “since I” or “because I” is left out of what is "
            "typed here, but not out of the recorded conversations of the invented people.",
            "Names are taken out by code. Initials, nicknames and misspelt names are not caught.",
            "A condition such as “if the pay is good” is quoted back and waits. It is never "
            "applied by itself.",
            "The five controls show how the same people would have fared. Trying many "
            "combinations and keeping the best looking one proves nothing.",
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
    (
        "Data on real matches",
        (
            "Adapter built and tested on invented rows. No result on real data is reported here.",
        ),
    ),
)  # fmt: skip
