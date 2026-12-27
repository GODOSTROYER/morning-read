"""The five controls: what one of 120 combinations would send. Effects and counts, no verdict."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

from morning_read import engine, replay
from morning_read.config import SEED
from morning_read.policies import RISK_LEVELS, differences, with_controls
from morning_read.replay import label_table
from morning_read.schemas import Policy
from morning_read.stats import Effect
from morning_read.web.demo import NEW, OLD, SHIPPED, Demo
from morning_read.web.report import NOT_YET, find_comparison, show

LABEL: Final = "Exploratory: one of 120 combinations on the same people, not a release verdict"
NOT_COVERED: Final = "The stated risk does not apply to this combination."
SHOWN: Final = 10
"""How many changed jobs are named."""


@dataclass(frozen=True)
class Control:
    title: str
    choices: Mapping[str, str]
    """The words for each value."""
    today: str


CONTROLS: Final[Mapping[str, Control]] = {
    "unknown": Control(
        "When a posting leaves something out",
        {"flag": "Send it with a line to check", "hold": "Hold it back"}, "flag",
    ),
    "experience": Control(
        "Years short of the minimum", {"0": "None allowed", "1": "Up to 1 year allowed"}, "0"
    ),
    "risk": Control(
        "Mornings that may have a bad job",
        {f"{100 * level:.0f}": f"{100 * level:.0f}%" for level in RISK_LEVELS}, "10",
    ),
    "daily": Control("Jobs a day, at most", {"1": "1", "2": "2", "3": "3"}, "3"),
    "repeat": Control(
        "The same job may come back", {"1": "The next day", "14": "After 14 days"}, "14"
    ),
}  # fmt: skip
TODAY: Final[Mapping[str, str]] = {name: control.today for name, control in CONTROLS.items()}


class NotAChoice(ValueError):
    """A setting that the five controls do not have."""


@dataclass(frozen=True)
class Shown:
    """One effect with its interval, to two decimals."""

    value: str
    low: str
    high: str

    @staticmethod
    def of(effect: Effect) -> Shown:
        value, low, high = (
            show(float(x), "jobs", signed=True) for x in (effect.estimate, *effect.interval())
        )
        return Shown(value, low, high)


@dataclass(frozen=True)
class Moved:
    person_id: str
    name: str
    opening_id: str
    title: str
    company: str
    morning: int
    added: bool


@dataclass(frozen=True)
class Explored:
    settings: Mapping[str, str]
    same_as: str | None
    """The published rule with these very settings."""
    covered: bool
    """Whether the stated risk applies: nothing but the risk level differs from today's rule."""
    sent_today: int
    sent: int
    changed: int
    not_judged: int
    bad: Shown | None
    good: Shown | None
    """None before the report has results for the people tested."""
    moved: tuple[Moved, ...]


def settings_of(given: Mapping[str, str]) -> dict[str, str]:
    """The five settings, today's where one is not given."""
    chosen = {name: given.get(name, control.today) for name, control in CONTROLS.items()}
    for name, value in chosen.items():
        if value not in CONTROLS[name].choices:
            title = CONTROLS[name].title.lower()
            raise NotAChoice(f"Choose one of the listed answers for “{title}”.")
    return chosen


def policy_of(demo: Demo, chosen: Mapping[str, str]) -> Policy:
    return with_controls(
        demo.policies[OLD],
        unknown=cast(Literal["flag", "hold"], chosen["unknown"]),
        experience_tolerance=cast(Literal[0, 1], int(chosen["experience"])),
        risk_level=int(chosen["risk"]) / 100,
        daily_limit=cast(Literal[1, 2, 3], int(chosen["daily"])),
        repeat_days=cast(Literal[1, 14], int(chosen["repeat"])),
    )


def explore(demo: Demo, chosen: Mapping[str, str]) -> Explored:
    """Both rules on the people tested. Only for a copy that has a model and labels."""
    today = demo.ruled[OLD].run
    assert today is not None and demo.model is not None
    policy = policy_of(demo, chosen)
    limit = demo.limit_at(policy.gate.alpha)
    run = engine.run(demo.scene, policy, demo.model, limit, seed=SEED)
    tested = sorted(p.person_id for p in demo.people.values() if p.split == "evaluate")
    found = replay.compare(
        today, run, label_table(demo.scene, demo.labels),
        label_source="code", rule=None, seed=SEED, person_ids=tested,
    )  # fmt: skip
    published = find_comparison(demo.report, NEW, "code") is not None
    effects = found.versions[0]
    who = demo.scene.panel.indices(tested)
    openings, index = demo.corpus.openings, demo.corpus.index_of
    return Explored(
        settings=chosen,
        same_as=next((n for n in SHIPPED if not differences(demo.policies[n], policy)), None),
        covered={**chosen, "risk": TODAY["risk"]} == TODAY,
        sent_today=int(today.sent[who].sum()), sent=int(run.sent[who].sum()),
        changed=len(found.changes),
        not_judged=sum((c.person_id, c.opening_id) not in demo.judged for c in found.changes),
        bad=Shown.of(effects.d_bad) if published else None,
        good=Shown.of(effects.d_good) if published else None,
        moved=tuple(
            Moved(
                c.person_id, demo.people[c.person_id].name, c.opening_id,
                openings[index[c.opening_id]].title, openings[index[c.opening_id]].company,
                c.morning, c.added,
            )
            for c in found.changes[:SHOWN]
        ),
    )  # fmt: skip


def page_of(policy: str) -> str:
    """Where a published change has its page."""
    return "/changes" if policy in (OLD, NEW) else f"/changes/{policy}"


def as_json(found: Explored) -> dict[str, Any]:
    def effect(shown: Shown) -> dict[str, str]:
        return {"shown": shown.value, "low": shown.low, "high": shown.high}

    effects = None
    if found.bad and found.good:
        effects = {"bad_jobs": effect(found.bad), "good_jobs": effect(found.good)}
    same = found.same_as
    return {
        "label": LABEL,
        "settings": dict(found.settings),
        "note": None if found.covered else NOT_COVERED,
        "same_as": {"id": same, "href": page_of(same)} if same else None,
        "sent": {"today": found.sent_today, "chosen": found.sent},
        "changed": found.changed,
        "not_judged": found.not_judged,
        "effects": effects,
        "effects_note": None if effects else NOT_YET,
        "unit": "jobs per person in one week, scored by code",
        "jobs": [
            {
                "person": m.name, "opening_id": m.opening_id, "title": m.title,
                "company": m.company, "morning": m.morning, "now_sent": m.added,
            }
            for m in found.moved
        ],
    }  # fmt: skip
