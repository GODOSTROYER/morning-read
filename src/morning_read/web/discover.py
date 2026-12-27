"""Stateless, invented examples. No dataset, session or model access on this path."""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from morning_read.config import load_settings
from morning_read.discovery.experience import check_experience
from morning_read.discovery.matches import DUTIES, ORIGINAL, compare
from morning_read.discovery.publication import METHODS, STUDIES, pct
from morning_read.discovery.schedule import check_schedule
from morning_read.web.labs import (
    Field,
    Output,
    drift,
    hinglish,
    history,
    priority,
    question,
    scope,
    supply,
)
from morning_read.web.visitors import Body


@dataclass(frozen=True)
class Lab:
    title: str
    intro: str
    fields: tuple[Field, ...]
    run: Callable[[Mapping[str, str]], Output]


LABS = {
    key: Lab(module.TITLE, module.INTRO, module.FIELDS, module.run)
    for key, module in (
        ("hinglish", hinglish),
        ("scope", scope),
        ("question", question),
        ("history", history),
        ("priority", priority),
        ("supply", supply),
        ("drift", drift),
    )
}

ZONES = (
    "Asia/Kolkata",
    "Europe/London",
    "America/New_York",
    "America/Los_Angeles",
    "Asia/Singapore",
    "Australia/Sydney",
    "Europe/Berlin",
    "UTC",
)
DEFAULTS = {
    "task": DUTIES[0],
    "posting": ORIGINAL,
    "search_by": "duty",
    "year": "2027",
    "zone": "Asia/Kolkata",
    "start": "09:00",
    "end": "17:00",
    "team": "Europe/London",
    "team_start": "09:00",
    "team_end": "17:00",
    "overlap": "180",
    "mode": "remote",
    "requirement": "(4 years OR 1 completed migration) AND 1 year leading",
    "years": "1",
    "lead": "1",
    "migrations": "1",
    "launches": "",
    "migrations_led": "",
    "launches_led": "",
    "migration_lead_months": "",
    "launch_lead_months": "",
}
_OPTIONS = {
    "search_by": ("duty", "whole"),
    "zone": ZONES,
    "team": ("", *ZONES),
    "mode": ("remote", "onsite", "unknown"),
}
_TARGET = "Platform Engineer"
_SAMPLES = dict(zip(("streaming", "billing", "warehouse"), DUTIES, strict=True))
LIMITS = {"year": 2100, "lead": 100, "years": 100, "overlap": 1440}


class FormError(ValueError):
    """An explanation written here, safe to show without reflecting user input."""


def evidence() -> dict[str, Any]:
    """A read-only aggregate. A demo built without it still has all invented examples."""
    path = load_settings().root / "experiments" / "discovery" / "reports" / "report.json"
    report = json.loads(path.read_text("utf8")) if path.is_file() else None
    return {"report": report, "studies": STUDIES, "methods": METHODS, "pct": pct}


def _values(
    body: Body | None, defaults: dict[str, str], *, partial: bool = False
) -> dict[str, str]:
    if body is None:
        return defaults.copy()
    if (
        not body
        or body.keys() - defaults.keys()
        or (not partial and body.keys() != defaults.keys())
    ):
        raise FormError("Please use the fields on this form.")
    if any(len(items) != 1 for items in body.values()):
        raise FormError("Supply each field once.")
    return {**defaults, **{key: items[0].strip() for key, items in body.items()}}


def exercise(lab: Lab, body: Body | None) -> dict[str, Any]:
    values = _values(body, {f.name: f.default for f in lab.fields})
    for f in lab.fields:
        v = values[f.name]
        if not v or len(v) > f.limit or (f.options and v not in dict(f.options)):
            raise FormError("Check the value for “" + f.label + "”.")
    return {"values": values, "output": lab.run(values)}


def _number(value: str, maximum: int = 1200) -> int | None:
    if value == "":
        return None
    if not re.fullmatch("[0-9]{1,4}", value) or int(value) > maximum:
        raise FormError(f"Use a whole number from 0 through {maximum}, or leave the count blank.")
    return int(value)


def _years(value: str) -> float | None:
    if value == "":
        return None
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", value) or float(value) > 100:
        raise FormError("Years must be between 0 and 100, with up to two decimal places.")
    return float(value)


def search(body: Body | None) -> dict[str, Any]:
    v = _values(body, {**DEFAULTS, "sample": ""}, partial=True)
    if sample := v.pop("sample"):
        if sample not in _SAMPLES:
            raise FormError("Choose one of the example duties.")
        v.update(task=_SAMPLES[sample], search_by="duty")
    if any(v[name] not in choices for name, choices in _OPTIONS.items()):
        raise FormError("Choose one of the listed time zones, search types and work arrangements.")
    for key, limit in (("task", 600), ("posting", 4000), ("requirement", 512)):
        if len(v[key]) > limit or (key != "requirement" and not v[key]):
            raise FormError(f"Check the {key} field. Its limit is {limit} characters.")
    year = _number(v["year"], LIMITS["year"])
    if year is None or year < 2000:
        raise FormError("Choose a year from 2000 through 2100.")
    schedule = check_schedule(
        year,
        v["zone"],
        v["start"],
        v["end"],
        v["team"] or None,
        v["team_start"] or None,
        v["team_end"] or None,
        _number(v["overlap"], LIMITS["overlap"]),
    )
    years, lead = _years(v["years"]), _years(v["lead"])
    migration_months = _number(v["migration_lead_months"])
    launch_months = _number(v["launch_lead_months"])
    longest = max(migration_months or 0, launch_months or 0)
    if (lead is not None and years is not None and lead > years) or any(
        longest > total * 12 for total in (lead, years) if total is not None
    ):
        raise FormError(
            "Check the totals. Time leading projects must fit within your leadership years "
            "and your total experience. Leave an unknown fact blank."
        )
    experience = check_experience(
        v["requirement"] or None,
        years,
        _number(v["migrations"]),
        _number(v["launches"]),
        lead,
        migrations_led=_number(v["migrations_led"]),
        launches_led=_number(v["launches_led"]),
        migration_lead_months=migration_months,
        launch_lead_months=launch_months,
    )
    location, reason = {
        "remote": ("pass", "Remote work from India is allowed."),
        "onsite": ("fail", "The office requirement rules this job out."),
        "unknown": ("unknown", "Confirm remote work from India before including the job."),
    }[v["mode"]]
    checks = (
        ("Location", location, reason),
        ("Hours", schedule.status, schedule.explanation),
        ("Experience", experience.status, experience.explanation),
    )
    status = next(s for s in ("fail", "unknown", "pass") if any(c[1] == s for c in checks))
    missed = [name for name, state, _ in checks if state != "pass"]
    blocked = {_TARGET: "Check " + " and ".join(missed).lower() + "."} if missed else {}
    result = compare(v["task"], v["posting"], excluded=blocked)
    use_duty = v["search_by"] == "duty"
    hits = result.duty if use_duty else result.whole
    # A rejected lead has its own explanation, never a slot in the eligible list.
    preview = compare(v["task"], v["posting"]) if blocked else result
    relevant = any(hit.title == _TARGET for hit in (preview.duty if use_duty else preview.whole))
    return {
        "values": v,
        "limits": LIMITS,
        "standard_requirement": v["requirement"] == DEFAULTS["requirement"],
        "show_hours_hint": relevant
        and all(
            v[k] == DEFAULTS[k]
            for k in ("zone", "team", "start", "end", "team_start", "team_end", "overlap", "mode")
        ),
        "zones": ZONES,
        "hits": hits,
        "result": result,
        "checks": checks,
        "decision": status,
        "target": _TARGET if relevant else "",
        "use_duty": use_duty,
        "blocked": tuple(item for item in result.blocked if item.title != _TARGET),
    }
