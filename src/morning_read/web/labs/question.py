"""Compare optional questions for a remote-only search."""

from collections.abc import Mapping

from morning_read.discovery.question import example
from morning_read.web.labs import Field, Output

TITLE = "Which question helps either way?"
INTRO = (
    "You need remote work. Some remote jobs accept applicants in only one city. "
    "Try either city or skip the question."
)
FIELDS = (
    Field(
        "scenario",
        "Try a case",
        "skip",
        (
            ("skip", "Skip the question"),
            ("pune", "Answer Pune"),
            ("mumbai", "Answer Mumbai"),
            ("blocked", "All jobs require office visits"),
        ),
    ),
)
_TOPICS = {"Which city are you in?": "City", "Would you take contract work?": "Contract work"}


def run(values: Mapping[str, str]) -> Output:
    scenario = values["scenario"]
    plan = example(blocked=scenario == "blocked")
    answer = None if scenario in ("skip", "blocked") else scenario.capitalize()
    jobs = plan.resolve(answer)
    if plan.chosen is None:
        heading = "Ask nothing"
        summary = "Every job requires office visits. No answer can change that."
    elif answer is None:
        heading = plan.chosen.prompt
        summary = (
            "No jobs qualify if you skip. Either city answer reveals a permanent job. "
            "Asking about contracts helps only if you say yes."
        )
    else:
        heading = ", ".join(jobs)
        summary = (
            f"This permanent job accepts applicants in {answer}. Contract work is still undecided."
        )

    return Output(
        heading,
        summary,
        ("Question topic", "Fewest jobs", "Most jobs"),
        tuple((_TOPICS[q.prompt], str(q.minimum), str(q.maximum)) for q in plan.options),
        "The table excludes skips. Each row counts eligible jobs if you answer only that question.",
    )
