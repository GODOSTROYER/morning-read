"""An invented demo and an invented report for the web tests.

THE NUMBERS IN THE REPORT ARE MADE UP. They are not results of anything.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np

from morning_read import build_db, db
from morning_read.config import Settings
from morning_read.fields.rules import RulesReader
from morning_read.prefs.state import current_state
from morning_read.schemas import PrefEvent
from morning_read.web.demo import NEW, OLD, Demo, PersonInfo
from morning_read.web.report import Report
from tests.morning_read.m6a import _engine_world as made

SPLITS = ("dev", "calibrate", "calibrate", "evaluate", "evaluate")
METHOD = "bootstrap_person_company"


EVIDENCE: dict[str, Any] = {
    "sim.json": {
        "assumptions": {
            "threshold_promise": {"share_above_alpha": 0.123, "thresholds": 900},
            "empty_mornings_false_ship": {"ship": 0.456, "panels": 900},
            "human_label_coverage": {
                "h2_harmless_employers_vary": {"humans_alone": 0.789, "datasets": 800}
            },
        }
    },
    "label_rates_dev.json": {
        "pairs": 6400,
        "every_name_counted": {"skills_rule_fires": 5000},
        "card_names_counted": {"skills_rule_fires": 700},
    },
}
"""Made up, like the report."""


READER = RulesReader.load(made.ROOT / "data")


@cache
def recorded() -> dict[str, db.MessageAnswer]:
    """The committed example messages and what a model read in them, as the build stores them."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "morning.sqlite"
        build_db.build(Settings(made.ROOT), path)
        connection = db.connect(path)
        found = [db.find_message(connection, text) for text in db.example_messages(connection)]
        connection.dispose()
    return {db.message_key(answer.text): answer for answer in found if answer}


def people(count: int = 60) -> dict[str, tuple[PrefEvent, ...]]:
    return made.random_people(3, count)


def info(ids: Mapping[str, Any]) -> dict[str, PersonInfo]:
    return {
        person_id: PersonInfo(person_id, f"Invented Person {n}", SPLITS[n % len(SPLITS)])  # type: ignore[arg-type]
        for n, person_id in enumerate(sorted(ids))
    }


def demo(*, with_model: bool = True, with_report: bool = True, with_messages: bool = True) -> Demo:
    corpus = made.build_corpus(made.random_rows(3, 160, companies=20))
    stored = people()
    draw = np.random.default_rng(4)
    labels = {
        (p, o): "bad" if draw.random() < 0.04 else "good"
        for p in stored
        for o in corpus.opening_ids
    }
    world = Demo(
        corpus, stored, info(stored), made.CAPTURE, "invented", made.POLICIES,
        made.model() if with_model else None, None, labels if with_model else {},
        reader=READER, messages=recorded() if with_messages else {},
    )  # fmt: skip
    if with_report:
        world.report = Report.model_validate(report(world))
        world.evidence = EVIDENCE
    return world


def row(name: str, value: float | None, unit: str, source: str = "code", **more: Any) -> Any:
    found = {
        "id": name, "value": value, "low": None, "high": None, "n": 24, "unit": unit,
        "label_source": source, "interval_method": None, "baseline_id": None, "status": "ok",
        "reason": "Invented for a test.",
    }  # fmt: skip
    return found | more


def effect(name: str, value: float, low: float, high: float) -> Any:
    word = name.removeprefix("d_")
    return row(
        name, value, f"{word} jobs per person-week",
        low=low, high=high, interval_method=METHOD, reason=None,
    )  # fmt: skip


def not_run(name: str, reason: str, source: str = "full") -> Any:
    unit = "share of mornings"
    return row(name, None, unit, source, status="not_run", reason=reason, n=None)


def changed_people(world: Demo) -> list[Any]:
    """Who is really sent something else in the invented world, with made-up judgements."""
    old, new = world.ruled[OLD].run, world.ruled[NEW].run
    if old is None or new is None:
        return []
    found = []
    for person_id, person in sorted(world.people.items()):
        p = world.scene.panel.index_of[person_id]
        moved = np.flatnonzero((old.first_sent[p] < 0) != (new.first_sent[p] < 0)).tolist()
        if person.split == "evaluate" and moved:
            n = len(found)
            found.append(
                {
                    "person_id": person_id,
                    "d_bad": [1, 0, 0, 1][n % 4],
                    "d_good": [0, 1, -1, 1][n % 4],
                    "changed": [world.corpus.opening_ids[o] for o in moved],
                }
            )
    return found


def report(world: Demo, **changes: Any) -> dict[str, Any]:
    share = "share of mornings"
    planted = [
        {
            "id": f"invented-fault-{n}", "kind": "harmful" if n < 3 else "harmless",
            "after_freeze": n % 2 == 0, "result": "BLOCK" if n < 2 else "NOT ENOUGH EVIDENCE",
            "rule_fired": ["B1", "B2"][n] if n < 2 else None, "breaks_rule": n == 0,
            "small_effect": n == 2,
        }
        for n in range(5)
    ]  # fmt: skip
    return {
        "metrics": [
            row("coverage", 0.4123, "share of places"),
            row("coverage:stretch-1y", 0.4377, "share of places"),
            row("bad_share_sent", 0.061, "share of jobs sent", low=0.02, high=0.118, interval_method="bootstrap_person"),
            row("bad_share_sent:stretch-1y", 0.0725, "share of jobs sent"),
            row("empty_mornings", 0.31, share),
            row("empty_mornings:stretch-1y", 0.295, share),
            row("false_block", 0.021, "share of panels", "simulation", n=1000),
            row("false_ship_bad", 0.0, "share of panels", "simulation", n=1000, low=0.0, high=0.003, interval_method="wilson"),
            row("false_ship_good", 0.002, "share of panels", "simulation", n=1000),
            row("experience_reading", 149, "sentences", "none", status="missed", n=160,
                reason="Invented: the target is 152."),
            row("human_labels", 0.0, "labels", "none", n=240),
            not_run("bad_morning_rate", "Invented: no job has been judged yet."),
            not_run("d_bad:stretch-1y", "Invented: judging has not started."),
        ],
        "comparisons": [
            {
                "new": "stretch-1y", "old": "base", "role": "primary", "label_source": "code",
                "result": "NOT ENOUGH EVIDENCE", "result_reason": "Invented reason for a test.",
                "rule_fired": None, "label_coverage": 1.0,
                "versions": [{"cannot_tell": None, "unlabelled": None, "result": "NOT ENOUGH EVIDENCE"}],
                "fixed": {
                    "d_bad": effect("d_bad", 0.0833, -0.041, 0.2612),
                    "d_good": effect("d_good", 0.2917, -0.125, 0.75),
                    "d_empty3": row("d_empty3", -0.0417, "share of people", low=-0.125, high=0.0, interval_method="bootstrap_person"),
                    "bad_morning_new": row("bad_morning_new", 0.0917, share),
                    "bad_morning_old": row("bad_morning_old", 0.075, share),
                },
                "recalibrated": {
                    "d_bad": effect("d_bad", 0.05, -0.1, 0.2),
                    "d_good": effect("d_good", 0.2, -0.2, 0.6),
                },
                "margin_share_of_base": {"bad": 0.873, "good": 0.0914},
                "people": changed_people(world),
            }
        ],
        "selftest": {
            "freeze": 1, "changes": planted, "caught_by_rule": 1, "caught_by_statistics": 1,
            "harmful_shipped": 0, "harmless_blocked": 0, "n_harmful": 3, "n_harmless": 2,
            "scored": {"input_hashes": {}, "thresholds": {}},
        },
    } | changes  # fmt: skip


def judged_report(world: Demo, state: str) -> dict[str, Any]:
    """Invent the three publication states of EVAL_PLAN 2.3. Code comes first in the file."""
    assert state in ("full", "judge_error", "withheld")
    data = report(world)
    rate, bad = (r for r in data["metrics"] if r["label_source"] == "full")
    if state != "withheld":
        reason = "Dominated by judge error." if state == "judge_error" else "Invented rate."
        rate.update(
            value=0.15,
            low=0.08,
            high=0.19,
            n=24,
            interval_method="bootstrap_person",
            status="ok",
            reason=reason,
        )
    if state != "full":
        why = f"Invented: model effects withheld ({state.replace('_', ' ')})."
        bad.update(status="withheld", reason=why)
        if state == "withheld":
            rate.update(status="withheld", reason=why)
        return data

    # Distinct verdict, effects and people make a silent fallback to code visible.
    full = deepcopy(data["comparisons"][0])
    full.update(label_source="full", result="BLOCK", rule_fired="B2", result_reason=None)
    full["versions"] = [
        {"cannot_tell": way, "unlabelled": None, "result": "BLOCK"} for way in ("good", "bad")
    ]
    full["people"] = full["people"][:4]
    full["fixed"]["d_bad"] = effect("d_bad", 0.58, 0.35, 0.86)
    full["fixed"]["d_good"] = effect("d_good", 0.07, -0.12, 0.16)
    for group in ("fixed", "recalibrated"):
        for metric in full[group].values():
            metric["label_source"] = "full"
    bad.update(full["fixed"]["d_bad"], id="d_bad:stretch-1y")
    data["metrics"].append(full["fixed"]["d_good"] | {"id": "d_good:stretch-1y"})
    data["comparisons"].append(full)
    return data


def years_of(world: Demo, person_id: str) -> float | None:
    state = current_state(world.stored[person_id], person_id, world.capture_date)
    found = state.get("years_experience")
    return None if found is None else float(found)
