"""Spend a fixed number of city checks on three invented postings."""

from collections.abc import Mapping

from morning_read.discovery.priority import Correction, Lead, compare_reviews
from morning_read.web.labs import Field, Output

TITLE = "Which posting should we check first?"
INTRO = (
    "Three jobs may list the wrong city. Compare who gets a first eligible job this week "
    "and who loses their last one."
)
FIELDS = (
    Field(
        "budget",
        "How many postings can you check?",
        "1",
        (("1", "One posting"), ("2", "Two postings"), ("3", "All three postings")),
    ),
    Field(
        "analyst",
        "What does the Analyst check reveal?",
        "confirmed",
        (("confirmed", "The new city is correct"), ("rejected", "The original city is correct")),
        hint="You only find out after spending a check. The other two edits hold up.",
    ),
)

_EDITS = (
    Correction("Analyst", (), (Lead("A", 1), Lead("B", 1), Lead("C", 1))),
    Correction("Designer", (), tuple(Lead(person, day) for day, person in enumerate("ABABA", 1))),
    Correction("Tester", (Lead("E", 2),), (Lead("D", 2),)),
)
_METHODS = {"priority": "Most first leads", "frequency": "Most changes", "random": "Random"}


def _people(people: tuple[str, ...]) -> str:
    return f"{len(people)} ({', '.join(people)})" if people else "0"


def run(values: Mapping[str, str]) -> Output:
    outcomes = {"Analyst": values["analyst"] == "confirmed", "Designer": True, "Tester": True}
    reviews = compare_reviews((), _EDITS, outcomes, budget=int(values["budget"]), seed=4)
    priority, frequency, _ = reviews
    first = priority.steps[0]
    frequent = frequency.steps[0]
    heading = f"Check {first.key} first"
    summary = (
        f"{first.key} could give {len(first.possible_gained)} people their first lead. "
        f"{frequent.key} changes {frequent.frequency} mornings for "
        f"{len(frequent.possible_gained)} people."
    )
    if len(priority.steps) == len(_EDITS):
        heading = "All three orders end with the same leads"
        summary = "Compare the smaller budgets to see where the order changes who gets a lead."
    elif len(priority.steps) == 2:
        if first.confirmed:
            heading = f"{len(priority.gained)} gain a first lead and {len(priority.lost)} loses their last"
            summary = (
                "Analyst already covers both people Designer would reach, A and B. "
                "With Tester next, D gains a lead and E loses their only one."
            )
        else:
            heading = f"Check {first.key}, then {priority.steps[1].key}"
            summary = "Analyst listed the correct city. Designer gives A and B a first lead."
    elif not first.confirmed:
        heading = "The first pick was Analyst"
        summary += " The original city was correct, so no one gained a lead from checking Analyst."

    rows = tuple(
        (
            _METHODS[review.method],
            " then ".join(
                step.key if step.confirmed else f"{step.key} (rejected)" for step in review.steps
            ),
            _people(review.gained),
            _people(review.lost),
        )
        for review in reviews
    )
    return Output(
        heading,
        summary,
        ("Order", "Checked", "First lead", "Last lead lost"),
        rows,
        "Each letter is one person, counted once across five days against the unedited week. "
        "Random shows one fixed draw. Eligibility alone cannot tell us whether a job is useful.",
    )
