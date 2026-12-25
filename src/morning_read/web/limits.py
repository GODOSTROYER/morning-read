"""What the first release says about its own limits. No results here: those come from the report."""

from __future__ import annotations

from typing import Final

from morning_read.mornings import KNOWN_BIAS

STATUS: Final = (
    ("Grades from people", "0 of 240 planned", "Nobody outside the project has graded a job yet."),
    ("Fields checked by a person", "0 of 50 planned", "The owner's hand check is still to come."),
    ("Captured days", "None", "All five mornings are rebuilt from one capture, so whether a job "
     "had closed when it was sent is not measurable here."),
    ("Real hiring outcomes", "Not run", "Nothing here says who would have been hired."),
)  # fmt: skip

COUNTED: Final = {
    "Grades from people": "human_labels",
    "Fields checked by a person": "reference_fields_checked",
}
"""The cards whose count the report holds. Without a report nothing has been collected."""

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
            "people but not between employers. When employers also vary, it holds the truth less "
            "often than the 95% it is meant to.",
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
            "None has come back yet. A grade that never comes back is treated as missing at "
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
            "One posting has almost no text, two are partly in another language, and one says "
            "it is always open, so it may not be one real position.",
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
            "have. The plan reads more broadly. Taken at its word, nearly every job would have "
            "counted as bad, and the test would have measured two word lists, not a person.",
            "The test pairs for the coming model judge state their limits more firmly than "
            "ordinary conversations, so the judge may look a little better on them than it is.",
            "The agents that wrote the people and those that read them were kept apart by "
            "instructions and by what they were given. That they stayed blind is a matter of procedure, not proof.",
        ),
    ),
)  # fmt: skip
