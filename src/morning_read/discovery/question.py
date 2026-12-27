"""Choose one optional clarification on an empty morning."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    """Fixed checks must already pass. Each preference requirement is an exact answer."""

    title: str
    firm_pass: bool
    requires: Mapping[str, str]


@dataclass(frozen=True)
class Question:
    prompt: str
    outcomes: Mapping[str, tuple[str, ...]]

    @property
    def minimum(self) -> int:
        return min(map(len, self.outcomes.values()))

    @property
    def maximum(self) -> int:
        return max(map(len, self.outcomes.values()))


@dataclass(frozen=True)
class Plan:
    baseline: tuple[str, ...]
    options: tuple[Question, ...]
    chosen: Question | None

    def resolve(self, answer: str | None) -> tuple[str, ...]:
        """A skip leaves every uncertainty in place."""
        if answer is None:
            return self.baseline
        if self.chosen is None or answer not in self.chosen.outcomes:
            raise ValueError("Choose a listed answer or skip.")
        return self.chosen.outcomes[answer]


def choose_question(roles: Iterable[Role], scenarios: Iterable[Mapping[str, str]]) -> Plan:
    """Supply every consistent combination of answers, with the same fields in each."""
    jobs = tuple(roles)
    cases = tuple(scenarios)
    if not cases:
        raise ValueError("Supply at least one consistent scenario.")
    prompts = cases[0].keys()
    for case in cases:
        if case.keys() != prompts or any(not k.strip() or not v.strip() for k, v in case.items()):
            raise ValueError("Every scenario needs the same named fields and nonblank answers.")
    if len({job.title for job in jobs}) != len(jobs):
        raise ValueError("Role titles must be unique.")
    for job in jobs:
        if not job.title.strip() or not job.requires.keys() <= prompts:
            raise ValueError("Give each role a title and use only declared fields.")
        if any(not answer.strip() for answer in job.requires.values()):
            raise ValueError("Role requirements need nonblank answers.")

    def eligible(remaining: Iterable[Mapping[str, str]]) -> tuple[str, ...]:
        # Only facts shared by all remaining scenarios can satisfy a requirement.
        iterator = iter(remaining)
        known = set(next(iterator).items())
        for case in iterator:
            known.intersection_update(case.items())
        return tuple(
            job.title for job in jobs if job.firm_pass is True and job.requires.items() <= known
        )

    baseline = eligible(cases)
    options = []
    for prompt in prompts:
        branches: dict[str, list[Mapping[str, str]]] = {}
        for case in cases:
            branches.setdefault(case[prompt], []).append(case)
        if len(branches) > 1:
            outcomes = {answer: eligible(branch) for answer, branch in branches.items()}
            options.append(Question(prompt, outcomes))

    # max keeps the first stated question on a complete tie.
    chosen = max(
        (q for q in options if q.maximum and not baseline),
        key=lambda q: (q.minimum, q.maximum),
        default=None,
    )
    return Plan(baseline, tuple(options), chosen)


def example(blocked: bool = False) -> Plan:
    """An invented remote search. In blocked mode every role requires office visits."""
    city = "Which city are you in?"
    contract = "Would you take contract work?"
    roles = (
        Role("Data Engineer", not blocked, {contract: "Yes"}),
        Role("Platform Engineer", not blocked, {contract: "Yes"}),
        Role("Systems Engineer", not blocked, {contract: "Yes"}),
        Role("Database Engineer", not blocked, {city: "Pune"}),
        Role("Reliability Engineer", not blocked, {city: "Mumbai"}),
    )
    return choose_question(
        roles,
        ({contract: reply, city: place} for reply in ("Yes", "No") for place in ("Pune", "Mumbai")),
    )
